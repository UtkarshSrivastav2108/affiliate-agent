#!/usr/bin/env python3
"""Daily original Hindi articles on the Going Social Blogger blog (owner, 2 Dec 2026: "रोज के 10 blog post,
proper SEO-optimized"). Blog: goingsocialofficial.blogspot.com (BLOGGER_BLOG_ID; OAuth via BLOGGER_* in .env).

Each post answers ONE real Google autocomplete search from data/seo/keyword-map.json (about 600 searches in 63
clusters), so no two posts target the same search. It is written fresh by the Claude CLI with no tools (only the
facts we give it), checked by validate(), and ends with our own links: the cluster's guide on the site and the
listed products' pages there (never Amazon links on Blogger, never prices). Copies of site guides are never posted
(auto_syndicate posts short summaries separately).

Pace: new blogs that post 10 auto-written articles a day from day one look like spam blogs to Blogger, so the daily
cap ramps from the first post: 4 a day in week 1, 7 in week 2, then 10 (data/automation.json blogger_writer).
Runs three times a day (.github/workflows/blogger.yml); each run posts up to its share of what is left for the day.

  python3 scripts/blogger_writer.py run [--max N] [--dry-run]
  python3 scripts/blogger_writer.py next          # the next searches that would be written
Log: data/seo/blogger-log.json (one entry per published post).

--target wpcom (2 Dec 2026, owner: "seo kro aur"): the same writer also posts DIFFERENT articles to our free
WordPress.com blog goingsocialdeals.wordpress.com (WPCOM_TOKEN/WPCOM_SITE in .env, one-time OAuth; app
"Going Social Publisher"). A search written for one blog is never written again for the other (no duplicate
content); its own log is data/seo/wpcom-log.json and its own ramp (automation.json wpcom_writer).
"""
import argparse
import datetime as dt
import html
import json
import math
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gs_common as gs  # noqa: E402
import guide_writer as gw  # noqa: E402

NAME = "blogger-writer"
LOG = gs.DATA / "seo" / "blogger-log.json"
WP_LOG = gs.DATA / "seo" / "wpcom-log.json"
TARGET = "blogger"
KEYWORDS = gs.DATA / "seo" / "keyword-map.json"
RAMP = (4, 7, 10)            # posts per day in week 1, week 2, from week 3 on
RUNS_PER_DAY = 3
MIN_WORDS = 450
ALLOWED_TAGS = {"h2", "h3", "p", "ul", "ol", "li", "strong", "em", "b", "i", "br"}
BANNED = re.compile(r"₹|\brs\.?\s?\d|\bprice\b|discount|\boffer\b|rating|\bstars?\b|review|commission|guarantee|"
                    r"कीमत|दाम|डिस्काउंट|छूट|रेटिंग|रिव्यू|कमीशन|गारंटी|इलाज|बीमारी ठीक|cure", re.I)


def today_ist():
    return (dt.datetime.utcnow() + dt.timedelta(hours=5, minutes=30)).date()


def cfg():
    key = "wpcom_writer" if TARGET == "wpcom" else "blogger_writer"
    a = gs.load_json(gs.DATA / "automation.json", {}).get(key, {})
    return {"enabled": a.get("enabled", True), "ramp": tuple(a.get("ramp", RAMP))}


def log_path():
    return WP_LOG if TARGET == "wpcom" else LOG


def load_log():
    return gs.load_json(log_path(), [])


def used_queries():
    """Searches already written for EITHER blog (each search gets one article across both)."""
    return {e["query"].lower() for f in (LOG, WP_LOG) for e in gs.load_json(f, []) if e.get("status") == "published"}


def daily_cap(log, today, ramp=RAMP):
    pub = [e for e in log if e.get("status") == "published"]
    if not pub:
        return ramp[0]
    first = min(dt.date.fromisoformat(e["date"]) for e in pub)
    week = (today - first).days // 7
    return ramp[min(week, len(ramp) - 1)]


