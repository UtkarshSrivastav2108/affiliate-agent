#!/usr/bin/env python3
"""Offline checks for deals-site/ (run after build_site.py, before deploying).

Fails (exit 1) if any page:
  - links to an internal page/file that doesn't exist
  - has an amazon.in link without our tag, or a store link not marked rel="sponsored"
  - lacks the affiliate disclosure (pages that contain affiliate links)
  - displays a rupee price next to a product card (prices are PA-API only)
  - shows a price in an under-299 "deal" card without an authorized source (Amazon: PA-API only), or the
    under-299 page is indexable / in the sitemap with fewer than 3 products
  - puts the sticky Telegram CTA on an excluded page (privacy.html), or lists a card offer on the
    calculator that is unverified, expired or has no official source
  - lacks the shared layout (header with search + theme button, footer with disclosure) or a canonical URL
  - has invalid JSON-LD, or JSON-LD with offers/price/availability/rating/review data (we have none verified)
  - shares its <title> or meta description with another indexable page
  - shows a star rating or review count (Amazon ratings may only come from Amazon's API)
  - has a form posting to a placeholder/unconfigured URL, or loads the push SDK before the visitor asks
Also checks sitemap.xml entries exist (and exclude noindex pages such as search, saved and product pages),
search-index.json lists only products shown on the site with public fields, and every page has <title> and
meta description.
Usage: python3 scripts/check_site.py
"""
import re
import sys
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent.parent
SITE = ROOT / "deals-site"
def _env(k):
    p = ROOT / ".env"
    if p.exists():
        for line in p.read_text().splitlines():
            if line.startswith(k + "="):
                return line.split("=", 1)[1].strip()
    import os
    return os.environ.get(k, "")


TAGS = {t for t in (_env("AMAZON_TRACKING_ID") or "formlessrealm-21", _env("AMAZON_TAG_WEB")) if t}
try:  # our own tracking IDs (not secret), so the check works without .env (tests, fresh clones, cloud copies)
    import json as _json
    TAGS |= {v for k, v in _json.loads((Path(__file__).resolve().parent.parent / "data" / "tracking-ids.json").read_text()).items()
             if not k.startswith("_") and isinstance(v, str) and v}
except (OSError, ValueError):
    pass
sys.path.insert(0, str(ROOT / "scripts"))
import analytics_tags  # noqa: E402
import seo_rules  # noqa: E402
G_CFG = analytics_tags.config(_env)
DISCLOSURE = "As an Amazon Associate we earn from qualifying purchases"
PRICE_SOURCES = {"pa-api", "network-feed", "earnkaro"}
CTA_EXCLUDE = {"privacy.html", "ig.html"}
errors, warnings = [], []
FORBIDDEN_LD = {"offers", "price", "priceCurrency", "lowPrice", "highPrice", "availability", "aggregateRating",
                "review", "reviewRating", "ratingValue", "reviewCount"}
TITLES, DESCS, NOINDEX = {}, {}, set()


def _walk_keys(o):
    if isinstance(o, dict):
        for k, v in o.items():
            yield k
            yield from _walk_keys(v)
    elif isinstance(o, list):
        for v in o:
            yield from _walk_keys(v)


_REDIRECT_SOURCES = None


def redirect_sources():
    """Paths with a rule in deals-site/_redirects (e.g. /go/<coupon-id> affiliate redirects)."""
    global _REDIRECT_SOURCES
    if _REDIRECT_SOURCES is None:
        f = SITE / "_redirects"
        lines = f.read_text().splitlines() if f.exists() else []
        _REDIRECT_SOURCES = {l.split()[0] for l in lines if l.strip() and not l.startswith("#")}
    return _REDIRECT_SOURCES


