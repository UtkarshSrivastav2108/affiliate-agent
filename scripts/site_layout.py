#!/usr/bin/env python3
"""Shared page layout for deals-site: <head> assets, header (search, nav, saved, theme toggle), mobile menu,
footer, breadcrumbs and JSON-LD. Used by build_site.py for generated pages and injected (between markers,
idempotently) into hand-written pages (guides, calculator, privacy, under-299), so every page shares one
design system: deals-site/assets/site.css + site.js.
"""
import hashlib
import html
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SITE = ROOT / "deals-site"
SITE_URL = "https://goingsocial-deals.netlify.app"
TELEGRAM = "https://t.me/goingsocial"
WISHLINK = "https://wishlink.com/formless.realm"   # owner's Wishlink shop (Amazon links carry the Associates tag)
BRAND_PROFILES = ROOT / "data" / "brand-profiles.json"  # owner-confirmed brand profile URLs for Organization.sameAs


def same_as(path=None):
    """Organization sameAs: Telegram plus every owner-confirmed brand profile URL in data/brand-profiles.json
    ({"youtube": "https://www.youtube.com/@...", ...}; empty values are ignored). Never other brands' accounts."""
    out = [TELEGRAM]
    try:
        prof = json.loads(Path(path or BRAND_PROFILES).read_text())
    except (OSError, ValueError):
        prof = {}
    for k, v in prof.items():
        if not k.startswith("_") and isinstance(v, str) and v.startswith("https://") and v not in out:
            out.append(v)
    return out
SOCIAL_ICONS = {  # simple inline marks (decorative; the link has an aria-label)
    "telegram": '<path d="M21.9 4.3 18.7 19.4c-.2 1-.9 1.3-1.7.8l-4.8-3.5-2.3 2.2c-.3.3-.5.5-1 .5l.3-4.9 8.9-8c.4-.3-.1-.5-.6-.2L6.5 13.2l-4.7-1.5c-1-.3-1-1 .2-1.5L20.5 3c.9-.3 1.6.2 1.4 1.3Z"/>',
    "instagram": '<rect x="3" y="3" width="18" height="18" rx="5" fill="none" stroke="currentColor" stroke-width="2"/><circle cx="12" cy="12" r="4" fill="none" stroke="currentColor" stroke-width="2"/><circle cx="17.5" cy="6.5" r="1.3"/>',
    "facebook": '<path d="M13.5 21v-7.5h2.6l.4-3h-3V8.6c0-.9.3-1.5 1.5-1.5h1.6V4.4c-.3 0-1.2-.1-2.3-.1-2.3 0-3.8 1.4-3.8 3.9v2.3H7.9v3h2.6V21h3Z"/>',
    "youtube": '<path d="M21.6 7.2c-.2-.9-.9-1.6-1.8-1.8C18.2 5 12 5 12 5s-6.2 0-7.8.4c-.9.2-1.6.9-1.8 1.8C2 8.8 2 12 2 12s0 3.2.4 4.8c.2.9.9 1.6 1.8 1.8C5.8 19 12 19 12 19s6.2 0 7.8-.4c.9-.2 1.6-.9 1.8-1.8.4-1.6.4-4.8.4-4.8s0-3.2-.4-4.8ZM10 15V9l5.2 3L10 15Z"/>',
    "pinterest": '<path d="M12 2a10 10 0 0 0-3.6 19.3c-.1-.8-.2-2 0-2.9l1.3-5.4s-.3-.7-.3-1.6c0-1.5.9-2.7 2-2.7.9 0 1.4.7 1.4 1.5 0 .9-.6 2.3-.9 3.6-.3 1.1.5 2 1.6 2 1.9 0 3.4-2 3.4-5 0-2.6-1.9-4.4-4.5-4.4-3.1 0-4.9 2.3-4.9 4.7 0 .9.4 1.9.8 2.5.1.1.1.2.1.3l-.3 1.2c0 .2-.2.2-.4.1-1.4-.6-2.2-2.7-2.2-4.3 0-3.5 2.5-6.7 7.3-6.7 3.8 0 6.8 2.7 6.8 6.4 0 3.8-2.4 6.9-5.8 6.9-1.1 0-2.2-.6-2.6-1.3l-.7 2.7c-.3 1-1 2.2-1.4 3A10 10 0 1 0 12 2Z"/>',
}
SOCIAL_LABELS = {"telegram": "Telegram", "instagram": "Instagram", "facebook": "Facebook", "youtube": "YouTube", "pinterest": "Pinterest"}


