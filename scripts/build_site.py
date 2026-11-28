#!/usr/bin/env python3
"""Build the product pages of the deals site from data/products.json.

Generates:
  deals-site/picks.html        every product, grouped by category, with filter chips
  deals-site/devotional.html   devotional categories only (Shiva art, idols, keychains)

Amazon rules followed: no prices or Amazon images (those are allowed only via
PA-API), every link carries the Associates tag, links are rel="sponsored".
Run:  python3 scripts/build_site.py
"""
import html
import json
import os
import re
from collections import OrderedDict
from pathlib import Path
from urllib.parse import quote

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data" / "products.json"
SITE = ROOT / "deals-site"

DEVOTIONAL = ["Shiva Paintings", "Deity Paintings", "Car Dashboard Idols", "Keychains", "Devotional"]
ORDER = DEVOTIONAL + ["Electronics", "Home & Kitchen", "Personal Care", "Car Accessories",
                      "Gifts & Decor", "Fashion", "Beauty"]
ICONS = {
    "Shiva Paintings": "🔱", "Deity Paintings": "🖼️", "Car Dashboard Idols": "🚗",
    "Keychains": "🔑", "Devotional": "📿", "Electronics": "🎧", "Home & Kitchen": "🍳",
    "Personal Care": "🪒", "Car Accessories": "🛞", "Gifts & Decor": "🎁",
    "Fashion": "👜", "Beauty": "💄",
}
STORE_LABEL = {"amazon": "Amazon", "wishlink": "Amazon", "flipkart": "Flipkart", "meesho": "Meesho"}


def env(key, default=""):
    """Read a value from the project .env without printing anything."""
    path = ROOT / ".env"
    if path.exists():
        for line in path.read_text().splitlines():
            if line.startswith(key + "="):
                return line.split("=", 1)[1].strip()
    return os.environ.get(key, default)


def affiliate_url(p, tag):
    store = p.get("store", "amazon")
    if store == "amazon":
        return f"https://www.amazon.in/dp/{p['asin']}?tag={quote(tag)}"
    return p["url"]  # Flipkart/Meesho: url must already be an affiliate link (Cuelinks)


def slug(s):
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")


def card(p, tag):
    e = html.escape
    s = p.get("store", "amazon")
    store = p.get("store_name") or STORE_LABEL.get(s) or s.title()
    return f"""
      <article class="card" id="{e(p.get('asin') or slug(p['title'])[:40])}" data-cat="{e(slug(p['category']))}">
        <div class="card-top"><span class="ico">{ICONS.get(p['category'], '🏷️')}</span><span class="tag">{e(p['category'])}</span></div>
        <h3>{e(p['title'])}</h3>
        <p>{e(p.get('blurb', ''))}</p>
        <a class="btn btn-primary" href="{e(affiliate_url(p, tag))}" target="_blank" rel="sponsored nofollow noopener">Check price on {store}</a>
      </article>"""