def store_link_issues(rel, text):
    """Every store link must open one product: Amazon = https://www.amazon.in/dp/<ASIN> with exactly one tag; all store
    links rel="sponsored nofollow"; a button never says Amazon when it opens Wishlink."""
    import html as _html
    from urllib.parse import parse_qsl
    out = []
    for m in re.finditer(r'<a\b([^>]*)>(.*?)</a>', re.sub(r"<!--.*?-->", "", text, flags=re.S), re.S):
        h = re.search(r'\bhref="([^"]*)"', m.group(1))
        url = _html.unescape(h.group(1)) if h else ""
        u = urlparse(url)
        host = u.netloc.lower()
        amazon = re.fullmatch(r"(www\.)?amazon\.in|amzn\.(to|in)|a\.co", host)
        if not amazon and not re.search(r"(^|\.)(wishlink\.com|flipkart\.com|meesho\.com|ekaro\.in|fktr\.in|myntr\.it|linkredirect\.in|linksredirect\.com)$", host):
            continue
        rel_attr = (re.search(r'\brel="([^"]*)"', m.group(1)) or ["", ""])[1].split()
        if not {"sponsored", "nofollow"} <= set(rel_attr):
            out.append(f"{rel}: store link without rel=sponsored nofollow: {url}")
        if amazon:
            if host != "www.amazon.in" or not re.fullmatch(r"/dp/[A-Z0-9]{10}/?", u.path):
                out.append(f"{rel}: Amazon link is not a product link (/dp/<ASIN>): {url}")
            if len([1 for k, _ in parse_qsl(u.query, keep_blank_values=True) if k == "tag"]) != 1:
                out.append(f"{rel}: Amazon link needs exactly one tag: {url}")
        elif "Amazon पर देखें" in m.group(2):
            out.append(f"{rel}: button says Amazon but opens {host}: {url}")
    return out


def resolve(page, href):
    path = urlparse(href).path
    if path.startswith("/go/"):
        return path in redirect_sources()
    target = (SITE / path.lstrip("/")) if path.startswith("/") else (page.parent / path)
    if path.endswith("/") or path == "":
        target = target / "index.html"
    if target.exists():
        return True
    return target.with_suffix(".html").exists()  # Netlify pretty URLs


