#!/usr/bin/env python3
"""Daily learning loop: read what really happened on every channel, learn which categories and products work, and
steer tomorrow's work toward them. Runs before the SEO agent's first run (seo-agent.yml). No new credentials needed.

Reads (each source optional; a failed source is reported, never invented):
  YouTube   our channel's public feed: views per Short (mapped to products through data/history/youtube.json)
  Telegram  our public channel page t.me/s/<channel>: views per post (mapped to products through the Amazon link)
  GA4       outbound affiliate clicks per page and sessions per source (consent-gated, so a lower bound)
  Pinterest our profile's public RSS: pins created recently (Pinterest gives no public view counts)
  Search    the latest Search Console file (data/seo/gsc-*.json): impressions / clicks
  Owner     data/seo/owner-signals.json: numbers the owner shares from tools without an API (e.g. Wishlink clicks
            per product), {"clicks": {ASIN: n}, "source": "...", "date": "YYYY-MM-DD"}; counted like store clicks

Learns -> data/seo/learning.json:
  category_weight   0..1 per category page (devotional.html, car.html, ...): share of views + clicks, smoothed with
                    yesterday's weights so one noisy day cannot flip everything
  product_boost     0..3 per product key: its own YouTube/Telegram/GA4 signal
  winners           the best performers with their numbers
Acts (read by other agents):
  guide_writer      among topics of equal priority, the category with the higher weight is written first
  pin_plan          category pins are released in weight order
  video_pipeline    product_boost is added to the Short ranking (similar winners get more videos)
Report: reports/seo/<date>/learning.md (no revenue numbers: the repository is public).

  python3 scripts/performance_learner.py run [--no-network]
  python3 scripts/performance_learner.py show
"""
import argparse
import datetime as dt
import html
import json
import re
import sys
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gs_common as gs  # noqa: E402

NAME = "learner"
OUT = gs.DATA / "seo" / "learning.json"
YT_CHANNEL_ID = "UCWv9TttvRXp3jYxl1mhu43A"      # Going Social Deals (public id, from the channel's own video page)
TG_CHANNEL = "goingsocial"
UA = "Mozilla/5.0 (GoingSocialDeals learning loop; https://goingsocial-deals.netlify.app)"
SMOOTH = 0.6          # today's weight = 0.6 * new + 0.4 * yesterday
ASIN_RE = re.compile(r"(?:/dp/|/gp/product/|/p/)([A-Za-z0-9]{10})")
TOPIC_CATEGORY = [   # used by guide_writer to place a keyword cluster in a category
    ("devotional.html", r"shiv|mahadev|murti|puja|pooja|mandir|ganesh|hanuman|agarbatti|rudraksha|trishul|radha|krishna|"
                        r"buddha|lingam|shivling|bhagwan|devotional|spiritual|shivratri"),
    ("car.html", r"car|dashboard|bike"),
    ("home-kitchen.html", r"kitchen|mixer|grinder|kettle|tiffin|cook|bottle"),
    ("grooming.html", r"dryer|trimmer|groom|makeup|beard|hair"),
    ("fashion.html", r"shawl|stole|fashion|saree|kurta|winter"),
    ("electronics.html", r"earbud|smartwatch|watch|power.?bank|gadget|charger|keyboard"),
    ("home-decor.html", r"decor|clock|ghadi|lamp|light|sajavat|sajane|christmas|gift|valentine|vase|frame|diwali|new.?year"),
]


def fetch(url, opener=None, timeout=30):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "en"})
    with (opener or urllib.request.urlopen)(req, timeout=timeout) as r:
        return r.read().decode("utf-8", "replace")


# ------------------------------------------------------------------ sources

def youtube_views(opener=None):
    """{video_id: (views, title, published)} from the channel's public feed (latest 15 videos)."""
    t = fetch(f"https://www.youtube.com/feeds/videos.xml?channel_id={YT_CHANNEL_ID}", opener)
    out = {}
    for e in re.findall(r"<entry>.*?</entry>", t, re.S):
        vid = re.search(r"<yt:videoId>(.*?)</yt:videoId>", e)
        views = re.search(r'views="(\d+)"', e)
        title = re.search(r"<title>(.*?)</title>", e, re.S)
        pub = re.search(r"<published>(.*?)</published>", e)
        if vid:
            out[vid.group(1)] = (int(views.group(1)) if views else 0, html.unescape(title.group(1)) if title else "",
                                 pub.group(1)[:10] if pub else "")
    return out


def telegram_views(opener=None):
    """[(asin or None, views, date)] for the newest posts on our public channel page."""
    t = fetch(f"https://t.me/s/{TG_CHANNEL}", opener)
    out = []
    for p in re.split(r'<div class="tgme_widget_message_wrap', t)[1:]:
        v = re.search(r'tgme_widget_message_views">([^<]+)<', p)
        d = re.search(r'datetime="([^"]+)"', p)
        a = ASIN_RE.search(p)
        out.append(((a.group(1).upper() if a else None), parse_count(v.group(1)) if v else 0, d.group(1)[:10] if d else ""))
    return out


