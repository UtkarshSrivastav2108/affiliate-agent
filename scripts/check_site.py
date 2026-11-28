#!/usr/bin/env python3
"""Offline checks for deals-site/ (run after build_site.py, before deploying).

Fails (exit 1) if any page:
  - links to an internal page/file that doesn't exist
  - has an amazon.in link without our tag, or a store link not marked rel="sponsored"
  - lacks the affiliate disclosure (pages that contain affiliate links)
  - displays a rupee price next to a product card (prices are PA-API only)
Also checks sitemap.xml entries exist and every page has <title> and meta description.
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
DISCLOSURE = "As an Amazon Associate we earn from qualifying purchases"
errors, warnings = [], []


def resolve(page, href):
    path = urlparse(href).path
    target = (SITE / path.lstrip("/")) if path.startswith("/") else (page.parent / path)
    if path.endswith("/") or path == "":
        target = target / "index.html"
    if target.exists():
        return True
    return target.with_suffix(".html").exists()  # Netlify pretty URLs


pages = sorted(SITE.rglob("*.html"))
for page in pages:
    rel = page.relative_to(SITE)
    if page.name.startswith("google") and page.stat().st_size < 200:
        continue  # Search Console verification file
    text = page.read_text(encoding="utf-8")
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
    if has_affiliate and DISCLOSURE not in text:
        errors.append(f"{rel}: affiliate links but no Amazon Associate disclosure")
    for m in re.finditer(r'<article class="(?:card|pick)".*?</article>', text, re.S):
        if re.search(r"₹\s?\d", m.group(0)):
            errors.append(f"{rel}: price shown in a product card")

sitemap = (SITE / "sitemap.xml").read_text()
for loc in re.findall(r"<loc>([^<]+)</loc>", sitemap):
    path = urlparse(loc).path
    target = SITE / (path.lstrip("/") or "index.html")
    if not target.exists():
        errors.append(f"sitemap: {loc} has no file")

print(f"checked {len(pages)} html pages")
for w in warnings:
    print("WARN ", w)
for e in errors:
    print("ERROR", e)
print("OK" if not errors else f"{len(errors)} error(s)")
sys.exit(1 if errors else 0)