pages = sorted(p for p in SITE.rglob("*.html") if not p.relative_to(SITE).as_posix().startswith("zz-"))  # zz-*: private owner pages
HTML_FILES = frozenset(p.relative_to(SITE).as_posix() for p in pages)
CANONICAL = {}  # page path -> its canonical URL (sitemap consistency below)
for page in pages:
    rel = page.relative_to(SITE)
    if page.name.startswith("google") and page.stat().st_size < 200:
        continue  # Search Console verification file
    text = page.read_text(encoding="utf-8")
    if "/pins/" not in str(rel) and not str(rel).startswith("assets/"):
        _e, _w = seo_rules.page_issues(rel.as_posix(), text, HTML_FILES)  # canonical / links / titles / headings / images
        errors += _e
        warnings += _w
        _c = re.search(r'<link rel="canonical" href="([^"]+)"', text)
        if _c:
            CANONICAL[rel.as_posix()] = _c.group(1)
    if "<title>" not in text:
        errors.append(f"{rel}: missing <title>")
    if 'name="description"' not in text:
        warnings.append(f"{rel}: missing meta description")
    hrefs = re.findall(r'href="([^"]+)"', text) + re.findall(r"href='([^']+)'", text)
    has_affiliate = False
    for h in hrefs:
        if h.startswith(("http://", "https://")):
            host = urlparse(h).netloc
            if "amazon." in host:
                has_affiliate = True
                if not any(f"tag={t}" in h for t in TAGS):
                    errors.append(f"{rel}: amazon link without our tag: {h}")
            if any(s in host for s in ("amazon.", "wishlink.com", "flipkart.", "meesho.", "ekaro.in", "fktr.in", "myntr.it", "linkredirect.in", "linksredirect.com")):
                has_affiliate = True
                tag_html = re.search(r'<a [^>]*href="' + re.escape(h) + r'"[^>]*>', text)
                if tag_html and "sponsored" not in tag_html.group(0):
                    errors.append(f"{rel}: store link missing rel=sponsored: {h}")
        elif h.startswith(("#", "mailto:", "tel:", "data:")):
            continue
        elif not resolve(page, h):
            errors.append(f"{rel}: broken internal link: {h}")
    errors += store_link_issues(rel, text)
    if has_affiliate and DISCLOSURE not in text:
        errors.append(f"{rel}: affiliate links but no Amazon Associate disclosure")
    for m in re.finditer(r'<article class="(?:card|pick|pcard)".*?</article>', text, re.S):
        a = m.group(0)
        if re.search(r"₹\s?\d", a):
            src = (re.search(r'data-price-source="([^"]*)"', a) or [None, ""])[1]
            if src not in PRICE_SOURCES | {"creators-api"} or ("amazon." in a and src not in ("pa-api", "creators-api")):
                errors.append(f"{rel}: price shown in a product card without an authorized source")
    # Every product card must show a valid image with a load-error fallback (scripts/product_images.py).
    if "amazon.in/dp/" in text or 'class="deal"' in text:
        for m in re.finditer(r'<article class="(?:card|pick|deal|pcard)"[^>]*>.*?</article>', text, re.S):
            a = m.group(0)
            if "amazon.in/dp/" not in a and 'class="deal"' not in a and "sponsored" not in a:
                continue  # not a product card (e.g. an info card)
            if re.search(r'<div class="media[^"]*\bnoimg\b[^"]*" data-note="[^"]+"', a):
                continue  # no photo: the compact "Photo on <store>" panel (HTML, no <img>, never a broken icon)
            img = re.search(r'<div class="media[^"]*"[^>]*><img ([^>]*)>', a)
            if not img:
                errors.append(f"{rel}: product card without an image or photo panel")
                continue
            if re.search(r'<div class="media[^"]*\brep\b', a) and '<span class="media__tag">Similar item</span>' not in a:
                errors.append(f"{rel}: similar-item photo without its 'Similar item' label")
            src = (re.search(r'src="([^"]+)"', img.group(1)) or [None, ""])[1]
            if src.startswith("/"):
                if not resolve(page, src):
                    errors.append(f"{rel}: product image missing: {src}")
            elif not src.startswith("https://"):
                errors.append(f"{rel}: invalid product image src: {src or 'empty'}")
            if "onerror=" not in img.group(1):
                errors.append(f"{rel}: product image without a load-error fallback")
    deals = re.findall(r'<article class="deal".*?</article>', text, re.S)
    for d in deals:
        src = (re.search(r'data-price-source="([^"]*)"', d) or [None, ""])[1]
        if src not in PRICE_SOURCES:
            errors.append(f"{rel}: deal card price without an authorized source ({src or 'none'})")
        elif "amazon." in d and src != "pa-api":
            errors.append(f"{rel}: Amazon price not from PA-API")
        if not re.search(r'data-verified="\d{4}-\d\d-\d\dT', d):
            errors.append(f"{rel}: deal card without a verification time")
    if str(rel) == "under-299.html":
        if len(deals) < 3 and 'name="robots" content="noindex' not in text:
            errors.append(f"{rel}: fewer than 3 products but indexable")
        if not deals:
            warnings.append(f"{rel}: page exists with no products")
    # Shared layout, canonical, social tags, structured data, no ratings. AMP Web Stories (scripts/web_stories.py) are
    # a fixed Google format with no custom scripts, header or footer, and they carry no store links.
    amp_story = bool(re.match(r"\s*<!doctype html>\s*<html[^>]*⚡", text[:400], re.I))
    if amp_story and has_affiliate:
        errors.append(f"{rel}: Web Story with store links (Google: not overly commercial; link the guide instead)")
    own_page = str(rel) == "ig.html"   # stand-alone Instagram page (scripts/ig_landing.py): no shop header, its own rules
    if own_page:
        if DISCLOSURE not in text or "#ad" not in text or "/affiliate-disclosure.html" not in text or "/privacy.html" not in text:
            errors.append(f"{rel}: missing the affiliate disclosure, #ad or the privacy link")
        if not ('name="robots" content="noindex' in text):
            errors.append(f"{rel}: must stay noindex")
        if set(re.findall(r"[?&]tag=([\w-]+)", text)) - {"goingsocialig-21"}:
            errors.append(f"{rel}: Amazon link without the Instagram tracking ID")
        if "₹" in text:
            errors.append(f"{rel}: price shown")
        for h in hrefs:   # every shop link opens one product, never a shop front (ours, Amazon's or Wishlink's)
            u = urlparse(h)
            if re.search(r"(^|\.)(amazon\.in|wishlink\.com|goingsocial-deals\.netlify\.app)$", u.netloc) and re.fullmatch(r"/?|/formless\.realm/?", u.path) or h == "/":
                errors.append(f"{rel}: link to a shop homepage: {h}")
        ids = re.findall(r'<li id="(p-[A-Z0-9]{10})">', text)
        if len(ids) != len(set(ids)):
            errors.append(f"{rel}: product anchor used twice")
        for a in re.findall(r'<a [^>]*href="https://www\.(?:amazon\.in|wishlink\.com)[^>]*>', text):
            if 'rel="sponsored nofollow noopener"' not in a:
                errors.append(f"{rel}: store link without rel=sponsored nofollow")
    if not amp_story and not own_page and ("<!-- GSHEADER:START -->" not in text or 'role="search"' not in text or "data-theme-toggle" not in text):
        errors.append(f"{rel}: missing shared header (search + theme toggle)")
    if not amp_story and not own_page and ("<!-- GSFOOTER:START -->" not in text or DISCLOSURE not in text):
        errors.append(f"{rel}: missing shared footer with the affiliate disclosure")
    if not amp_story and not own_page and ("/assets/site.css" not in text or "/assets/site.js" not in text):
        errors.append(f"{rel}: missing design-system assets")
    if 'rel="canonical"' not in text:
        errors.append(f"{rel}: missing canonical URL")
    if 'property="og:title"' not in text or 'name="twitter:card"' not in text:
        warnings.append(f"{rel}: missing Open Graph / Twitter tags")
    import json as _json
    for blob in re.findall(r'<script type="application/ld\+json">(.*?)</script>', text, re.S):
        try:
            data = _json.loads(blob)
        except ValueError as ex:
            errors.append(f"{rel}: invalid JSON-LD ({ex})")
            continue
        bad = {k for k in _walk_keys(data)} & FORBIDDEN_LD
        if bad:
            errors.append(f"{rel}: JSON-LD contains unverified commerce data: {', '.join(sorted(bad))}")
    visible = re.sub(r"<script.*?</script>|<style.*?</style>", "", text, flags=re.S)
    if re.search(r"\b[1-5](\.\d)?\s?(★|out of 5|stars? rating)|\b\d[\d,]*\s+(ratings|reviews)\b", visible):
        errors.append(f"{rel}: star rating or review count shown")
    # Newsletter/push only when configured: no placeholder/unconfigured form targets, no push SDK on page load.
    for act in re.findall(r'<form[^>]*\saction="([^"]*)"', text):
        if re.search(r"BREVO_FORM_ACTION_URL|NEWSLETTER_FORM_URL|LIST_ID_|example\.", act) or not act.startswith(("https://", "/")):
            errors.append(f"{rel}: form posts to an unconfigured URL: {act or '(empty)'}")
    if "LIST_ID_" in text:
        errors.append(f"{rel}: newsletter list placeholder left in the page")
    if "cdn.onesignal.com" in text:
        errors.append(f"{rel}: push SDK loaded on page load (it may only load after the visitor clicks)")
    if "/assets/push.js" in text and not (SITE / "assets" / "push.js").exists():
        errors.append(f"{rel}: references /assets/push.js but push is not configured")
    noindex = 'name="robots" content="noindex' in text
    t = re.search(r"<title>(.*?)</title>", text, re.S)
    dsc = re.search(r'<meta name="description" content="([^"]*)"', text)
    if not noindex and t:
        TITLES.setdefault(t.group(1).strip(), []).append(str(rel))
        if len(t.group(1)) > 80:
            warnings.append(f"{rel}: title longer than 80 characters")
    if not noindex and dsc:
        DESCS.setdefault(dsc.group(1).strip(), []).append(str(rel))
        if not 50 <= len(dsc.group(1)) <= 170:
            warnings.append(f"{rel}: meta description is {len(dsc.group(1))} characters (aim for 50-170)")
    if noindex:
        NOINDEX.add(str(rel))
    # Social previews / Google Discover: raster og:image (no SVG, no tiny icon), large-preview robots on indexable pages.
    og = re.search(r'<meta property="og:image" content="([^"]*)"', text)
    if og and og.group(1).split("?")[0].endswith(".svg"):
        errors.append(f"{rel}: og:image is an SVG (link previews and Discover need PNG/JPG)")
    elif og and re.search(r"/(apple-touch-icon|icon)\.png", og.group(1)) and str(rel) != "privacy.html":
        warnings.append(f"{rel}: og:image is a small icon (use the 1200x630 card)")
    if og and og.group(1).startswith("https://goingsocial-deals.netlify.app/assets/og/"):
        if not (SITE / urlparse(og.group(1)).path.lstrip("/")).exists():
            errors.append(f"{rel}: og:image file missing: {og.group(1)}")
    if not noindex and "max-image-preview:large" not in text:
        errors.append(f"{rel}: indexable page without max-image-preview:large")
    if str(rel) in CTA_EXCLUDE and "/cta.js" in text:
        errors.append(f"{rel}: Telegram CTA on an excluded page")
    # Google tags (scripts/analytics_tags.py): none without an id; with an id, consent default before any Google tag,
    # and no Google script loaded directly by the page (consent.js loads it after Accept).
    if not G_CFG and ("googletagmanager.com" in text or "GTAG:START" in text):
        errors.append(f"{rel}: Google tag present but GA4_MEASUREMENT_ID/GTM_CONTAINER_ID are not set")
    if G_CFG and not str(rel).startswith("google") and not amp_story:
        head = text.split("</head>", 1)[0]
        cd = head.find("gtag('consent','default'")
        if "GTAG:START" not in head or cd < 0:
            errors.append(f"{rel}: Google tags configured but consent default missing in <head>")
        elif re.search(r'<script[^>]+src="https://www\.googletagmanager\.com/', head):
            errors.append(f"{rel}: Google script loaded before consent (must load from /consent.js after Accept)")
        if re.search(r"(email|phone|mobile|query_text|search_term)\s*[:=]", head, re.I):
            errors.append(f"{rel}: possible PII in analytics config")
    if str(rel) == "bank-offer-calculator.html":
        import datetime as _dt, json as _json
        m = re.search(r'<script type="application/json" id="bank-offers-data">(.*?)</script>', text, re.S)
        for o in (_json.loads(m.group(1)) if m else []):
            to = (o.get("validity") or {}).get("to") or ""
            if not str(o.get("source_url", "")).startswith("https://") or not o.get("last_verified"):
                errors.append(f"{rel}: card offer {o.get('offer_id')} has no official source/verification")
            if not to or to < _dt.date.today().isoformat():
                errors.append(f"{rel}: card offer {o.get('offer_id')} expired or undated")