def social_links(path=None):
    """Footer icons: Telegram + brand profiles + footer_extra (e.g. the owner's Instagram), https URLs only."""
    try:
        prof = json.loads(Path(path or BRAND_PROFILES).read_text())
    except (OSError, ValueError):
        prof = {}
    links = [("telegram", TELEGRAM)]
    extra = prof.get("footer_extra") if isinstance(prof.get("footer_extra"), dict) else {}
    for k in ("instagram", "facebook", "youtube", "pinterest"):
        v = prof.get(k) or extra.get(k)
        if isinstance(v, str) and v.startswith("https://"):
            links.append((k, v))
    return links


def social_html(path=None):
    items = "".join(f'<li><a href="{e(u)}" target="_blank" rel="noopener me" aria-label="{e(SOCIAL_LABELS[k])}" title="{e(SOCIAL_LABELS[k])}">'
                    f'<svg viewBox="0 0 24 24" width="20" height="20" fill="currentColor" aria-hidden="true">{SOCIAL_ICONS[k]}</svg></a></li>'
                    for k, u in social_links(path))
    return f'<ul class="gs-social" aria-label="Follow Going Social Deals">{items}</ul>'


NAME = "Going Social Deals"
DISCLOSURE = ("Links to stores are affiliate links. "
              "As an Amazon Associate we earn from qualifying purchases. We are not the seller; prices and "
              "availability are set by the store and change often.")
# Google Fonts with display=optional: no late font swap, so text never reflows after first paint (fixed the desktop
# homepage CLS 0.14 -> 0). Measured 29 Nov 2026 (docs/seo/openseo-audit-2026-11-29.md): same LCP as display=swap;
# self-hosting with preloads measured ~0.9 s worse mobile LCP in the local lab, so it was not adopted.
FONTS = ("https://fonts.googleapis.com/css2?family=Fraunces:ital,opsz,wght@0,9..144,600;1,9..144,600"
         "&family=Plus+Jakarta+Sans:wght@400;500;600;700;800&display=optional")
THEME_JS = ("(function(){try{var t=localStorage.getItem('gs-theme');if(t==='light'||t==='dark')"
            "document.documentElement.setAttribute('data-theme',t)}catch(e){}})();")
e = html.escape
# Newsletter / push (docs/growth): set by build_site.configure_growth(); empty = feature not configured -> not rendered.
GROWTH = {"newsletter": "", "push": False}
# Offer stripe at the very top of every page; set by build_site.configure_offers(). [] = not rendered.
OFFERS = []


def offer_bar():
    """Thin stripe of live offers, one at a time (server-rendered: no layout shift; site.js rotates gently every 6 s,
    pauses on hover/focus, never with reduced motion). Only real, active items: running campaign pages, today's
    trending list, and prices ONLY when Amazon's API verified them (with the time)."""
    if not OFFERS:
        return ""
    links = "".join(f'<a class="gs-offer{" is-on" if i == 0 else ""}" href="{e(o["href"])}" data-gs-offer="{i}"'
                    f'{"" if i == 0 else " hidden"}><b>{e(o["tag"])}</b> {e(o["text"])}</a>'
                    for i, o in enumerate(OFFERS))
    return f'<div class="gs-offerbar" role="region" aria-label="Latest offers">{links}</div>'
# 1200x630 social card (scripts/banners.ensure_og); build_site sets it. Fallback: the small app icon.
DEFAULT_OG = f"{SITE_URL}/apple-touch-icon.png"
SMALL_OG = (f"{SITE_URL}/apple-touch-icon.png", f"{SITE_URL}/icon.png")
DISCOVER_ROBOTS = "max-image-preview:large"  # Google Discover: allow large image previews on indexable pages