def no_answer(why):
    return str(why or "").startswith("answer unreadable")


def topics(km=None, log=None):
    """Unused searches, devotional/Hindi-first clusters and high priority first, one search per post."""
    real = km is None   # tests pass their own keyword map and log
    km = km or gs.load_json(KEYWORDS, {})
    # a search whose answer never arrived (Claude down or at its limit) was not judged, so it stays available
    used = {e["query"].lower() for e in (log if log is not None else load_log()) if not no_answer(e.get("why"))}
    if real:
        used |= used_queries()
    pri = {"high": 0, "medium": 1, "low": 2}
    out = []
    for c in km.get("clusters", []):
        if c["id"] in gw.SKIP_CLUSTERS:
            continue
        dev = 0 if gw.DEVOTIONAL_TOPIC.search(c["id"]) else 1
        for i, q in enumerate(c.get("queries", [])):
            if q.lower() not in used:
                out.append((i, dev, pri.get(c.get("priority"), 1), q, c))
    # round-robin over clusters (the i-th search of every cluster before the (i+1)-th), devotional first
    out.sort(key=lambda t: (t[0], t[1], t[2]))
    return [(q, c) for _, _, _, q, c in out]


def products_for(cluster):
    by = {p["asin"]: p for p in gs.load_json(gs.DATA / "products.json", [])}
    return [by[a] for a in cluster.get("products", []) if a in by]


def prompt(query, cluster, products, today):
    cat = "\n".join(f'- {p["title"]} ({p.get("category", "")}): {p.get("blurb", "")}' for p in products) or "- (none)"
    return f"""You write one original blog article in simple, natural HINDI (Devanagari) for Indian readers in Tier 2/3 towns.

Main search to answer (people type exactly this into Google): "{query}"
Related searches: {json.dumps(cluster.get("queries", [])[:8], ensure_ascii=False)}
Products our site lists for this topic (facts ONLY from these lines, say "listing के अनुसार"):
{cat}

Write a genuinely useful article that fully answers the main search, better than a thin listicle:
- 600 to 900 words. Short paragraphs. Simple words. Brand names, units and words people search in English may stay in English.
- Start with a 2-3 sentence direct answer to the search (AI answer engines quote such passages).
- Then 3 to 5 sections, each with an <h2> heading phrased like a question or a clear sub-topic, practical tips,
  common mistakes to avoid, and how to choose/use/place/care, whatever fits the search.
- End with an <h2> "अक्सर पूछे जाने वाले सवाल" section with 3-4 questions (<h3>) and short direct answers (<p>).
- Religious or Vastu points are traditions ("मान्यता है"), never rules, promises or results. No medical claims.
- Never mention prices, discounts, offers, ratings, stars, reviews, delivery, stock, commission or guarantees.
- No links, no URLs, no emojis, no markdown. HTML tags allowed: h2 h3 p ul ol li strong em.
- title: 35-65 characters, must contain the main search words as people type them (keep them in Latin letters
  if the search is in Latin letters), plus a short Hindi part, e.g. "Mahadev painting for living room: सही साइज़ कैसे चुनें".
  No year, no clickbait.
- labels: 3-5 short topic labels (Hindi or the search words).
Answer with ONE JSON object only (no markdown fence): {{"title": "...", "labels": ["..."], "html": "..."}}
Today is {today}."""


def words(h):
    return len(re.sub(r"<[^>]+>", " ", h).split())


