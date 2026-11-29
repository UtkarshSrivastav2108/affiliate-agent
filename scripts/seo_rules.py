"""Pure SEO consistency rules for built pages (used by scripts/check_site.py; tested in tests/test_seo_rules.py).

Canonical URL format of this site (decided 29 Nov 2026, OpenSEO audit): every page's canonical is its file path
with the .html suffix (/about.html, /guides/x.html), the homepage is "/", and product pages are lowercase
(/p/b0xxxxxxxx.html) because Netlify 301-redirects any path containing capital letters to a lowercase pretty URL.
Netlify also serves the extensionless variant (/about) with a 200; those pages carry the .html canonical, so
internal links, the sitemap and canonical tags must all use the .html form.

errors   = break canonical/sitemap/link consistency (block the deploy gate)
warnings = quality limits (title <= 60, description <= 160, heading order, image dimensions); never block
"""
import re
from pathlib import Path
from urllib.parse import urlparse

SITE_HOST = "goingsocial-deals.netlify.app"
TITLE_MAX = 60
DESC_MAX = 160


def canonical_path(rel):
    """Expected canonical path for a page file relative to deals-site/ (POSIX string)."""
    rel = rel.replace("\\", "/")
    if rel == "index.html":
        return "/"
    if rel.endswith("/index.html"):
        return "/" + rel[: -len("index.html")]
    return "/" + rel


def heading_skips(text):
    """Heading levels that jump more than one level down (h1 -> h3), and a first heading that is not h1."""
    body = text.split("<body", 1)[-1]
    levels = [int(x) for x in re.findall(r"<h([1-6])[\s>]", body)]
    out = [f"h{a}->h{b}" for a, b in zip(levels, levels[1:]) if b > a + 1]
    if levels and levels[0] != 1:
        out.insert(0, f"first heading is h{levels[0]}")
    return sorted(set(out), key=out.index)


def page_issues(rel, text, html_files=frozenset()):
    """(errors, warnings) for one built page. `html_files` = set of every page path relative to deals-site."""
    errors, warnings = [], []
    noindex = bool(re.search(r'<meta name="robots" content="[^"]*noindex', text))
    can = re.search(r'<link rel="canonical" href="([^"]+)"', text)
    if can:
        u = urlparse(can.group(1))
        want = canonical_path(rel)
        if u.netloc != SITE_HOST or u.path != want:
            errors.append(f"{rel}: canonical {can.group(1)} should be https://{SITE_HOST}{want}")
        if re.search(r"[A-Z]", u.path):
            errors.append(f"{rel}: canonical has capital letters (Netlify 301s them): {u.path}")
    og = re.search(r'<meta property="og:url" content="([^"]+)"', text)
    if can and og and og.group(1) != can.group(1):
        errors.append(f"{rel}: og:url {og.group(1)} differs from canonical {can.group(1)}")
    for href in set(re.findall(r'href="(/[^"#?]*)', text)):
        if re.match(r"^/p/[^/]*[A-Z]", href):
            errors.append(f"{rel}: product link with capital letters (redirects on Netlify): {href}")
        elif href != "/" and not href.endswith((".html", "/")) and "." not in href.rsplit("/", 1)[-1] \
                and (href.lstrip("/") + ".html") in html_files:
            warnings.append(f"{rel}: internal link {href} is not the canonical form {href}.html")
    t = re.search(r"<title>(.*?)</title>", text, re.S)
    d = re.search(r'<meta name="description" content="([^"]*)"', text)
    import html as _h
    if t and not noindex and len(_h.unescape(t.group(1).strip())) > TITLE_MAX:
        warnings.append(f"{rel}: title is {len(_h.unescape(t.group(1).strip()))} characters (aim for <= {TITLE_MAX})")
    if d and not noindex and len(_h.unescape(d.group(1))) > DESC_MAX:
        warnings.append(f"{rel}: meta description is {len(_h.unescape(d.group(1)))} characters (aim for <= {DESC_MAX})")
    skips = heading_skips(text)
    if skips:
        warnings.append(f"{rel}: heading order skips ({', '.join(skips)})")
    unsized = [i for i in re.findall(r"<img\b[^>]*>", text) if not (re.search(r"\swidth=", i) and re.search(r"\sheight=", i))]
    if unsized:
        warnings.append(f"{rel}: {len(unsized)} <img> without width/height (layout shift)")
    return errors, warnings


def sitemap_issues(locs, canonical_of):
    """Errors for sitemap <loc>s whose URL is not exactly the page's canonical. canonical_of(path) -> canonical URL
    of the page file the loc points to, or None when the file has no canonical."""
    out = []
    for loc in locs:
        can = canonical_of(urlparse(loc).path)
        if can and can != loc:
            out.append(f"sitemap: {loc} is not the page's canonical ({can})")
        if re.search(r"[A-Z]", urlparse(loc).path):
            out.append(f"sitemap: {loc} has capital letters")
    return out


def coupon_page_issues(site, sitemap_paths, live_ids):
    """Coupon pages (coupons.html, coupons/*.html). Returns (errors, warnings).
    errors: an expired/non-live coupon listed as active; indexable page missing from the sitemap; noindex page in it.
    warnings: duplicate titles/descriptions between coupon pages; missing canonical; orphan page (not linked from the
    hub or a category page)."""
    import re as _re
    site = Path(site)
    pages = ([site / "coupons.html"] if (site / "coupons.html").exists() else []) + sorted((site / "coupons").glob("*.html"))
    errs, warns, titles, descs, texts = [], [], {}, {}, {}
    for f in pages:
        rel = f.relative_to(site).as_posix()
        t = f.read_text(encoding="utf-8")
        texts[rel] = t
        for cid in _re.findall(r'data-cpn="([^"]+)"', t):
            if cid not in live_ids:
                errs.append(f"{rel}: lists coupon {cid}, which is not live (expired/paused/unpublished)")
        noindex = bool(_re.search(r'<meta name="robots" content="[^"]*noindex', t))
        if not noindex and rel not in sitemap_paths:
            errs.append(f"{rel}: indexable coupon page missing from sitemap.xml")
        if noindex and rel in sitemap_paths:
            errs.append(f"{rel}: noindex coupon page listed in sitemap.xml")
        if 'rel="canonical"' not in t:
            warns.append(f"{rel}: coupon page without a canonical URL")
        m = _re.search(r"<title>([^<]+)</title>", t)
        d = _re.search(r'<meta name="description" content="([^"]+)"', t)
        if m:
            titles.setdefault(m.group(1), []).append(rel)
        if d:
            descs.setdefault(d.group(1), []).append(rel)
    for label, groups in (("title", titles), ("description", descs)):
        for val, rels in groups.items():
            if len(rels) > 1:
                warns.append(f"duplicate coupon page {label} on {', '.join(rels)}")
    hubs = "".join(v for k, v in texts.items() if k == "coupons.html" or k.startswith("coupons/"))
    for rel in texts:
        if rel.startswith("coupons/") and f'href="/{rel}"' not in hubs.replace(texts[rel], ""):
            warns.append(f"{rel}: orphan coupon page (not linked from the coupons hub or another coupon page)")
    return errs, warns