I = {  # inline icons (decorative; labels live on the buttons)
    "search": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/></svg>',
    "x": '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18"/></svg>',
    "heart": '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 20.5s-7.5-4.6-9.3-9.2C1.4 8 3.4 4.5 7 4.5c2 0 3.5 1.1 5 3 1.5-1.9 3-3 5-3 3.6 0 5.6 3.5 4.3 6.8-1.8 4.6-9.3 9.2-9.3 9.2z" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round"/></svg>',
    "moon": '<svg class="i-moon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M20 14.5A8 8 0 0 1 9.5 4a8 8 0 1 0 10.5 10.5z"/></svg>',
    "sun": '<svg class="i-sun" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" aria-hidden="true"><circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/></svg>',
    "menu": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><path d="M4 7h16M4 12h16M4 17h16"/></svg>',
    "chev": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m6 9 6 6 6-6"/></svg>',
    "tg": '<svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M21.9 4.3 18.7 19.4c-.2 1-.9 1.3-1.7.8l-4.8-3.5-2.3 2.2c-.3.3-.5.5-1 .5l.3-4.9 8.9-8c.4-.3-.1-.5-.6-.2L6.5 13.2 1.8 11.7c-1-.3-1-1 .2-1.5L20.6 3c.9-.3 1.6.2 1.3 1.3Z"/></svg>',
    "arrow": '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M5 12h14M13 6l6 6-6 6"/></svg>',
    "check": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m5 12 4.5 4.5L19 7"/></svg>',
    "share": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 3v12M7 8l5-5 5 5M5 13v6a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2v-6"/></svg>',
    "filter": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><path d="M4 6h16M7 12h10M10 18h4"/></svg>',
    "empty": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" aria-hidden="true"><circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5M8.5 11h5"/></svg>',
}


def asset_version(site=SITE):
    h = hashlib.md5()
    for f in ("assets/site.css", "assets/site.js"):
        p = Path(site) / f
        h.update(p.read_bytes() if p.exists() else b"")
    return h.hexdigest()[:10]


# Ownership-verification meta tags from partner networks (public tokens, not secrets).
VERIFY_META = {"mitgo-verification": "d8d8356b-9550-49f9-aff5-df2c993d8aa2"}  # Admitad ad-space verification


FONT_PRELOAD = ("plus-jakarta-sans-normal-latin-", "fraunces-normal-latin-")  # body text + headings, above the fold


def font_head(site=SITE):
    d = site / "assets" / "fonts"
    try:
        css = (d / "fonts.css").read_text(encoding="utf-8").strip()
    except OSError:  # fonts not self-hosted: fall back to Google Fonts (blocking, as before)
        return ('<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>\n'
                f'<link rel="stylesheet" href="{FONTS}">\n')
    pre = "".join(f'<link rel="preload" href="/assets/fonts/{f.name}" as="font" type="font/woff2" crossorigin>\n'
                  for p in FONT_PRELOAD for f in sorted(d.glob(p + "*.woff2"))[:1] if "-ext-" not in f.name)
    return pre + f"<style>{css}</style>\n"


def head_assets(site=SITE):
    v = asset_version(site)
    return ("<!-- GSHEAD:START -->\n"
            + "".join(f'<meta name="{e(k)}" content="{e(val)}">\n' for k, val in VERIFY_META.items())
            + f'<script>{THEME_JS}</script>\n'
            # Self-hosted fonts (OFL, deals-site/assets/fonts/): no render-blocking request to fonts.googleapis.com
            # (Lighthouse 30 Nov: ~0.8 s blocked). font-display:optional keeps CLS at 0 (async Google CSS gave 0.15 on 29 Nov).
            + font_head(site)
            +
            f'<link rel="stylesheet" href="/assets/site.css?v={v}">\n'
            f'<script defer src="/assets/site.js?v={v}"></script>\n'
            + (f'<script defer src="/assets/push.js?v={v}"></script>\n' if GROWTH.get("push") else "")
            + "<!-- GSHEAD:END -->")


def search_form(variant="header", placeholder="Search products, brands, categories", prefill=True, label="Search the catalogue"):
    cls = {"header": "gs-search", "hero": "gs-search gs-search--hero", "listing": "gs-search"}[variant]
    go = '<button class="gs-search__go" type="submit">Search</button>' if variant != "listing" else ""
    return (f'<form class="{cls}" role="search" action="/search.html" method="get" data-suggest="{variant}"'
            f'{" data-prefill" if prefill else ""} autocomplete="off">'
            f'<label class="vh" for="gs-q-{variant}">{e(label)}</label>'
            f'<div class="gs-search__field">{I["search"]}'
            f'<input class="gs-search__input" id="gs-q-{variant}" type="search" name="q" placeholder="{e(placeholder)}" '
            f'enterkeyhint="search" spellcheck="false"{" data-q" if variant == "listing" else ""}>'
            f'<button class="gs-search__clear" type="button" aria-label="Clear search" hidden>{I["x"]}</button>{go}</div>'
            f'<div class="gs-suggest" hidden></div></form>')