def validate(post, query, used_titles):
    errs = []
    t, body, labels = post.get("title", "").strip(), post.get("html", ""), post.get("labels", [])
    if not 30 <= len(t) <= 75:
        errs.append(f"title length {len(t)}")
    q_words = [w for w in re.findall(r"[a-z0-9]+", query.lower()) if len(w) > 2 and w not in {"for", "the", "and", "with"}]
    if q_words and sum(w in t.lower() for w in q_words) < max(1, math.ceil(len(q_words) / 2)):
        errs.append("title misses the search words")
    if t.lower() in used_titles:
        errs.append("title already used")
    if not (isinstance(labels, list) and 2 <= len(labels) <= 6 and all(isinstance(x, str) and x.strip() for x in labels)):
        errs.append("labels")
    if words(body) < MIN_WORDS:
        errs.append(f"only {words(body)} words")
    if len(re.findall(r"<h2\b", body)) < 3:
        errs.append("fewer than 3 h2 sections")
    if not re.search(r"<h2[^>]*>[^<]*(सवाल|FAQ)", body):
        errs.append("no FAQ section")
    bad_tags = {x.lower() for x in re.findall(r"</?([a-zA-Z0-9]+)", body)} - ALLOWED_TAGS
    if bad_tags:
        errs.append(f"tags {sorted(bad_tags)}")
    if re.search(r"https?://|www\.|\.com\b", body):
        errs.append("contains a link")
    text = html.unescape(re.sub(r"<[^>]+>", " ", body))
    if BANNED.search(text) or BANNED.search(t):
        errs.append(f"banned word: {(BANNED.search(text) or BANNED.search(t)).group(0)}")
    if gw.devanagari_share(text) < gw.HINDI_MIN:
        errs.append("not mostly Hindi")
    return errs


def footer(cluster, products):
    site = gs.SITE_URL
    parts = []
    tgt = cluster.get("target") or ""
    if tgt and cluster.get("target_status") == "existing" and (gs.ROOT / "deals-site" / tgt.lstrip("/")).exists():
        parts.append(f'<p><strong>पूरी गाइड पढ़ें:</strong> <a href="{site}{tgt}">{html.escape(site.split("//")[1] + tgt)}</a></p>')
    links = []
    for p in products[:5]:
        page = gs.ROOT / "deals-site" / "p" / f'{p["asin"].lower()}.html'
        if page.exists():
            links.append(f'<li><a href="{site}/p/{p["asin"].lower()}.html">{html.escape(p["title"][:90])}</a></li>')
    if links:
        parts.append("<p><strong>हमारी सूची के प्रोडक्ट:</strong></p><ul>" + "".join(links) + "</ul>")
    parts.append(f'<p><em>और हिंदी गाइड: <a href="{site}/hindi-guides.html">Going Social Deals</a>. '
                 "हमारी साइट के प्रोडक्ट लिंक affiliate links हैं (#ad).</em></p>")
    return "".join(parts)


def publish(title, body, labels, opener=None):
    import auto_syndicate as syn
    token = syn.oauth_token("BLOGGER", opener)
    res = gs.http_json("POST", f"https://www.googleapis.com/blogger/v3/blogs/{gs.env('BLOGGER_BLOG_ID')}/posts/",
                       headers={"Authorization": f"Bearer {token}"},
                       body={"kind": "blogger#post", "title": title, "content": body, "labels": labels}, opener=opener)
    return res.get("url")


def publish_wpcom(title, body, labels, opener=None):
    site = gs.env("WPCOM_SITE")
    res = gs.http_json("POST", f"https://public-api.wordpress.com/rest/v1.1/sites/{site}/posts/new",
                       headers={"Authorization": f"Bearer {gs.env('WPCOM_TOKEN')}"},
                       body={"title": title, "content": body, "tags": ",".join(labels), "status": "publish"},
                       opener=opener)
    return res.get("URL")


def write_one(query, cluster, today, ask=None, used_titles=()):
    ask = ask or gw.ask_claude
    prods = products_for(cluster)
    text = prompt(query, cluster, prods, today)
    post, errs = None, ["no answer"]
    for attempt in range(2):
        try:
            post = gw.parse(ask(text if attempt == 0 else text + "\n\nYour last answer failed these checks, fix them: "
                               + "; ".join(errs)))
        except Exception as e:  # noqa: BLE001
            errs = [f"answer unreadable: {e}"]
            continue
        errs = validate(post or {}, query, used_titles) if post else ["empty"]
        if not errs:
            break
    return (post, prods, []) if not errs else (None, prods, errs)