def parse_count(s):
    s = s.strip().upper().replace(",", "")
    mult = 1000 if s.endswith("K") else 1_000_000 if s.endswith("M") else 1
    try:
        return int(float(s.rstrip("KM")) * mult)
    except ValueError:
        return 0


def ga4_signals():
    import ga4_report as g
    tok = g.access_token()
    flt = {"filter": {"fieldName": "eventName", "inListFilter": {"values": list(g.OUTBOUND_EVENTS)}}}
    clicks = g.run_report(tok, "7daysAgo", "today", ["pagePath"], ["eventCount"], dimension_filter=flt, limit=200)
    sources = g.run_report(tok, "7daysAgo", "today", ["sessionSource"], ["sessions"], limit=50)
    return {r["pagePath"]: r["eventCount"] for r in clicks}, {r["sessionSource"]: r["sessions"] for r in sources}


def pinterest_pins(opener=None):
    import feed_check
    t = fetch(feed_check.PIN_RSS, opener)
    return len(re.findall(r"<item>", t))


def gsc_totals():
    """Totals of the newest report that has data (dated files only, not gsc-changes.json, which is a list).
    The numbers sit under "analysis"; reports with status NOT_CONFIGURED / error have none and are skipped."""
    for f in sorted((gs.DATA / "seo").glob("gsc-20*.json"), reverse=True):
        tot = (gs.load_json(f, {}).get("analysis") or {}).get("totals")
        if tot:
            return {"file": f.name, "impressions": tot.get("impressions", 0), "clicks": tot.get("clicks", 0)}
    return None


# ------------------------------------------------------------------ learning

def topic_category(text):
    t = (text or "").lower()
    for page, pat in TOPIC_CATEGORY:
        if re.search(pat, t):
            return page
    return None


def learn(products, yt=None, tg=None, ga4_clicks=None, yt_history=None, previous=None, owner_clicks=None):
    """Pure function: signals -> {category_weight, product_boost, winners}."""
    by_key = {gs.product_key(p): p for p in products}
    by_asin = {str(p.get("asin", "")).upper(): gs.product_key(p) for p in products if p.get("asin")}
    cat_of = lambda k: gs.CATEGORY_PAGE.get((by_key.get(k) or {}).get("category"), None)
    prod = {}

    def add(k, field, n):
        if k in by_key and n:
            prod.setdefault(k, {"youtube_views": 0, "telegram_views": 0, "site_clicks": 0})[field] += n

    vid_to_key = {}
    for hk, h in (yt_history or {}).items():
        if isinstance(h, dict) and h.get("video_id"):
            vid_to_key[h["video_id"]] = hk.split("|", 1)[0]
    for vid, (views, _t, _p) in (yt or {}).items():
        add(vid_to_key.get(vid), "youtube_views", views)
    for asin, views, _d in tg or []:
        add(by_asin.get(asin or ""), "telegram_views", views)
    for path, n in (ga4_clicks or {}).items():
        m = re.match(r"/p/([a-z0-9]{10})\.html", path or "")
        if m:
            add(by_asin.get(m.group(1).upper()), "site_clicks", n)
    for asin, n in (owner_clicks or {}).items():   # e.g. Wishlink clicks the owner shared (no API there)
        add(by_asin.get(str(asin).upper()), "site_clicks", int(n or 0))
    # category signal: product signals + clicks on category pages; clicks weigh 20x a view
    cat = {}
    for k, s in prod.items():
        c = cat_of(k)
        if c:
            cat[c] = cat.get(c, 0) + s["youtube_views"] + s["telegram_views"] + 20 * s["site_clicks"]
    for path, n in (ga4_clicks or {}).items():
        page = (path or "").lstrip("/")
        if page in set(gs.CATEGORY_PAGE.values()):
            cat[page] = cat.get(page, 0) + 20 * n
    total = sum(cat.values()) or 0
    new_w = {c: round(v / total, 3) for c, v in cat.items()} if total else {}
    prev = (previous or {}).get("category_weight") or {}
    weights = {c: round(SMOOTH * new_w.get(c, 0) + (1 - SMOOTH) * prev.get(c, 0), 3) for c in set(new_w) | set(prev)}
    top = max((s["youtube_views"] + s["telegram_views"] + 20 * s["site_clicks"] for s in prod.values()), default=0)
    boost = {k: round(3 * (s["youtube_views"] + s["telegram_views"] + 20 * s["site_clicks"]) / top, 2)
             for k, s in prod.items()} if top else {}
    winners = sorted(({"product": k, "title": (by_key[k].get("title") or "")[:70], **s} for k, s in prod.items()),
                     key=lambda w: -(w["youtube_views"] + w["telegram_views"] + 20 * w["site_clicks"]))[:5]
    return {"category_weight": dict(sorted(weights.items(), key=lambda x: -x[1])), "product_boost": boost,
            "winners": winners}