def header(nav, active=""):
    """nav = {"cats": [(label, href, count)], "collections": [(label, href)]}"""
    cur = lambda key: ' aria-current="page"' if key == active else ""
    cats = "".join(f'<a href="{e(h)}"{cur(h)}>{e(l)} <span aria-hidden="true">{n}</span></a>' for l, h, n in nav["cats"])
    drawer_cats = cats
    colls = "".join(f'<a href="{e(h)}"{cur(h)}>{e(l)}</a>' for l, h in nav.get("collections", []))
    return f"""<!-- GSHEADER:START -->
<a class="skip" href="#main">Skip to content</a>
{offer_bar()}
<header class="gs-header">
  <div class="gs-container gs-header__row">
    <a class="gs-brand" href="/" aria-label="{NAME} home"><img src="/logo-68.png" alt="" width="34" height="27"><span>{NAME}</span></a>
    <div class="gs-header__search">{search_form("header")}</div>
    <nav class="gs-nav" aria-label="Main">
      <div class="gs-dd"><button class="gs-nav__link{' is-active' if active.startswith('cat:') or active in [h for _, h, _ in nav['cats']] else ''}" type="button" data-dd-btn aria-expanded="false" aria-controls="gs-dd-shop">Shop {I["chev"]}</button>
        <div class="gs-dd__menu" id="gs-dd-shop" hidden><a href="/picks.html"{cur("/picks.html")}>All picks <span aria-hidden="true">{nav["total"]}</span></a>{cats}</div></div>
      <a class="gs-nav__link" href="/trending.html"{cur("/trending.html")}>Trending</a>
      <a class="gs-nav__link" href="/guides.html"{cur("/guides.html")}>Guides</a>
    </nav>
    <div class="gs-actions">
      <button class="gs-icon-btn gs-only-mobile" type="button" data-search-toggle aria-expanded="false" aria-label="Search">{I["search"]}</button>
      <a class="gs-icon-btn" href="/saved.html" aria-label="Saved products"{cur("/saved.html")}>{I["heart"]}<span class="gs-badge-count" data-saved-count hidden></span></a>
      <button class="gs-icon-btn gs-theme" type="button" data-theme-toggle aria-pressed="false" aria-label="Switch to dark mode">{I["moon"]}{I["sun"]}</button>
      <a class="gs-btn gs-btn--dark gs-btn--sm gs-tg-btn" href="{TELEGRAM}" target="_blank" rel="noopener">{I["tg"]}Join Telegram</a>
      <button class="gs-icon-btn gs-only-mobile" type="button" data-menu-open aria-expanded="false" aria-controls="gs-menu" aria-label="Open menu">{I["menu"]}</button>
    </div>
  </div>
</header>
<div class="gs-drawer" id="gs-menu" hidden aria-label="Menu">
  <div class="gs-drawer__head"><a class="gs-brand" href="/"><img src="/logo-68.png" alt="" width="30" height="24"><span>{NAME}</span></a>
    <button class="gs-icon-btn" type="button" data-menu-close aria-label="Close menu">{I["x"]}</button></div>
  <div class="gs-drawer__body">
    <p class="gs-drawer__label">Shop</p><a href="/picks.html"{cur("/picks.html")}>All picks <span aria-hidden="true">{nav["total"]}</span></a>{drawer_cats}
    <p class="gs-drawer__label">Discover</p><a href="/trending.html"{cur("/trending.html")}>Trending today</a>{colls}<a href="/saved.html"{cur("/saved.html")}>Saved products</a>
    <p class="gs-drawer__label">Help</p><a href="/guides.html"{cur("/guides.html")}>Guides &amp; tools</a><a href="/about.html"{cur("/about.html")}>About &amp; how we pick</a>
    <p style="margin-top:20px"><a class="gs-btn gs-btn--primary gs-btn--block" href="{TELEGRAM}" target="_blank" rel="noopener" style="justify-content:center">{I["tg"]}Join Telegram</a></p>
  </div>
</div>
<!-- GSHEADER:END -->"""