PAGE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<link rel="icon" href="/favicon.ico?v=2" sizes="any">
<link rel="icon" type="image/png" sizes="32x32" href="/favicon-32.png?v=2">
<link rel="icon" type="image/png" sizes="192x192" href="/icon.png?v=2">
<link rel="apple-touch-icon" href="/apple-touch-icon.png?v=2">
<title>{title}</title>
<meta name="description" content="{desc}">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Plus+Jakarta+Sans:wght@400;500;600;700;800&display=swap" rel="stylesheet">
<style>
  :root {{
    --pink:#e9008a; --purple:#a83ba8; --blue:#24aae0;
    --grad:linear-gradient(100deg,var(--pink) 0%,var(--purple) 50%,var(--blue) 100%);
    --bg:#fbf9fc; --surface:#ffffff; --text:#17131c; --muted:#5d5866; --line:#ebe6ef; --link:#c20073; --chip:#f6eef6;
  }}
  @media (prefers-color-scheme: dark) {{ :root:not([data-theme="light"]) {{
    --bg:#0f0d13; --surface:#18151e; --text:#f4f1f7; --muted:#a69fb0; --line:#2a2531; --link:#ff5cb4; --chip:#221c29; }} }}
  :root[data-theme="dark"] {{ --bg:#0f0d13; --surface:#18151e; --text:#f4f1f7; --muted:#a69fb0; --line:#2a2531; --link:#ff5cb4; --chip:#221c29; }}
  * {{ box-sizing:border-box; }}
  body {{ margin:0; background:var(--bg); color:var(--text); font:16px/1.6 "Plus Jakarta Sans",system-ui,-apple-system,"Segoe UI",Roboto,sans-serif; }}
  a {{ color:var(--link); }}
  .wrap {{ max-width:1080px; margin:0 auto; padding:0 16px; }}
  header {{ position:sticky; top:0; z-index:10; background:color-mix(in srgb,var(--bg) 85%,transparent);
    backdrop-filter:blur(10px); -webkit-backdrop-filter:blur(10px); border-bottom:1px solid var(--line); }}
  .bar {{ display:flex; align-items:center; justify-content:space-between; height:64px; gap:12px; }}
  .brand {{ display:flex; align-items:center; gap:10px; text-decoration:none; color:var(--text); font-weight:700; }}
  .brand-mark {{ width:36px; height:36px; border-radius:10px; background:#fff; display:grid; place-items:center; box-shadow:0 0 0 1px var(--line); }}
  .brand-mark img {{ width:28px; height:auto; display:block; }}
  .btn {{ display:inline-flex; align-items:center; justify-content:center; gap:8px; border-radius:999px; padding:11px 18px;
    font-weight:700; font-size:14px; text-decoration:none; white-space:nowrap; }}
  .btn-primary {{ background:var(--grad); color:#fff; }}
  h1 {{ font-size:clamp(1.9rem,5vw,3rem); line-height:1.1; letter-spacing:-.02em; margin:48px 0 10px; }}
  .grad-text {{ background:var(--grad); -webkit-background-clip:text; background-clip:text; color:transparent; }}
  .lede {{ color:var(--muted); max-width:60ch; margin:0 0 24px; }}
  .chips {{ display:flex; flex-wrap:wrap; gap:8px; margin-bottom:28px; }}
  .chip {{ border:0; cursor:pointer; font:inherit; font-size:14px; font-weight:600; padding:8px 14px; border-radius:999px;
    background:var(--chip); color:var(--text); }}
  .chip[aria-pressed="true"] {{ background:var(--grad); color:#fff; }}
  h2 {{ font-size:1.35rem; margin:36px 0 14px; }}
  .grid {{ display:grid; grid-template-columns:repeat(auto-fill,minmax(250px,1fr)); gap:14px; }}
  .card {{ background:var(--surface); border-radius:16px; padding:18px; box-shadow:0 0 0 1px var(--line); display:flex; flex-direction:column; gap:8px; }}
  .card-top {{ display:flex; align-items:center; gap:8px; }}
  .ico {{ font-size:22px; }}
  .tag {{ font-size:12px; font-weight:600; color:var(--muted); background:var(--chip); padding:3px 10px; border-radius:999px; }}
  .card h3 {{ font-size:15px; line-height:1.4; margin:4px 0 0; }}
  .card p {{ font-size:14px; color:var(--muted); margin:0; flex:1; }}
  .card .btn {{ margin-top:6px; }}
  .note {{ font-size:13px; color:var(--muted); margin:28px 0 0; }}
  footer {{ margin-top:56px; padding:32px 0 48px; color:var(--muted); font-size:14px; border-top:1px solid var(--line); }}
  footer p {{ margin:0 0 8px; max-width:80ch; }}
  @media (max-width:520px) {{ .bar .btn span {{ display:none; }} }}
</style>
</head>
<body>
<header>
  <div class="wrap bar">
    <a class="brand" href="/"><span class="brand-mark"><img src="/logo.png" alt="" width="28" height="22"></span>Going Social Deals</a>
    <a class="btn btn-primary" href="https://t.me/goingsocial" target="_blank" rel="noopener">✈︎ <span>Join Telegram</span></a>
  </div>
</header>
<main class="wrap">
  <h1>{h1}</h1>
  <p class="lede">{lede}</p>
  <div class="chips" role="group" aria-label="Filter by category">
    <button class="chip" aria-pressed="true" data-filter="all">All ({count})</button>{chips}
  </div>
  {sections}
  <p class="note">Prices change often and are shown on the store page. Tap "Check price" to see today's price.</p>
</main>
<footer>
  <div class="wrap">
    <p>Links on this page are affiliate links. We may earn a commission at no extra cost to you. As an Amazon Associate we earn from qualifying purchases.</p>
    <p>© 2026 Going Social · <a href="/">Home</a> · <a href="/picks.html">All picks</a> · <a href="/trending.html">Trending</a> · <a href="/devotional.html">Devotional</a> · <a href="/home-decor.html">Home decor</a> · <a href="/electronics.html">Electronics</a> · <a href="/home-kitchen.html">Home &amp; kitchen</a> · <a href="/privacy.html">Privacy policy</a></p>
  </div>
</footer>
<script>
  const chips = document.querySelectorAll('.chip');
  chips.forEach(c => c.addEventListener('click', () => {{
    chips.forEach(x => x.setAttribute('aria-pressed', x === c));
    const f = c.dataset.filter;
    document.querySelectorAll('section[data-cat]').forEach(s => {{
      s.hidden = !(f === 'all' || s.dataset.cat === f);
    }});
  }}));
</script>
</body>
</html>
"""


def render(products, tag, title, desc, h1, lede):
    groups = OrderedDict()
    for cat in ORDER:
        items = [p for p in products if p["category"] == cat]
        if items:
            groups[cat] = items
    for p in products:  # any category not in ORDER
        groups.setdefault(p["category"], []).append(p) if p["category"] not in ORDER else None
    chips = "".join(
        f'\n    <button class="chip" aria-pressed="false" data-filter="{slug(c)}">{ICONS.get(c, "🏷️")} {html.escape(c)} ({len(v)})</button>'
        for c, v in groups.items())
    sections = "".join(
        f'\n  <section data-cat="{slug(c)}"><h2>{ICONS.get(c, "🏷️")} {html.escape(c)}</h2><div class="grid">'
        + "".join(card(p, tag) for p in v) + "\n  </div></section>"
        for c, v in groups.items())
    return PAGE.format(title=html.escape(title), desc=html.escape(desc), h1=h1, lede=html.escape(lede),
                       count=sum(len(v) for v in groups.values()), chips=chips, sections=sections)


def main():
    # Website-specific tracking ID if the owner created one (Associates report then splits
    # website vs Telegram vs Instagram); otherwise the main tag.
    tag = env("AMAZON_TAG_WEB") or env("AMAZON_TRACKING_ID")
    if not tag:
        raise SystemExit("AMAZON_TRACKING_ID missing in .env")
    products = json.loads(DATA.read_text())
    (SITE / "picks.html").write_text(render(
        products, tag,
        "All picks | Going Social Deals",
        "Handpicked products from Amazon India: electronics, home and kitchen, car accessories, gifts, fashion and devotional items.",
        'Our <span class="grad-text">handpicked</span> products',
        "Useful, popular products across categories. Tap any product to see today's price on the store."))
    dev = [p for p in products if p["category"] in DEVOTIONAL]
    (SITE / "devotional.html").write_text(render(
        dev, tag,
        "Shiva paintings, car dashboard idols & devotional gifts | Going Social Deals",
        "Lord Shiva and Mahadev paintings, deity wall art, car dashboard idols, keychains and devotional gifts from Amazon India.",
        'Mahadev &amp; <span class="grad-text">devotional</span> picks',
        "Shiva paintings, deity wall art, car dashboard idols, keychains and pooja essentials."))
    print(f"picks.html: {len(products)} products | devotional.html: {len(dev)} products")

    # One SEO page per category group: (file, categories, <title>, description, h1, lede)
    groups = [
        ("home-decor.html", ["Home Decor", "Gifts & Decor"],
         "Home decor finds on Amazon India: wall art, lamps, showpieces | Going Social Deals",
         "Well-rated home decor from Amazon India: moon lamps, wall art, showpieces, photo frames and more.",
         'Home <span class="grad-text">decor</span> finds', "Well-rated wall art, lamps, showpieces and frames to refresh a room."),
        ("electronics.html", ["Electronics"],
         "Budget electronics on Amazon India: earbuds, smartwatches, power banks | Going Social Deals",
         "Well-rated budget earbuds, neckbands, smartwatches, power banks and speakers from Amazon India.",
         'Budget <span class="grad-text">electronics</span>', "Earbuds, smartwatches, power banks and speakers from brands people trust."),
        ("home-kitchen.html", ["Home & Kitchen"],
         "Home & kitchen essentials on Amazon India: kettles, mixers, storage | Going Social Deals",
         "Well-rated kettles, mixer grinders, choppers, lunch boxes and storage containers from Amazon India.",
         'Home &amp; <span class="grad-text">kitchen</span> essentials', "Kettles, mixers, choppers, tiffins and storage that buyers rate well."),
        ("grooming.html", ["Personal Care", "Beauty"],
         "Grooming & personal care on Amazon India: trimmers, hair dryers | Going Social Deals",
         "Well-rated beard trimmers, hair dryers and personal care products from Amazon India.",
         'Grooming &amp; <span class="grad-text">care</span>', "Trimmers, hair dryers and everyday care products buyers rate well."),
        ("car.html", ["Car Accessories", "Car Dashboard Idols"],
         "Car accessories & dashboard idols on Amazon India | Going Social Deals",
         "Car dashboard idols (Shiva, Hanuman, Ganesha) and useful car accessories from Amazon India.",
         'For your <span class="grad-text">car</span>', "Dashboard idols and handy car accessories."),
        ("fashion.html", ["Fashion"],
         "Fashion accessories on Amazon India: wallets, backpacks, watches | Going Social Deals",
         "Well-rated wallets, backpacks, belts and watches from Amazon India.",
         'Fashion <span class="grad-text">accessories</span>', "Wallets, backpacks, belts and watches."),
    ]
    pages = ["", "picks.html", "devotional.html", "privacy.html"]
    # Hand-written SEO pages (made by scripts/gen_seo_pages.py); listed only if the file exists.
    for extra in ["bank-offer-calculator.html", "fake-discount-guide.html"]:
        if (SITE / extra).exists():
            pages.append(extra)
    # every guide in deals-site/guides/ (including ones the content agent adds) goes in the sitemap
    pages += sorted(f"guides/{g.name}" for g in (SITE / "guides").glob("*.html"))
    for fname, cats, title, desc, h1, lede in groups:
        items = [p for p in products if p["category"] in cats]
        target = SITE / fname
        if not items:
            if target.exists():
                target.unlink()
            continue
        target.write_text(render(items, tag, title, desc, h1, lede))
        pages.append(fname)
        print(f"{fname}: {len(items)} products")

    # Homepage "Popular picks": 6 well-rated products from higher-commission categories,
    # max 2 per category. Electronics is skipped (Amazon India pays ~0% on many items).
    priority = DEVOTIONAL + ["Home Decor", "Gifts & Decor", "Beauty", "Fashion", "Car Accessories",
                             "Home & Kitchen", "Personal Care"]
    ranked = sorted((p for p in products if p["category"] in priority),
                    key=lambda p: (-(p.get("_stars") or 0), priority.index(p["category"])))
    featured, per_cat = [], {}
    for p in ranked:
        if per_cat.get(p["category"], 0) < 2:
            featured.append(p)
            per_cat[p["category"]] = per_cat.get(p["category"], 0) + 1
        if len(featured) == 6:
            break
    e = html.escape
    # "🔥 Price Drop" badge: only for drops detected by price_drop_watcher.py from PA-API prices.
    drops = json.loads((ROOT / "data" / "price-drops.json").read_text()) if (ROOT / "data" / "price-drops.json").exists() else {}
    drop_keys = {k for k, d in drops.items() if d.get("new") and d.get("old")}
    featured = sorted(featured, key=lambda p: p.get("asin") not in drop_keys)  # drops first
    def badge(p):
        d = drops.get(p.get("asin")) if p.get("asin") in drop_keys and p.get("price_source") == "pa-api" else None
        return f'<span class="badge">🔥 Price Drop · {d["pct"]}% lower</span>' if d else ""
    cards = "".join(
        f'\n        <article class="pick"><div class="pick-top"><span class="ico">{ICONS.get(p["category"], "🏷️")}</span>'
        f'<span>{e(p["category"])}</span></div>{badge(p)}<h3>{e(p["title"])}</h3><p>{e(p.get("blurb", ""))}</p>'
        f'<a class="btn btn-primary" href="{e(affiliate_url(p, tag))}" target="_blank" rel="sponsored nofollow noopener">'
        f'Check price on {e(STORE_LABEL.get(p.get("store", "amazon")) or p.get("store", "store").title())}</a></article>'
        for p in featured)
    index_path = SITE / "index.html"
    page = index_path.read_text()
    start, end = "<!-- FEATURED:START -->", "<!-- FEATURED:END -->"
    if start in page and end in page:
        head, rest = page.split(start, 1)
        _, tail = rest.split(end, 1)
        index_path.write_text(head + start + cards + "\n" + end + tail)
        print(f"index.html: {len(featured)} featured picks")

    # Measurement: every page loads /track.js (outbound-click events). If an Umami Cloud
    # website ID is configured (free Hobby plan), its script is added too; without it,
    # track.js is inert. Injected between markers so re-running is idempotent.
    umami = env("ANALYTICS_UMAMI_WEBSITE_ID")
    snippet = "<!-- ANALYTICS:START -->\n"
    if umami:
        snippet += f'<script defer src="https://cloud.umami.is/script.js" data-website-id="{html.escape(umami)}"></script>\n'
    snippet += '<script defer src="/track.js"></script>\n<!-- ANALYTICS:END -->\n'
    for page_file in SITE.rglob("*.html"):
        text = page_file.read_text(encoding="utf-8")
        if "</body>" not in text or page_file.name.startswith("google"):
            continue
        text = re.sub(r"<!-- ANALYTICS:START -->.*?<!-- ANALYTICS:END -->\n?", "", text, flags=re.S)
        page_file.write_text(text.replace("</body>", snippet + "</body>", 1), encoding="utf-8")

    # Pinterest RSS feed is built by scripts/build_feed.py (needs Pillow for the pin images).

    # Campaign landing pages (campaign engine): one page per ACTIVE campaign that has a page slug and
    # >= min_products verified products. No prices/discounts (none verified). Pages of campaigns that are
    # no longer active are removed so expired sales stop being promoted.
    try:
        import campaigns as campaign_engine
        all_camps = campaign_engine.campaigns()
    except Exception as ex:  # never break the site build because of campaign data
        print("campaign pages skipped:", ex)
        all_camps = []
    for c in all_camps:
        if not c.get("page"):
            continue
        target = SITE / c["page"]
        items = campaign_engine.products_for(c, products)
        if c["status"] != "active" or len(items) < c.get("min_products", 4):
            if target.exists():
                target.unlink()
            continue
        items = sorted(items, key=lambda p: -campaign_engine.score_offer(p, c))
        sale, ev = c.get("sale") or {}, c.get("event") or {}
        if sale:
            how = {"confirmed": "as announced", "reported": "dates as reported in the news"}.get(sale["confidence"], sale["confidence"])
            when = (f"The {sale['name']} is on (from {sale.get('start')}"
                    + (f" to {sale['end']}" if sale.get("end") else ", end date not announced") + f"; {how}). ")
        elif ev:
            when = f"{ev['name']} is on {ev['date']}. "
        else:
            when = ""
        lede = (when + "These are our well-rated picks for it. Prices and any sale offers are shown on the store page; "
                "tap to check today's price.")
        target.write_text(render(items, campaign_engine.campaign_tag(c), f"{c['name']} | Going Social Deals",
                                 f"{c['name']}: hand-picked, well-rated products from Amazon India.",
                                 html.escape(c["name"]), lede))
        pages.append(c["page"])
        print(f"{c['page']}: {len(items)} products (campaign {c['id']})")

    # Stable /trending.html from today's daily pool (scripts/daily_pool.py); one page, updated daily.
    import datetime as _dt2
    pool = {}
    for back in range(0, 3):  # today's pool, or the latest one from the last 2 days
        pf = ROOT / "data" / "pool" / f"{_dt2.date.today() - _dt2.timedelta(days=back)}.json"
        if pf.exists():
            pool = json.loads(pf.read_text()); break
    by_key = {(p.get("asin") or p.get("url")): p for p in products}
    pool_products = [by_key[i["key"]] for i in pool.get("items", []) if i.get("key") in by_key]
    if pool_products:
        (SITE / "trending.html").write_text(render(
            pool_products, tag,
            "Trending today on Amazon India: hand-picked finds | Going Social Deals",
            "Today's hand-picked list of well-rated products people are shopping for in India, refreshed daily.",
            'Trending <span class="grad-text">today</span>',
            f"Today's picks (updated {pool.get('date', '')}): trending, seasonal and evergreen favourites. Tap to see today's price on the store."))
        pages.append("trending.html")
        print(f"trending.html: {len(pool_products)} products")

    base = "https://goingsocial-deals.netlify.app/"
    urls = "".join(f"  <url><loc>{base}{p}</loc></url>\n" for p in pages)
    (SITE / "sitemap.xml").write_text(
        f'<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n{urls}</urlset>\n')
    (SITE / "robots.txt").write_text(f"User-agent: *\nAllow: /\nSitemap: {base}sitemap.xml\n")
    print("sitemap.xml:", len(pages), "urls")


if __name__ == "__main__":
    main()
