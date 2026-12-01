#!/usr/bin/env python3
"""Data-driven SEO overrides applied by build_site.py after every page is generated (idempotent).

data/seo/overrides.json (written by scripts/seo_agent.py, editable by hand):
  {"pages": {"guides/x.html": {"title": "...", "description": "...", "set_at": "...", "reason": "..."}},
   "img_alt": {"<src substring>": "alt text"}}

Per page: <title>, meta description, og:title/og:description and twitter:title/twitter:description are set to the
override (added when missing). img_alt only fills <img> tags that have NO alt attribute (never replaces an existing
alt). Running it twice changes nothing the second time.
"""
import html
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OVERRIDES = ROOT / "data" / "seo" / "overrides.json"


def load(path=None):
    p = Path(path or OVERRIDES)
    try:
        d = json.loads(p.read_text()) if p.exists() else {}
    except (ValueError, OSError):
        d = {}
    d.setdefault("pages", {})
    d.setdefault("img_alt", {})
    return d


def _set_meta(text, attr, key, value):
    """Set <meta {attr}="{key}" content="..."> (insert before </head> if missing)."""
    v = html.escape(value, quote=True)
    pat = re.compile(r'<meta\s+[^>]*' + attr + r'=["\']' + re.escape(key) + r'["\'][^>]*>', re.I)
    tag = f'<meta {attr}="{key}" content="{v}">'
    if pat.search(text):
        return pat.sub(lambda m: tag, text, count=1)
    return text.replace("</head>", tag + "\n</head>", 1) if "</head>" in text else text


def apply_page(text, ov):
    if ov.get("title"):
        t = html.escape(ov["title"], quote=False)
        if re.search(r"<title>.*?</title>", text, re.S | re.I):
            text = re.sub(r"<title>.*?</title>", lambda m: f"<title>{t}</title>", text, count=1, flags=re.S | re.I)
        elif "</head>" in text:
            text = text.replace("</head>", f"<title>{t}</title>\n</head>", 1)
        text = _set_meta(text, "property", "og:title", ov["title"])
        text = _set_meta(text, "name", "twitter:title", ov["title"])
    if ov.get("description"):
        text = _set_meta(text, "name", "description", ov["description"])
        text = _set_meta(text, "property", "og:description", ov["description"])
        text = _set_meta(text, "name", "twitter:description", ov["description"])
    return text


def apply_img_alt(text, img_alt):
    if not img_alt:
        return text

    def fix(m):
        tag = m.group(0)
        if re.search(r"\salt\s*=", tag):
            return tag
        src = (re.search(r'src="([^"]*)"', tag) or [None, ""])[1]
        for needle, alt in img_alt.items():
            if needle and needle in src:
                return tag[:-1].rstrip("/").rstrip() + f' alt="{html.escape(alt, quote=True)}">'
        return tag
    return re.sub(r"<img\b[^>]*>", fix, text)


def apply(site, path=None):
    """Apply overrides to the built site. Returns {page: [fields changed]} for pages whose HTML changed."""
    site = Path(site)
    d = load(path)
    changed = {}
    targets = set(d["pages"]) | ({f.relative_to(site).as_posix() for f in site.rglob("*.html")} if d["img_alt"] else set())
    for rel in sorted(targets):
        f = site / rel
        if not f.is_file():
            continue
        old = f.read_text(encoding="utf-8")
        if re.match(r"\s*<!doctype html>\s*<html[^>]*⚡", old[:400], re.I):
            continue   # AMP Web Stories (scripts/web_stories.py) keep their own valid markup and titles
        new = apply_img_alt(apply_page(old, d["pages"].get(rel, {})), d["img_alt"])
        if new != old:
            f.write_text(new, encoding="utf-8")
            changed[rel] = [k for k in ("title", "description") if d["pages"].get(rel, {}).get(k)] or ["img_alt"]
    return changed


if __name__ == "__main__":
    import sys
    print(json.dumps(apply(sys.argv[1] if len(sys.argv) > 1 else ROOT / "deals-site"), indent=1))