def run(max_posts=None, dry_run=False, today=None, ask=None, pub=None, runs_left=None):
    today = today or today_ist()
    c = cfg()
    if not c["enabled"]:
        gs.log(NAME, "disabled in data/automation.json")
        return 0
    keys = (("WPCOM_SITE", "WPCOM_TOKEN") if TARGET == "wpcom" else
            ("BLOGGER_BLOG_ID", "BLOGGER_CLIENT_ID", "BLOGGER_CLIENT_SECRET", "BLOGGER_REFRESH_TOKEN"))
    status, missing = gs.integration_status(*keys)
    if status != gs.CONFIGURED and not dry_run:
        gs.log(NAME, f"{gs.NOT_CONFIGURED} (missing {', '.join(missing)})")
        return 0
    log = load_log()
    cap = daily_cap(log, today, c["ramp"])
    done_today = daily_count(log, today.isoformat())
    left = max(0, cap - done_today)
    if runs_left is None:  # three runs a day (IST ~06:30, 12:30, 18:30): spread what is left
        h = (dt.datetime.utcnow() + dt.timedelta(hours=5, minutes=30)).hour
        runs_left = 3 if h < 12 else 2 if h < 18 else 1
    share = math.ceil(left / max(1, runs_left))
    n = min(share, max_posts) if max_posts else share
    gs.log(NAME, f"cap {cap}/day, {done_today} done today, writing {n} now")
    used_titles = {e["title"].lower() for e in log if e.get("title")}
    posted = silent = 0
    for query, cluster in topics(log=log):
        if posted >= n:
            break
        post, prods, errs = write_one(query, cluster, today, ask, used_titles)
        if not post:
            gs.log(NAME, f"skip '{query}': {'; '.join(errs)[:200]}")
            if no_answer("; ".join(errs)):
                silent += 1
                if silent >= 2:   # the writer itself is down: stop, the next run tries again
                    gs.log(NAME, "FAILED: no answer from Claude twice, stopping this run")
                    break
                continue
            silent = 0
            if not dry_run:
                log.append({"date": today.isoformat(), "query": query, "cluster": cluster["id"], "title": "",
                            "status": "rejected", "why": "; ".join(errs)[:200]})
            continue
        body = post["html"] + footer(cluster, prods)
        labels = [x.strip()[:40] for x in post["labels"]][:5]
        if dry_run:
            gs.log(NAME, f"DRY RUN '{post['title']}' ({words(post['html'])} words) for '{query}'")
            posted += 1
            continue
        url = (pub or (publish_wpcom if TARGET == "wpcom" else publish))(post["title"], body, labels)
        log.append({"date": today.isoformat(), "query": query, "cluster": cluster["id"], "title": post["title"],
                    "url": url, "words": words(post["html"]), "status": "published"})
        used_titles.add(post["title"].lower())
        gs.save_json(log_path(), log)
        gs.log(NAME, f"published {url} ('{post['title']}')")
        posted += 1
    if not dry_run:
        gs.save_json(log_path(), log)
    return 0


def daily_count(log, day):
    return sum(e["date"] == day and e.get("status") == "published" for e in log)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["run", "next"])
    ap.add_argument("--max", type=int)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--target", choices=["blogger", "wpcom"], default="blogger")
    a = ap.parse_args(argv)
    global TARGET, NAME
    TARGET = a.target
    if TARGET == "wpcom":
        NAME = "wpcom-writer"
    if a.cmd == "next":
        for q, c in topics()[:10]:
            print(f"{c['id']:32} {q}")
        return 0
    return run(a.max, a.dry_run)


if __name__ == "__main__":
    sys.exit(main())