def hindi_guides_row():
    """Footer row linking the Hindi guides that exist (internal links from every page help them get crawled)."""
    try:
        import guide_data
    except ImportError:
        return ""
    links = [(g["slug"], g["crumb"]) for g in guide_data.GUIDES
             if g.get("lang") == "hi" and (SITE / "guides" / f"{g['slug']}.html").exists()]
    if not links:
        return ""
    items = " · ".join(f'<a href="/guides/{e(s)}.html">{e(c)}</a>' for s, c in links)
    hub = ' · <a href="/hindi-guides.html"><strong>सब हिंदी गाइड →</strong></a>' if (SITE / "hindi-guides.html").exists() else ""
    cats = [("shiv-ji-ki-painting-aur-murti.html", "शिव जी की पेंटिंग और मूर्ति"), ("car-dashboard-murti.html", "कार डैशबोर्ड मूर्ति"),
            ("ghar-sajane-ka-saman.html", "घर सजाने का सामान")]
    shop = " · ".join(f'<a href="/{f}">{e(n)}</a>' for f, n in cats if (SITE / f).exists())
    if shop:
        hub += f'<br><strong>हिंदी में खरीदें:</strong> {shop}'
    return f'<p class="gs-footer__hi" lang="hi"><strong>हिंदी गाइड:</strong> {items}{hub}</p>'


def footer(nav):
    cats = "".join(f'<li><a href="{e(h)}">{e(l)}</a></li>' for l, h, _ in nav["cats"])
    return f"""<!-- GSFOOTER:START -->
<footer class="gs-footer">
  <div class="gs-container">{GROWTH.get("newsletter", "")}
    <div class="gs-footer__grid">
      <div class="gs-footer__about">
        <a class="gs-brand" href="/"><img src="/logo-68.png" alt="" width="30" height="24" loading="lazy"><span>{NAME}</span></a>
        <p style="margin-top:12px">Hand-checked product picks from Indian stores. We list live, well-rated products and send you to the store for today’s price.</p>
        <p><a href="{TELEGRAM}" target="_blank" rel="noopener">Telegram: @goingsocial</a></p>
        <p><a href="{WISHLINK}" target="_blank" rel="sponsored nofollow noopener">Formless Realm शॉप (Wishlink)</a></p>
        {social_html()}
      </div>
      <div><h2>Shop</h2><ul><li><a href="/picks.html">All picks</a></li>{cats}</ul></div>
      <div><h2>Discover</h2><ul><li><a href="/trending.html">Trending today</a></li><li><a href="/saved.html">Saved products</a></li>
        <li><a href="/guides.html">Guides &amp; tools</a></li><li><a href="/bank-offer-calculator.html">Bank offer calculator</a></li><li><a href="/fake-discount-guide.html">Spot fake discounts</a></li><li><a href="/all-pages.html">All pages</a></li>
        <li><a href="https://goingsocial.netlify.app/apps/">Our Android apps</a></li></ul></div>
      <div><h2>Company</h2><ul><li><a href="/about.html">About &amp; how we pick</a></li><li><a href="/how-we-write-guides.html">How we write guides</a></li><li><a href="/affiliate-disclosure.html">Affiliate disclosure</a></li>
        <li><a href="/privacy.html">Privacy policy</a></li><li><a href="/terms.html">Terms of use</a></li><li><a href="/about.html#contact">Contact</a></li></ul></div>
    </div>
    {hindi_guides_row()}
    <div class="gs-footer__legal">
      <p>{e(DISCLOSURE)}</p>
      <p>© 2026 <a href="https://goingsocial.netlify.app/">Going Social</a>, website design and ads, Delhi NCR · <button class="gs-footer__theme" type="button" data-theme-reset>Use device theme</button></p>
    </div>
  </div>
</footer>
<!-- GSFOOTER:END -->"""


def crumbs(items):
    """items: [(name, path or None)] -> visible breadcrumb nav."""
    lis = "".join(f'<li><a href="{e(p)}">{e(n)}</a></li>' if p else f'<li aria-current="page">{e(n)}</li>' for n, p in items)
    return f'<nav class="gs-crumbs" aria-label="Breadcrumb"><ol>{lis}</ol></nav>'