for t, where in TITLES.items():
    if len(where) > 1:
        errors.append(f"duplicate <title> on {', '.join(where)}")
for t, where in DESCS.items():
    if len(where) > 1:
        errors.append(f"duplicate meta description on {', '.join(where)}")

idx_file = SITE / "search-index.json"
if idx_file.exists():
    import json as _json
    try:
        idx = _json.loads(idx_file.read_text())
        keys = [i["key"] for i in idx["items"]]
        shown = set(re.findall(r'<article class="pcard" id="([^"]+)"', (SITE / "picks.html").read_text(encoding="utf-8")))
        if set(keys) != shown:
            errors.append(f"search-index.json: {len(set(keys) ^ shown)} product(s) differ from the products shown on picks.html")
        for i in idx["items"]:
            leak = [k for k in i if k.startswith("_") or k in ("stars", "reviews", "rating")]
            if leak:
                errors.append(f"search-index.json: internal fields for {i['key']}: {leak}")
            if i.get("price") is not None and i.get("price_source") not in PRICE_SOURCES | {"creators-api"}:
                errors.append(f"search-index.json: unverified price for {i['key']}")
            if not (SITE / i["url"].lstrip("/")).exists() or not (SITE / i["img"].lstrip("/")).exists():
                errors.append(f"search-index.json: page or image missing for {i['key']}")
            if "amazon.in/dp/" in i["buy"] and not any(f"tag={t}" in i["buy"] for t in TAGS):
                errors.append(f"search-index.json: store link without our tag for {i['key']}")
    except (ValueError, KeyError) as ex:
        errors.append(f"search-index.json invalid: {ex}")
