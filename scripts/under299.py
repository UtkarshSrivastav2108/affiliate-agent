#!/usr/bin/env python3
"""deals-site/under-299.html: products with a VERIFIED price of ₹299 or less (called by build_site.py).

A product qualifies only if ALL of these hold:
  - price_inr is a positive number <= 299
  - price_source is "pa-api", "network-feed" or "earnkaro" (Amazon products: "pa-api" only, per Associates rules).
    The internal `_price_inr` scraped from Amazon pages is never used.
  - price_verified_at (or price_at, written by price_drop_watcher.py) is at most 48 hours old and not in the future
  - it has a valid affiliate link of ours (Amazon with our tag, or an EarnKaro/Cuelinks/Wishlink share link)
  - it is not marked unavailable

Publishing (decided 29 Nov 2026):
  0 products  -> no page is written (any old copy is removed): a page with nothing on it helps nobody.
  1-2         -> page is written with <meta name="robots" content="noindex">, left out of the sitemap and not linked.
  3 or more   -> indexable page, added to sitemap.xml and linked from the homepage and the product-page footers.
The page also hides, in the browser, any card whose verification is older than 48 h, in case it is not rebuilt.
"""
import datetime as dt
import html
import json
import re
import sys
from collections import OrderedDict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gs_common as gs  # noqa: E402
from bank_offers import rs as fmt_inr  # noqa: E402,F401  (shared ₹ formatter)

MAX_PRICE = 299
FRESH_HOURS = 48
MIN_TO_INDEX = 3
PRICE_SOURCES = {"pa-api", "network-feed", "earnkaro"}
FILE = "under-299.html"
URL = "https://goingsocial-deals.netlify.app/" + FILE
STORE = {"amazon": "Amazon", "wishlink": "Amazon", "flipkart": "Flipkart", "meesho": "Meesho", "myntra": "Myntra",
         "ajio": "AJIO"}


def _when(p):
    raw = p.get("price_verified_at") or p.get("price_at")
    if not raw:
        return None
    try:
        t = dt.datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
    except ValueError:
        return None
    return t.astimezone() if t.tzinfo else t.astimezone()  # naive = this machine's local time (IST)


def eligible(products, now=None):
    """Return (ok, rejected[(product, reason)]). Nothing is inferred; missing data means not eligible."""
    now = (now or dt.datetime.now()).astimezone()
    ok, rejected, seen = [], [], set()
    for p in products:
        price, src, store = p.get("price_inr"), p.get("price_source"), p.get("store", "amazon")
        when = _when(p)
        k = gs.product_key(p)
        if not k or not p.get("title"):
            why = "missing id/title"
        elif k in seen:
            why = "duplicate"
        elif not isinstance(price, (int, float)) or isinstance(price, bool) or price <= 0:
            why = "no verified price" + (" (only an internal page price)" if p.get("_price_inr") else "")
        elif src not in PRICE_SOURCES:
            why = f"price source not authorized ({src or 'none'})"
        elif store in ("amazon", "wishlink") and src != "pa-api":
            why = "Amazon prices may be published only from PA-API"
        elif price > MAX_PRICE:
            why = f"price above ₹{MAX_PRICE}"
        elif when is None:
            why = "no verification time"
        elif when > now + dt.timedelta(minutes=5):
            why = "verification time in the future"
        elif now - when > dt.timedelta(hours=FRESH_HOURS):
            why = f"price older than {FRESH_HOURS} h"
        elif p.get("_available") is False or p.get("available") is False:
            why = "unavailable"
        elif not gs.is_our_link(gs.affiliate_link(p, "web")):
            why = "no valid affiliate link"
        else:
            why = None
        if why:
            rejected.append((p, why))
        else:
            seen.add(k)
            ok.append(p)
    ok.sort(key=lambda p: (p["price_inr"], p["title"]))
    return ok, rejected


def verified_label(when):
    return f"verified {when:%-d %b}, {when:%H:%M} {when.tzname() or ''}".strip()


def _image(p):
    """Card image from the shared resolver (scripts/product_images.py: authorized photo, else the ASIN-matched
    product-type illustration, with a load-error fallback chain). Empty when no valid image exists."""
    try:
        import product_images
        entry = product_images.resolve(p, write=False)[0]
    except Exception:
        return ""
    return ("\n        " + product_images.media_html(entry, p.get("title", ""))) if entry else ""