def crumbs_ld(items, last_path):
    els = []
    for i, (n, p) in enumerate(items, 1):
        url = SITE_URL + (p if p else last_path)
        els.append({"@type": "ListItem", "position": i, "name": n, "item": url})
    return {"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": els}


def ld(obj):
    return f'<script type="application/ld+json">{json.dumps(obj, ensure_ascii=False)}</script>'


def page(*, title, desc, path, body, nav, active="", robots=None, og_image=None, og_type="website",
         lds=(), body_attrs="", head_more="", site=SITE, lang="en-IN"):
    canonical = SITE_URL + path
    img = og_image if og_image and not og_image.endswith(".svg") else DEFAULT_OG  # crawlers can't use SVG previews
    if not robots:
        robots = DISCOVER_ROBOTS
    elif "noindex" not in robots and DISCOVER_ROBOTS not in robots:
        robots = f"{robots}, {DISCOVER_ROBOTS}"
    rob = f'\n<meta name="robots" content="{robots}">'
    return f"""<!doctype html>
<html lang="{lang}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{e(title)}</title>
<meta name="description" content="{e(desc)}">{rob}
<link rel="canonical" href="{canonical}">
<meta name="theme-color" content="#f7f6f3" media="(prefers-color-scheme: light)">
<meta name="theme-color" content="#0f0e12" media="(prefers-color-scheme: dark)">
<link rel="icon" href="/favicon.ico?v=2" sizes="any">
<link rel="icon" type="image/png" sizes="32x32" href="/favicon-32.png?v=2">
<link rel="icon" type="image/png" sizes="192x192" href="/icon.png?v=2">
<link rel="apple-touch-icon" href="/apple-touch-icon.png?v=2">
<meta property="og:site_name" content="{NAME}">
<meta property="og:type" content="{og_type}">
<meta property="og:title" content="{e(title)}">
<meta property="og:description" content="{e(desc)}">
<meta property="og:url" content="{canonical}">
<meta property="og:image" content="{e(img)}">
<meta name="twitter:card" content="summary_large_image">
<meta name="twitter:title" content="{e(title)}">
<meta name="twitter:description" content="{e(desc)}">
<meta name="twitter:image" content="{e(img)}">{head_more}
{"".join(chr(10) + ld(o) for o in lds)}
{head_assets(site)}
</head>
<body class="gs"{body_attrs}>
{header(nav, active)}
<main class="gs-main" id="main" tabindex="-1">
{body}
</main>
{footer(nav)}
</body>
</html>
"""


def social_meta_backfill(t, rel):
    """Hand-written pages: add canonical, Open Graph and Twitter tags when missing (values from <title>/description)."""
    url = SITE_URL + "/" + ("" if rel == "index.html" else rel)
    title = re.search(r"<title>(.*?)</title>", t, re.S)
    desc = re.search(r'<meta name="description" content="([^"]*)"', t)
    title = html.unescape(title.group(1).strip()) if title else NAME
    desc = html.unescape(desc.group(1)) if desc else ""
    add = []
    if 'rel="canonical"' not in t:
        add.append(f'<link rel="canonical" href="{url}">')
    if 'property="og:title"' not in t:
        add += [f'<meta property="og:site_name" content="{NAME}">', '<meta property="og:type" content="website">',
                f'<meta property="og:title" content="{e(title)}">', f'<meta property="og:description" content="{e(desc)}">',
                f'<meta property="og:url" content="{url}">']
    if 'property="og:image"' not in t:
        add.append(f'<meta property="og:image" content="{DEFAULT_OG}">')
    else:  # upgrade a small icon preview to the 1200x630 card
        t = re.sub(r'(<meta property="og:image" content=")([^"]*)(")',
                   lambda m: m.group(1) + (DEFAULT_OG if m.group(2).split("?")[0] in SMALL_OG or "/assets/og/og-default-" in m.group(2)
                                           else m.group(2)) + m.group(3), t)
    if 'name="twitter:card"' not in t:
        add += ['<meta name="twitter:card" content="summary_large_image">', f'<meta name="twitter:title" content="{e(title)}">',
                f'<meta name="twitter:description" content="{e(desc)}">']
    else:
        t = t.replace('<meta name="twitter:card" content="summary">', '<meta name="twitter:card" content="summary_large_image">')
    og = re.search(r'<meta property="og:image" content="([^"]*)"', t)
    img = og.group(1) if og else DEFAULT_OG
    if 'name="twitter:image"' not in t:
        add.append(f'<meta name="twitter:image" content="{e(img)}">')
    else:
        t = re.sub(r'(<meta name="twitter:image" content=")([^"]*)(")',
                   lambda m: m.group(1) + (DEFAULT_OG if m.group(2).split("?")[0] in SMALL_OG or "/assets/og/og-default-" in m.group(2)
                                           else m.group(2)) + m.group(3), t)
    rob = re.search(r'<meta name="robots" content="([^"]*)"', t)
    if not rob:
        add.append(f'<meta name="robots" content="{DISCOVER_ROBOTS}">')
    elif "noindex" not in rob.group(1) and DISCOVER_ROBOTS not in rob.group(1):
        t = t.replace(rob.group(0), f'<meta name="robots" content="{rob.group(1)}, {DISCOVER_ROBOTS}"', 1)
    if add:
        t = t.replace("<!-- GSHEAD:START -->", "\n".join(add) + "\n<!-- GSHEAD:START -->", 1)
    return t