else:
    errors.append("search-index.json missing")

push = SITE / "assets" / "push.js"
if push.exists():
    pj = push.read_text()
    if '"ONESIGNAL_APP_ID"' in pj or "setTimeout(show" not in pj or not (SITE / "OneSignalSDKWorker.js").exists():
        errors.append("assets/push.js: not configured, missing worker, or prompts without the engagement delay")

sitemap = (SITE / "sitemap.xml").read_text()
try:  # coupon pages: no expired coupons in active lists, sitemap iff indexable, unique titles, no orphans
    import coupons_lib as _cl
    _live = {c["id"] for c in _cl.live_coupons(_cl.load())}
    _sm = {urlparse(loc).path.lstrip("/") for loc in re.findall(r"<loc>([^<]+)</loc>", sitemap)}
    _e, _w = seo_rules.coupon_page_issues(SITE, _sm, _live)
    errors += _e
    warnings += _w
except ImportError:
    pass
errors += seo_rules.sitemap_issues(re.findall(r"<loc>([^<]+)</loc>", sitemap),
                                   lambda path: CANONICAL.get(path.lstrip("/") or "index.html"))
for loc in re.findall(r"<loc>([^<]+)</loc>", sitemap):
    path = urlparse(loc).path
    if path.endswith("under-299.html") and (SITE / "under-299.html").exists() and \
            'content="noindex' in (SITE / "under-299.html").read_text(encoding="utf-8"):
        errors.append("sitemap: under-299.html is noindex but listed")
    target = SITE / (path.lstrip("/") or "index.html")
    if not target.exists():
        errors.append(f"sitemap: {loc} has no file")
    elif target.relative_to(SITE).as_posix() in NOINDEX:
        errors.append(f"sitemap: {loc} is noindex but listed")