def _card(p, now):
    e = html.escape
    when = _when(p)
    store = p.get("store_name") or STORE.get(p.get("store", "amazon")) or p.get("store", "store").title()
    key = gs.product_key(p)
    pid = re.sub(r"[^A-Za-z0-9]+", "-", p.get("asin") or key)[-40:].strip("-")
    return (f'\n      <article class="deal" id="d-{e(pid)}" data-verified="{e(when.isoformat(timespec="minutes"))}" '
            f'data-price-source="{e(p["price_source"])}">'
            f'{_image(p)}'
            f'\n        <span class="tag">{e(p.get("category", ""))}</span>'
            f'\n        <h3>{e(p["title"])}</h3>'
            f'\n        <p class="price"><b>{fmt_inr(p["price_inr"])}</b> <span>on {e(store)}</span></p>'
            f'\n        <p class="when">{e(verified_label(when))}</p>'
            f'\n        <a class="btn btn-primary" href="{e(gs.affiliate_link(p, "web"))}" target="_blank" '
            f'rel="sponsored nofollow noopener" data-track="under299_product_click" data-product="{e(pid)}" '
            f'data-retailer="{e(store)}" data-category="{e(p.get("category", ""))[:40]}">View Deal</a>'
            f'\n        <p class="disc">Affiliate link · price checked at the time shown; it may have changed.</p>'
            f'\n      </article>')