def load():
    d = gs.load_json(OUT, {})
    return d if isinstance(d, dict) else {}


def category_weight(page):
    return float((load().get("category_weight") or {}).get(page, 0) or 0)


def product_boost(key):
    return float((load().get("product_boost") or {}).get(str(key), 0) or 0)


def run(network=True, opener=None, today=None):
    day = today or dt.date.today()
    products = gs.load_json(gs.DATA / "products.json", [])
    previous = load()
    notes, yt, tg, ga4c, ga4s, pins = [], {}, [], {}, {}, None
    if network:
        for name, fn in (("youtube", lambda: youtube_views(opener)), ("telegram", lambda: telegram_views(opener)),
                         ("ga4", ga4_signals), ("pinterest", lambda: pinterest_pins(opener))):
            try:
                val = fn()
                if name == "youtube":
                    yt = val
                elif name == "telegram":
                    tg = val
                elif name == "ga4":
                    ga4c, ga4s = val
                else:
                    pins = val
            except Exception as e:  # noqa: BLE001
                notes.append(f"{name}: unavailable ({str(e)[:100]})")
    hist = gs.load_json(gs.DATA / "history" / "youtube.json", {})
    owner = gs.load_json(gs.DATA / "seo" / "owner-signals.json", {})
    owner_clicks = owner.get("clicks") if isinstance(owner, dict) else {}
    res = learn(products, yt, tg, ga4c, hist if isinstance(hist, dict) else {}, previous, owner_clicks)
    rec = {"date": str(day), **res, "sources": {
        "youtube_videos": len(yt), "youtube_views_total": sum(v[0] for v in yt.values()),
        "telegram_posts": len(tg), "telegram_views_total": sum(v for _, v, _ in tg),
        "site_outbound_clicks_7d": sum(ga4c.values()), "site_sessions_7d": sum(ga4s.values()),
        "sessions_by_source_7d": ga4s, "pinterest_pins_listed": pins, "search_console": gsc_totals()},
        "notes": notes}
    gs.save_json(OUT, rec)
    write_report(rec, yt)
    gs.log(NAME, f"learned from {len(yt)} Shorts, {len(tg)} Telegram posts, {sum(ga4c.values())} site clicks; "
                 f"top category {next(iter(rec['category_weight']), 'none')}" + (f"; {'; '.join(notes)}" if notes else ""))
    return rec


def write_report(rec, yt):
    s = rec["sources"]
    lines = [f"# What worked ({rec['date']})", "",
             "Read by: guide_writer (topic order), pin_plan (category pin order), video_pipeline (Short ranking).", "",
             "## Signals", f"- YouTube: {s['youtube_videos']} recent Shorts, {s['youtube_views_total']} views in total",
             f"- Telegram: {s['telegram_posts']} recent posts, {s['telegram_views_total']} views in total",
             f"- Website (GA4, consent-gated): {s['site_sessions_7d']} sessions and {s['site_outbound_clicks_7d']} store "
             f"clicks in 7 days; sources {s['sessions_by_source_7d'] or '-'}",
             f"- Pinterest: {s['pinterest_pins_listed']} pins listed on the profile feed",
             f"- Search Console: {s['search_console'] or 'no data file yet'}", "", "## Category weights (0-1)"]
    lines += [f"- {c}: {w}" for c, w in rec["category_weight"].items()] or ["- no signal yet"]
    lines += ["", "## Best performers"]
    lines += [f"- {w['title']} ({w['product']}): YouTube {w['youtube_views']}, Telegram {w['telegram_views']}, "
              f"site clicks {w['site_clicks']}" for w in rec["winners"]] or ["- none yet"]
    top_videos = sorted(yt.items(), key=lambda x: -x[1][0])[:5]
    lines += ["", "## Shorts by views"] + [f"- {v[0]} views: {v[1][:70]} ({v[2]})" for _, v in top_videos]
    if rec["notes"]:
        lines += ["", "## Unavailable sources"] + [f"- {n}" for n in rec["notes"]]
    out = gs.ROOT / "reports" / "seo" / rec["date"] / "learning.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(lines) + "\n")
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--no-network", action="store_true")
    sub.add_parser("show")
    a = ap.parse_args(argv)
    if a.cmd == "run":
        run(network=not a.no_network)
        return 0
    print(json.dumps(load(), ensure_ascii=False, indent=1)[:4000])
    return 0


if __name__ == "__main__":
    sys.exit(main())