feed = SITE / "feed.xml"
if feed.exists():
    import xml.dom.minidom
    try:
        doc = xml.dom.minidom.parse(str(feed))
        guids, n = set(), 0
        for item in doc.getElementsByTagName("item"):
            n += 1
            link = item.getElementsByTagName("link")[0].firstChild.data
            guid = item.getElementsByTagName("guid")[0].firstChild.data
            enc = item.getElementsByTagName("enclosure")[0].getAttribute("url")
            u = urlparse(link)
            if u.netloc != "goingsocial-deals.netlify.app":
                errors.append(f"feed: item link not on the claimed domain: {link}")
            page = SITE / u.path.lstrip("/")
            if not page.exists() or (u.fragment and f'id="{u.fragment}"' not in page.read_text(encoding="utf-8")):
                errors.append(f"feed: link target missing: {link}")
            img = SITE / urlparse(enc).path.lstrip("/")
            if urlparse(enc).netloc != "goingsocial-deals.netlify.app" or not img.exists():
                errors.append(f"feed: image missing or off-domain: {enc}")
            if guid in guids:
                errors.append(f"feed: duplicate item {guid}")
            guids.add(guid)
        print(f"feed.xml: valid XML, {n} items")
    except Exception as ex:
        errors.append(f"feed.xml invalid: {ex}")

# IndexNow key file must be served from the site root (scripts/indexnow.py), and must match data/indexnow/.
for key in sorted((SITE.parent / "data" / "indexnow").glob("*.txt")):
    served = SITE / key.name
    if not served.exists():
        errors.append(f"indexnow: key file {key.name} missing from deals-site (Bing IndexNow needs it at the site root)")
    elif served.read_text().strip() != key.read_text().strip():
        errors.append(f"indexnow: deals-site/{key.name} does not match data/indexnow/{key.name}")
# Homepage hero: every image referenced in the banner manifest must exist (ingest_banners.py output).
_bm = SITE / "assets" / "banners.json"
if _bm.exists():
    import json as _json2
    for _k, _v in _json2.loads(_bm.read_text()).items():
        for _ent in (_v if _k == "seasonal" else [_v]):
            if isinstance(_ent, dict) and _ent.get("base"):
                for _w in _ent["widths"]:
                    for _x in ("webp", "jpg"):
                        if not (SITE / f"{_ent['base'].lstrip('/')}-{_w}.{_x}").exists():
                            warnings.append(f"banners: {_k} file missing ({_w}.{_x}); that banner is skipped")

print(f"checked {len(pages)} html pages")
for w in warnings:
    print("WARN ", w)
for e in errors:
    print("ERROR", e)
print("OK" if not errors else f"{len(errors)} error(s)")
sys.exit(1 if errors else 0)