def render(items, now, indexable):
    e = html.escape
    groups = OrderedDict()
    counts = {}
    for p in items:
        counts[p.get("category", "")] = counts.get(p.get("category", ""), 0) + 1
    for p in items:
        cat = p.get("category", "") if counts[p.get("category", "")] >= 2 else ""
        groups.setdefault(cat, []).append(p)
    if list(groups) == [""] or not any(groups):
        body = '<div class="grid">' + "".join(_card(p, now) for p in items) + "\n    </div>"
    else:
        named = [(c, v) for c, v in groups.items() if c]
        rest = groups.get("", [])
        body = "".join(f'\n    <section><h2>{e(c)}</h2><div class="grid">{"".join(_card(p, now) for p in v)}\n    </div></section>'
                       for c, v in named)
        if rest:
            body += f'\n    <section><h2>More finds</h2><div class="grid">{"".join(_card(p, now) for p in rest)}\n    </div></section>'
    robots = "" if indexable else '\n<meta name="robots" content="noindex, follow">'
    title = "Deals under ₹299 with verified prices | Going Social Deals"
    desc = (f"{len(items)} useful finds under ₹299 from Indian stores. Every price was checked in the last "
            f"{FRESH_HOURS} hours and shows when it was verified.")
    ld = json.dumps({"@context": "https://schema.org", "@type": "CollectionPage", "name": "Deals under ₹299",
                     "url": URL, "description": desc, "inLanguage": "en-IN",
                     "dateModified": now.date().isoformat()}, ensure_ascii=False)
    return f"""<!doctype html>
<html lang="en-IN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">{robots}
<link rel="icon" href="/favicon.ico?v=2" sizes="any">
<link rel="icon" type="image/png" sizes="32x32" href="/favicon-32.png?v=2">
<link rel="apple-touch-icon" href="/apple-touch-icon.png?v=2">
<title>{e(title)}</title>
<meta name="description" content="{e(desc)}">
<link rel="canonical" href="{URL}">
<meta property="og:type" content="website">
<meta property="og:title" content="{e(title)}">
<meta property="og:description" content="{e(desc)}">
<meta property="og:url" content="{URL}">
<meta property="og:image" content="https://goingsocial-deals.netlify.app/apple-touch-icon.png">
<meta name="twitter:card" content="summary">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Plus+Jakarta+Sans:wght@400;500;600;700;800&display=swap" rel="stylesheet">
<script type="application/ld+json">{ld}</script>
<style>
  :root {{ --pink:#e9008a; --purple:#a83ba8; --blue:#24aae0;
    --grad-ink:linear-gradient(100deg,#d4007e 0%,#9b35a0 50%,#1580b5 100%);
    --bg:#fbf9fc; --surface:#ffffff; --text:#17131c; --muted:#5d5866; --line:#ebe6ef; --link:#c20073; --chip:#f6eef6; }}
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
  .brand img {{ width:32px; height:auto; }}
  .btn {{ display:inline-flex; align-items:center; justify-content:center; gap:8px; border-radius:999px; padding:11px 18px;
    font:inherit; font-weight:700; font-size:14px; text-decoration:none; white-space:nowrap; border:0; cursor:pointer; }}
  .btn-primary {{ background:var(--grad-ink); color:#fff; }}
  .btn-ghost {{ background:transparent; color:var(--text); box-shadow:inset 0 0 0 1.5px var(--line); }}
  .btn:focus-visible {{ outline:3px solid var(--link); outline-offset:2px; }}
  h1 {{ font-size:clamp(1.9rem,5vw,3rem); line-height:1.1; letter-spacing:-.02em; margin:40px 0 10px; }}
  .lede {{ color:var(--muted); max-width:62ch; margin:0 0 16px; }}
  .share {{ display:flex; flex-wrap:wrap; align-items:center; gap:10px; margin:0 0 24px; }}
  .share output {{ font-size:14px; color:var(--muted); }}
  h2 {{ font-size:1.3rem; margin:32px 0 12px; }}
  .grid {{ display:grid; grid-template-columns:repeat(auto-fill,minmax(240px,1fr)); gap:14px; }}
  .deal {{ background:var(--surface); border-radius:16px; padding:18px; box-shadow:0 0 0 1px var(--line); display:flex; flex-direction:column; gap:6px; }}
  .deal[hidden] {{ display:none; }}
  .deal-img {{ width:100%; height:auto; aspect-ratio:16/10; object-fit:contain; border-radius:12px; background:var(--chip); }}
  .tag {{ align-self:flex-start; font-size:12px; font-weight:600; color:var(--muted); background:var(--chip); padding:3px 10px; border-radius:999px; }}
  .deal h3 {{ font-size:15px; line-height:1.4; margin:4px 0 0; flex:1; }}
  .price {{ margin:0; font-size:15px; color:var(--muted); }}
  .price b {{ font-size:22px; color:var(--text); letter-spacing:-.01em; }}
  .when, .disc {{ margin:0; font-size:12.5px; color:var(--muted); }}
  .deal .btn {{ margin-top:6px; }}
  .empty {{ background:var(--chip); border-radius:14px; padding:14px 16px; }}
  footer {{ margin-top:56px; padding:32px 0 48px; color:var(--muted); font-size:14px; border-top:1px solid var(--line); }}
  footer p {{ margin:0 0 8px; max-width:80ch; }}
</style>
</head>
<body>
<header>
  <div class="wrap bar">
    <a class="brand" href="/"><img src="/logo.png" alt="" width="32" height="26">Going Social Deals</a>
  </div>
</header>
<main class="wrap">
  <h1>Deals under ₹299</h1>
  <p class="lede">Small, useful finds with a price we checked ourselves in the last {FRESH_HOURS} hours. Each card shows the store and when the price was verified. Prices change, so the store page has the final word.</p>
  <div class="share">
    <button type="button" class="btn btn-ghost" id="share-btn">Share this list</button>
    <output id="share-msg" aria-live="polite"></output>
  </div>
  <div id="deals">{body}
  </div>
  <p class="empty" id="all-stale" hidden>These prices are more than {FRESH_HOURS} hours old, so we have hidden them. Fresh finds are posted on our <a href="https://t.me/goingsocial" target="_blank" rel="noopener">Telegram channel</a>.</p>
</main>
<footer>
  <div class="wrap">
    <p>Links on this page are affiliate links. We may earn a commission at no extra cost to you. As an Amazon Associate we earn from qualifying purchases. Prices and availability change often; always check the store page before buying.</p>
    <p>© 2026 Going Social · <a href="/">Home</a> · <a href="/picks.html">All picks</a> · <a href="/privacy.html">Privacy policy</a></p>
  </div>
</footer>
<script>
(function () {{
  var LIMIT = {FRESH_HOURS} * 3600 * 1000, now = Date.now(), left = 0;
  document.querySelectorAll('.deal[data-verified]').forEach(function (c) {{
    var t = Date.parse(c.getAttribute('data-verified'));
    if (!isFinite(t) || now - t > LIMIT) c.hidden = true; else left++;
  }});
  document.querySelectorAll('#deals section').forEach(function (s) {{
    if (!s.querySelector('.deal:not([hidden])')) s.hidden = true;
  }});
  if (!left) document.getElementById('all-stale').hidden = false;
  var btn = document.getElementById('share-btn'), msg = document.getElementById('share-msg');
  var url = location.origin + location.pathname + '?utm_source=share&utm_medium=under299';
  function tr(method) {{ if (window.gsTrack) window.gsTrack('under299_share', {{ method: method }}); }}
  btn.addEventListener('click', function () {{
    if (navigator.share) {{
      navigator.share({{ title: document.title, url: url }}).then(function () {{ tr('web-share'); }}, function () {{}});
      return;
    }}
    var done = function () {{ msg.textContent = 'Link copied'; tr('copy'); }};
    var fail = function () {{ msg.textContent = url; }};
    try {{
      if (navigator.clipboard && navigator.clipboard.writeText) navigator.clipboard.writeText(url).then(done, fail);
      else fail();
    }} catch (err) {{ fail(); }}
  }});
}})();
</script>
</body>
</html>
"""


def build(products, site, now=None):
    """Write/remove deals-site/under-299.html. Returns (count, indexable, rejected)."""
    now = (now or dt.datetime.now()).astimezone()
    ok, rejected = eligible(products, now)
    target = Path(site) / FILE
    if not ok:
        if target.exists():
            target.unlink()
        return 0, False, rejected
    indexable = len(ok) >= MIN_TO_INDEX
    target.write_text(render(ok, now, indexable), encoding="utf-8")
    return len(ok), indexable, rejected


def summary(rejected):
    out = {}
    for _, why in rejected:
        out[why] = out.get(why, 0) + 1
    return dict(sorted(out.items(), key=lambda kv: -kv[1]))
