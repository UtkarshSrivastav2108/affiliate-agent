#!/usr/bin/env python3
"""Google Web Stories (AMP) made from our buying guides: deals-site/stories/<slug>.html.

Why: Google shows Web Stories in Search everywhere and in Discover, "most likely" in the United States, India and
Brazil (developers.google.com/search/docs/appearance/enable-web-stories). Discover is where Indian phones get
their feed, so every guide that has a licensed photo also becomes a tap-through story.

Rules followed (Google's Web Stories content policy, read 1 Dec 2026):
- Not "overly commercial": a story is the guide's own intro, tips and FAQ. It has NO store or affiliate links, no
  products and no prices; the last page links to the full guide on our site.
- Live HTML text only (nothing burned into images), at most STORY_TEXT_MAX characters per page.
- Licensed photos only (scripts/guide_photos.py: CC0, public domain or CC BY, Claude-checked to show the topic).
  Never stretched: a photo is drawn at most MAX_UPSCALE times its size; credits are on the last page.
- Valid AMP, self-canonical, in the sitemap, linked from its guide page (build_site.catalog_guide).
"""
import hashlib
import html
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import site_layout as L  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
DIR = "stories"
W, H, TOP, POSTER_H = 720, 1280, 820, 960   # page background 9:16; photo area on top; poster = top 3:4 crop
MAX_UPSCALE = 1.25
STORY_TEXT_MAX = 170                       # Google: stories may be ineligible when most pages have >180 characters
PAGE_MAX = 180
LAYOUT_V = "1"                             # bump to redraw every background
LOGO = "/icon.png"                          # 192x192, square (Google: at least 96x96, 1:1)
T = {
    "hi": {"kicker": "गाइड", "faq": "सवाल", "tip": "टिप", "more": "पूरी गाइड पढ़ें", "end": "पूरी गाइड, सवाल-जवाब और हमारी सूची हमारी वेबसाइट पर।",
           "photos": "फ़ोटो", "link": "वेब स्टोरी में देखें", "story": "वेब स्टोरी",
           "desc": "वेब स्टोरी: {title}। {n} पेज में आसान टिप्स और आम सवालों के जवाब, फ़ोटो के साथ।"},
    "en": {"kicker": "Guide", "faq": "Question", "tip": "Tip", "more": "Read the full guide", "end": "The full guide, every question and our shortlist are on our site.",
           "photos": "Photos", "link": "See it as a Web Story", "story": "Web Story",
           "desc": "Web Story: {title}. Quick tips and answers to common questions in {n} swipes, with photos."},
}
BOILERPLATE = ("<style amp-boilerplate>body{-webkit-animation:-amp-start 8s steps(1,end) 0s 1 normal both;-moz-animation:-amp-start 8s steps(1,end) 0s 1 normal both;"
               "-ms-animation:-amp-start 8s steps(1,end) 0s 1 normal both;animation:-amp-start 8s steps(1,end) 0s 1 normal both}"
               "@-webkit-keyframes -amp-start{from{visibility:hidden}to{visibility:visible}}@-moz-keyframes -amp-start{from{visibility:hidden}to{visibility:visible}}"
               "@-ms-keyframes -amp-start{from{visibility:hidden}to{visibility:visible}}@-o-keyframes -amp-start{from{visibility:hidden}to{visibility:visible}}"
               "@keyframes -amp-start{from{visibility:hidden}to{visibility:visible}}</style><noscript><style amp-boilerplate>body{-webkit-animation:none;"
               "-moz-animation:none;-ms-animation:none;animation:none}</style></noscript>")
CSS = """amp-story{font-family:system-ui,-apple-system,"Noto Sans Devanagari","Noto Sans",Roboto,sans-serif;color:#fff}
.txt{align-content:end;padding:0 26px 46px}
.txt.end{padding-bottom:118px}
.k{display:inline-block;justify-self:start;width:max-content;max-width:100%;margin:0 0 12px;padding:5px 14px;border-radius:999px;background:rgba(255,255,255,.16);font-size:14px;font-weight:600;letter-spacing:.02em}
h1{margin:0;font-size:31px;line-height:1.28;font-weight:800}
.q{margin:0 0 10px;font-size:23px;line-height:1.35;font-weight:700}
.a{margin:0;font-size:19px;line-height:1.5}
.b{margin:0;font-size:21px;line-height:1.5}
.c{margin:14px 0 0;font-size:11px;line-height:1.4;opacity:.8}
.c a{color:#fff}"""


def is_amp(text):
    return bool(re.match(r"\s*<!doctype html>\s*<html[^>]*(⚡|\bamp\b)", text[:400], re.I))


def short(text, n=STORY_TEXT_MAX):
    """Whole sentences up to n characters; a single long sentence is cut at a word with an ellipsis."""
    text = re.sub(r"\s+", " ", (text or "")).strip()
    if len(text) <= n:
        return text
    out = ""
    for s in re.findall(r"[^।.!?]+[।.!?]+(?:\s|$)|[^।.!?]+$", text):
        if len(out) + len(s) > n:
            break
        out += s
    out = out.strip()
    if out:
        return out
    cut = text[: n - 1].rsplit(" ", 1)[0].rstrip(",;:–-")
    return cut + "…"