def _active_for(rel):
    if rel.startswith("guides/") or rel in ("bank-offer-calculator.html", "fake-discount-guide.html"):
        return "/guides.html"
    return "/" + rel


def inject_layout(site, nav):
    """Refresh/insert the shared head assets, header and footer on every page (idempotent). Hand-written
    pages keep their own content and styles; their old <header>/<footer> are replaced by the shared ones."""
    done = []
    for f in sorted(Path(site).rglob("*.html")):
        rel = f.relative_to(site).as_posix()
        if f.name.startswith("google") or rel.startswith("zz-") or rel == "ig.html":
            continue  # ig.html is stand-alone (scripts/ig_landing.py)
        t = f.read_text(encoding="utf-8")
        if "</head>" not in t or "<body" not in t or re.match(r"\s*<!doctype html>\s*<html[^>]*⚡", t[:400], re.I):
            continue  # AMP Web Stories (scripts/web_stories.py) keep their own valid-AMP markup
        # hand-written pages carried their own render-blocking Google Fonts link (a 2nd copy, display=swap): drop
        # every font stylesheet link; the shared GSHEAD block below re-adds the single non-blocking one.
        t = re.sub(r'[ \t]*<link[^>]+fonts\.googleapis\.com/css2[^>]*>\n?', "", t)
        t = re.sub(r"<!-- GSHEAD:START -->.*?<!-- GSHEAD:END -->", lambda m: head_assets(site), t, flags=re.S) \
            if "<!-- GSHEAD:START -->" in t else t.replace("</head>", head_assets(site) + "\n</head>", 1)
        hdr = header(nav, _active_for(rel))
        if "<!-- GSHEADER:START -->" in t:
            t = re.sub(r"<!-- GSHEADER:START -->.*?<!-- GSHEADER:END -->", lambda m: hdr, t, flags=re.S)
        elif re.search(r"<header[\s>].*?</header>", t, re.S):
            t = re.sub(r"<header[\s>].*?</header>", lambda m: hdr, t, count=1, flags=re.S)
        else:
            t = re.sub(r"(<body[^>]*>)", lambda m: m.group(1) + "\n" + hdr, t, count=1)
        ftr = footer(nav)
        if "<!-- GSFOOTER:START -->" in t:
            t = re.sub(r"<!-- GSFOOTER:START -->.*?<!-- GSFOOTER:END -->", lambda m: ftr, t, flags=re.S)
        else:
            ms = list(re.finditer(r"<footer[\s>].*?</footer>", t, re.S))
            t = (t[:ms[-1].start()] + ftr + t[ms[-1].end():]) if ms else t.replace("</body>", ftr + "\n</body>", 1)
        t = social_meta_backfill(t, rel)
        if 'id="main"' not in t:
            t = re.sub(r"<main(?![^>]*\bid=)([^>]*)>", r'<main id="main" tabindex="-1"\1>', t, count=1)
        f.write_text(t, encoding="utf-8")
        done.append(rel)
    return done