def pages_for(g):
    """[(kind, a, b)] text of each page: cover, intro, up to 2 tips, up to 2 FAQs, end. Pure function."""
    t = T[g.get("lang", "en")]
    pages = [("cover", t["kicker"], g.get("title") or g["h1"]), ("text", "", short(g.get("intro", "")))]
    for lead, body in (g.get("choose") or [])[:2]:
        pages.append(("tip", t["tip"], short(f"{lead} {body}")))
    for q, a in (g.get("faq") or [])[:2]:
        q = short(q, 90)
        pages.append(("faq", q, short(a, max(80, PAGE_MAX - len(q)))))   # question + answer within Google's 180
    pages.append(("end", t["more"], t["end"]))
    return [p for p in pages if p[2]]


def _compose(photo, out, poster_out):
    """Text-free 720x1280 background (photo on top, plum panel below) and its 3:4 poster crop."""
    from PIL import Image, ImageDraw, ImageOps
    img = Image.new("RGB", (W, H), (40, 8, 46))
    d = ImageDraw.Draw(img)
    for y in range(H):
        t = max(0.0, (y - TOP) / (H - TOP))
        d.line([(0, y), (W, y)], fill=(int(46 + 90 * t), int(8 + 4 * t), int(60 - 20 * t)))
    ph = Image.open(photo).convert("RGB")
    w, h = ph.size
    if max(W / w, TOP / h) <= MAX_UPSCALE:               # big enough to fill the photo area without blur
        ph = ImageOps.fit(ph, (W, TOP), Image.LANCZOS, centering=(0.5, 0.45))
        img.paste(ph, (0, 0))
        fade = Image.new("L", (1, 160))
        for i in range(160):
            fade.putpixel((0, i), int(255 * i / 159))
        panel = Image.new("RGB", (W, 160), (46, 8, 60))
        img.paste(panel, (0, TOP - 160), fade.resize((W, 160)))
    else:                                                   # small/landscape photo: shown whole, never stretched
        s = min(W / w, TOP / h, MAX_UPSCALE)
        ph = ph.resize((max(1, int(w * s)), max(1, int(h * s))), Image.LANCZOS)
        img.paste(ph, ((W - ph.width) // 2, max(40, (TOP - ph.height) // 2)))
    out.parent.mkdir(parents=True, exist_ok=True)
    img.save(out, "JPEG", quality=80, optimize=True, progressive=True)
    if poster_out:
        img.crop((0, 0, W, POSTER_H)).save(poster_out, "JPEG", quality=80, optimize=True, progressive=True)


def _credit_html(p):
    lic = p["license"].upper()
    name = "CC0" if lic == "CC0" else "Public Domain" if lic == "PDM" else f"CC BY {p.get('license_version') or ''}".strip()
    by = f" — {html.escape(p['creator'])}" if p.get("creator") else ""
    title = html.escape((p.get("title") or "photo")[:60])
    lic_html = f'<a href="{html.escape(p["license_url"])}">{name}</a>' if p.get("license_url") else name
    src = f'<a href="{html.escape(p["landing"])}">{title}</a>' if p.get("landing") else title
    return f"{src}{by}, {lic_html}"


def photos_for(slug, gp=None):
    """Up to 3 checked licensed photos of a guide (its pin targets slug, slug--v2, slug--v3), without repeats."""
    import guide_photos
    gp = gp or guide_photos
    d = gp.load()
    out, seen = [], set()
    for key in (slug, f"{slug}--v2", f"{slug}--v3"):
        p = gp.photo(key, d)
        if p and p["id"] not in seen:
            seen.add(p["id"])
            out.append(p)
    return out


def path_for(slug):
    return f"/{DIR}/{slug}.html"


def write(g, site=None, gp=None):
    """Write the story for one guide. Returns its path, or None (no licensed photo / text-only topic)."""
    site = Path(site or ROOT / "deals-site")
    slug, lang = g["slug"], g.get("lang", "en")
    target = site / DIR / f"{slug}.html"
    photos = photos_for(slug, gp)
    if not photos:
        if target.exists():
            target.unlink()
        return None
    imgs = []
    for i, p in enumerate(photos):   # only the first photo needs the 3:4 poster (cover + search preview)
        h = hashlib.sha1(f"{p['id']}|{LAYOUT_V}".encode()).hexdigest()[:10]
        bg = site / DIR / "img" / f"{slug}-{h}.jpg"
        poster = site / DIR / "img" / f"{slug}-{h}-poster.jpg" if i == 0 else None
        if not bg.exists() or (poster and not poster.exists()):
            _compose(ROOT / p["file"], bg, poster)
        imgs.append((f"/{DIR}/img/{bg.name}", f"/{DIR}/img/{poster.name}" if poster else "", p))
    t, e, base = T[lang], html.escape, L.SITE_URL
    canonical = base + path_for(slug)
    alt = e(photos[0].get("subject") or g["h1"])
    out = []
    pages = pages_for(g)
    for i, (kind, a, b) in enumerate(pages):
        bg, _, p = imgs[i % len(imgs)]
        if kind == "cover":
            body = f'<p class="k">{e(a)} · {e(L.NAME)}</p><h1>{e(b)}</h1>'
        elif kind == "faq":
            body = f'<p class="k">{e(t["faq"])}</p><p class="q">{e(a)}</p><p class="a">{e(b)}</p>'
        elif kind == "tip":
            body = f'<p class="k">{e(a)}</p><p class="b">{e(b)}</p>'
        elif kind == "end":
            credits = "<br>".join(_credit_html(x) for _, _, x in imgs)
            body = f'<p class="q">{e(a)}</p><p class="a">{e(b)}</p><p class="c">{e(t["photos"])}: {credits}</p>'
        else:
            body = f'<p class="b">{e(b)}</p>'
        outlink = (f'<amp-story-page-outlink layout="nodisplay"><a href="/guides/{e(slug)}.html">{e(t["more"])}</a></amp-story-page-outlink>'
                   if kind == "end" else "")
        out.append(f'<amp-story-page id="p{i + 1}"><amp-story-grid-layer template="fill"><amp-img src="{bg}" width="{W}" height="{H}" '
                   f'layout="responsive" alt="{alt}"></amp-img></amp-story-grid-layer>'
                   f'<amp-story-grid-layer template="vertical" class="txt{" end" if kind == "end" else ""}">{body}</amp-story-grid-layer>'
                   f'{outlink}</amp-story-page>')
    title = g.get("title") or g["h1"]
    desc = t["desc"].format(title=title, n=len(pages))   # differs from the guide's own description (no duplicates)
    ld = {"@context": "https://schema.org", "@type": "Article", "headline": title[:110], "description": g.get("desc", ""),
          "inLanguage": "hi-IN" if lang == "hi" else "en-IN", "mainEntityOfPage": canonical, "datePublished": g.get("published"),
          "image": [base + imgs[0][1]], "author": {"@type": "Organization", "name": L.NAME, "url": base + "/"},
          "publisher": {"@type": "Organization", "name": L.NAME, "logo": {"@type": "ImageObject", "url": base + LOGO}}}
    doc = f"""<!doctype html>
<html ⚡ lang="{'hi' if lang == 'hi' else 'en'}">
<head>
<meta charset="utf-8">
<title>{e(title)} ({e(t["story"])}) | {e(L.NAME)}</title>
<link rel="canonical" href="{canonical}">
<meta name="viewport" content="width=device-width">
<meta name="robots" content="index, follow, max-image-preview:large">
<meta name="description" content="{e(desc)}">
<meta property="og:type" content="article">
<meta property="og:url" content="{canonical}">
<meta property="og:title" content="{e(title)}">
<meta property="og:description" content="{e(desc)}">
<meta property="og:image" content="{base + imgs[0][1]}">
<meta name="twitter:card" content="summary_large_image">
<script async src="https://cdn.ampproject.org/v0.js"></script>
<script async custom-element="amp-story" src="https://cdn.ampproject.org/v0/amp-story-1.0.js"></script>
{BOILERPLATE}
<style amp-custom>{CSS}</style>
<script type="application/ld+json">{json.dumps(ld, ensure_ascii=False)}</script>
</head>
<body>
<amp-story standalone title="{e(title)}" publisher="{e(L.NAME)}" publisher-logo-src="{base + LOGO}" poster-portrait-src="{base + imgs[0][1]}">
{chr(10).join(out)}
</amp-story>
</body>
</html>
"""
    target.parent.mkdir(parents=True, exist_ok=True)
    if not target.exists() or target.read_text(encoding="utf-8") != doc:
        target.write_text(doc, encoding="utf-8")
    return path_for(slug)


def link_html(g, site=None):
    """Small link from the guide page to its story ('' when the guide has no story)."""
    site = Path(site or ROOT / "deals-site")
    if not (site / DIR / f"{g['slug']}.html").exists():
        return ""
    return f'<p class="gs-story-link"><a href="{path_for(g["slug"])}">▶ {html.escape(T[g.get("lang", "en")]["link"])}</a></p>'


def cleanup(site, keep):
    """Remove stories (and their images) for guides that no longer have one. Returns removed file names."""
    d = Path(site) / DIR
    gone = []
    if not d.is_dir():
        return gone
    for f in d.glob("*.html"):
        if f.stem not in keep:
            f.unlink()
            gone.append(f.name)
    img = d / "img"
    if img.is_dir():
        used = set()
        for f in d.glob("*.html"):
            used |= set(re.findall(rf"/{DIR}/img/([^\"\s]+\.jpg)", f.read_text(encoding="utf-8")))  # backgrounds + posters
        for f in img.glob("*.jpg"):
            if f.name not in used:
                f.unlink()
                gone.append(f.name)
    return gone
