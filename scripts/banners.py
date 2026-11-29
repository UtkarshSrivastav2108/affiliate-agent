#!/usr/bin/env python3
"""Homepage banners (hero, category tiles, seasonal strip) and social share images (Open Graph).

Banners come only from the owner's own images, processed by scripts/ingest_banners.py into
deals-site/assets/{hero,categories,seasonal,og}/ and listed in deals-site/assets/banners.json.
When an image is missing, the page renders exactly as before (no placeholder or stock art).

Social cards (1200x630, needed by Google Discover and link previews):
  deals-site/assets/og/og-default-<hash>.png   brand card (or the owner's og-default image if ingested)
  deals-site/assets/og/p/<ASIN>-<hash>.png     per product: our product-type tile + short title
Files carry a content hash because /assets/* is served with a 1-year immutable cache (deals-site/_headers).
Generation is incremental: unchanged inputs are skipped (state in data/og-cache/cards.json).
"""
import hashlib
import html
import json
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SITE = ROOT / "deals-site"
CACHE = ROOT / "data" / "og-cache"
SITE_URL = "https://goingsocial-deals.netlify.app"
OG_W, OG_H = 1200, 630
CARD_VERSION = 1
e = html.escape

# Category page -> banner name (owner files cat-<name>.jpg in ~/Downloads/gsd-banners/)
CAT_BANNER = {"devotional.html": "cat-devotional", "home-decor.html": "cat-home-decor", "home-kitchen.html": "cat-kitchen",
              "electronics.html": "cat-electronics", "grooming.html": "cat-grooming", "car.html": "cat-car",
              "fashion.html": "cat-fashion", "gifts.html": "cat-gifts"}


def manifest(site=SITE):
    p = Path(site) / "assets" / "banners.json"
    try:
        return json.loads(p.read_text()) if p.exists() else {}
    except (ValueError, OSError):
        return {}


def _exists(entry, site):
    """Every file referenced by an entry must exist, else the entry is ignored (page falls back)."""
    if not entry:
        return False
    for w in entry.get("widths", []):
        for ext in ("webp", "jpg"):
            if not (Path(site) / f"{entry['base'].lstrip('/')}-{w}.{ext}").exists():
                return False
    return bool(entry.get("widths"))


def srcset(entry, ext):
    return ", ".join(f"{entry['base']}-{w}.{ext} {w}w" for w in entry["widths"])


def _img(entry, *, alt, sizes, cls="", eager=False):
    small = entry["widths"][0]
    load = 'fetchpriority="high" decoding="async"' if eager else 'loading="lazy" decoding="async"'
    return (f'<img{f" class={chr(34)}{cls}{chr(34)}" if cls else ""} src="{entry["base"]}-{small}.jpg" '
            f'srcset="{srcset(entry, "jpg")}" sizes="{sizes}" width="{entry["w"]}" height="{entry["h"]}" alt="{e(alt)}" {load}>')


def hero_choice(site=SITE, day=None):
    """Which hero variant shows today: rotates one per day through manifest "hero_order" from "hero_anchor"
    (deterministic; no carousel). Returns (desktop_name, mobile_name) or (None, None)."""
    import datetime as dt
    m = manifest(site)
    order = [h for h in m.get("hero_order") or sorted(k for k in m if k.startswith("hero-desktop")) if _exists(m.get(h), site)]
    if not order:
        return None, None
    day = day or dt.date.today()
    try:
        anchor = dt.date.fromisoformat(m.get("hero_anchor", ""))
    except ValueError:
        anchor = dt.date(2026, 1, 1)
    name = order[(day - anchor).days % len(order)]
    mob = name.replace("hero-desktop", "hero-mobile")
    return name, (mob if _exists(m.get(mob), site) else "hero-mobile")  # owner's hero-mobile serves every variant


def hero_picture(site=SITE, day=None):
    """Art-directed hero <picture> (wide desktop image; phones get the subject crop shown above the text),
    or "" when no hero image was ingested."""
    m = manifest(site)
    dn, mn = hero_choice(site, day)
    if not dn:
        return ""
    d, mob = m.get(dn), m.get(mn)
    alt = d.get("alt") or ""
    src = ""
    if _exists(mob, site):
        # width/height on the phone sources: the phone crop is taller than the desktop image, so without its own
        # size the browser reserves a 16:9 box first and the text below jumps when the crop arrives (mobile CLS).
        wh = f' width="{mob["w"]}" height="{mob["h"]}"' if mob.get("w") and mob.get("h") else ""
        src += (f'<source media="(max-width: 760px)" type="image/webp" srcset="{srcset(mob, "webp")}" sizes="100vw"{wh}>'
                f'<source media="(max-width: 760px)" srcset="{srcset(mob, "jpg")}" sizes="100vw"{wh}>')
    src += f'<source type="image/webp" srcset="{srcset(d, "webp")}" sizes="100vw">'
    return (f'<picture class="gs-hero__media{" has-mobile" if _exists(mob, site) else ""}">{src}'
            f'{_img(d, alt=alt, sizes="100vw", eager=True)}</picture>')


def hero_preload(site=SITE, day=None):
    """<link rel=preload> for today's hero (the homepage LCP image), one per breakpoint, matching hero_picture's
    WebP sources so the browser fetches exactly the file it will paint, before CSS is parsed. "" without a hero."""
    m = manifest(site)
    dn, mn = hero_choice(site, day)
    if not dn:
        return ""
    d, mob = m.get(dn), m.get(mn)
    out = ""
    if _exists(mob, site):
        out += (f'\n<link rel="preload" as="image" type="image/webp" media="(max-width: 760px)" '
                f'imagesrcset="{srcset(mob, "webp")}" imagesizes="100vw" fetchpriority="high">')
        media = ' media="(min-width: 761px)"'
    else:
        media = ""
    out += (f'\n<link rel="preload" as="image" type="image/webp"{media} '
            f'imagesrcset="{srcset(d, "webp")}" imagesizes="100vw" fetchpriority="high">')
    return out


def cat_picture(page_file, site=SITE):
    """<picture> for a category tile when the owner supplied cat-<name>, else None."""
    entry = manifest(site).get(CAT_BANNER.get(page_file, ""))
    if not _exists(entry, site):
        return None
    return (f'<picture><source type="image/webp" srcset="{srcset(entry, "webp")}" sizes="(max-width: 559px) 50vw, 240px">'
            f'{_img(entry, alt="", sizes="(max-width: 559px) 50vw, 240px")}</picture>')


def _festival_dates(year_from, year_to):
    """{event name lower: date} from the campaign engine (data/festivals.json); {} if unavailable."""
    import datetime as dt
    try:
        sys.path.insert(0, str(ROOT / "scripts"))
        import campaigns
        return {str(ev.get("name", "")).lower(): dt.date.fromisoformat(str(ev.get("date"))[:10])
                for ev in campaigns.calendar_between(dt.date(year_from, 1, 1), dt.date(year_to, 12, 31)) if ev.get("date")}
    except Exception:
        return {}


def season_windows(day):
    """[(name, start, end, priority)] around `day`. Specific festival windows beat the long wedding season.
    Dates come from the campaign engine where available; fixed fallbacks otherwise."""
    import datetime as dt
    fest = _festival_dates(day.year - 1, day.year + 1)
    find = lambda key, year: next((d for n, d in fest.items() if key in n and d.year == year), None)
    out = []
    for y in (day.year - 1, day.year, day.year + 1):
        out.append(("winter-newyear", dt.date(y, 12, 1), dt.date(y + 1, 1, 6), 2))
        lohri, sank = find("lohri", y), find("sankranti", y)
        out.append(("sankranti-lohri", (lohri or dt.date(y, 1, 13)) - dt.timedelta(days=3), (sank or dt.date(y, 1, 15)) + dt.timedelta(days=1), 3))
        out.append(("valentine", dt.date(y, 2, 7), dt.date(y, 2, 14), 3))
        shiv = find("shivratri", y)
        if shiv:
            out.append(("shivratri", shiv - dt.timedelta(days=7), shiv, 3))
        out.append(("wedding", dt.date(y, 11, 15), dt.date(y + 1, 2, 28), 1))  # festivals.json wedding season
    return out


def seasonal_html(site=SITE, day=None):
    """Seasonal strip (4:1) under the hero, only inside its season window (see season_windows). The wedding strip
    fills Fri-Sun in Nov-Feb when no festival window is active. alt.json may give an entry "from"/"to" (MM-DD)."""
    import datetime as dt
    day = day or dt.date.today()
    items = {s.get("name"): s for s in manifest(site).get("seasonal", []) if _exists(s, site)}
    if not items:
        return ""
    live = []
    for name, start, end, prio in season_windows(day):
        if name in items and start <= day <= end and (name != "wedding" or day.weekday() >= 4):
            live.append((prio, name))
    for name, s in items.items():  # owner-defined windows
        if s.get("from") and s.get("to"):
            f, t = (dt.date(day.year, *map(int, s[k].split("-"))) for k in ("from", "to"))
            if (f <= day <= t) if f <= t else (day >= f or day <= t):
                live.append((4, name))
    if not live:
        return ""
    s = items[max(live)[1]]
    pic = (f'<picture><source type="image/webp" srcset="{srcset(s, "webp")}" sizes="(max-width: 1240px) 100vw, 1200px">'
           f'{_img(s, alt=s.get("alt") or "", sizes="(max-width: 1240px) 100vw, 1200px")}</picture>')
    inner = f'<a href="{e(s["link"])}" data-collection="seasonal">{pic}</a>' if s.get("link") else pic
    return f'<section class="gs-section gs-seasonal"><div class="gs-container"><div class="gs-seasonal__frame">{inner}</div></div></section>'


# ------------------------------------------------------------------ Open Graph cards

def _font(size, bold=True):
    sys.path.insert(0, str(ROOT / "scripts"))
    import gs_common as gs
    return gs.font(size, bold=bold)


def _gradient(w, h):
    from PIL import Image
    stops = [(233, 0, 138), (168, 59, 168), (36, 170, 224)]
    im = Image.new("RGB", (w, 1))
    for x in range(w):
        t = x / max(1, w - 1)
        a, b, u = (stops[0], stops[1], t * 2) if t < .5 else (stops[1], stops[2], (t - .5) * 2)
        im.putpixel((x, 0), tuple(int(a[i] + (b[i] - a[i]) * u) for i in range(3)))
    return im.resize((w, h))


def _wrap(draw, text, font, width, max_lines):
    words, lines, cur = text.split(), [], ""
    for w in words:
        test = (cur + " " + w).strip()
        if draw.textlength(test, font=font) <= width:
            cur = test
        else:
            if cur:
                lines.append(cur)
            cur = w
        if len(lines) == max_lines:
            break
    if cur and len(lines) < max_lines:
        lines.append(cur)
    if len(lines) == max_lines and " ".join(lines) != " ".join(words):
        while draw.textlength(lines[-1] + "…", font=font) > width and " " in lines[-1]:
            lines[-1] = lines[-1].rsplit(" ", 1)[0]
        lines[-1] += "…"
    return lines


def _logo(size):
    from PIL import Image
    p = ROOT / "brand" / "upload-assets" / "gs-logo-square-transparent.png"
    return Image.open(p).convert("RGBA").resize((size, size)) if p.exists() else None


def render_default_card(out):
    from PIL import Image, ImageDraw
    im = Image.new("RGB", (OG_W, OG_H), (247, 246, 243))
    im.paste(_gradient(OG_W, 14), (0, 0))
    d = ImageDraw.Draw(im)
    d.ellipse((820, 180, 1320, 680), fill=(251, 233, 242))
    d.ellipse((960, -120, 1300, 220), fill=(236, 231, 248))
    badge = Image.new("RGB", (150, 150), "white")
    mask = Image.new("L", (150, 150), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, 149, 149), 34, fill=255)
    im.paste(badge, (90, 120), mask)
    logo = _logo(118)
    if logo:
        im.paste(logo, (106, 136), logo)
    d.text((90, 310), "Going Social Deals", font=_font(76), fill=(23, 21, 27))
    d.text((92, 410), "Hand-checked, well-rated finds from Indian stores", font=_font(34, False), fill=(92, 87, 100))
    d.text((92, 520), "goingsocial-deals.netlify.app", font=_font(28), fill=(184, 0, 107))
    out.parent.mkdir(parents=True, exist_ok=True)
    im.save(out, optimize=True)


def chrome_path():
    for c in ("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome", shutil.which("google-chrome") or "",
              shutil.which("chromium") or "", shutil.which("chromium-browser") or ""):
        if c and Path(c).exists():
            return c
    return None


def rasterize_svg(svg, out, chrome=None, w=800, h=500):
    """SVG -> PNG with headless Chrome (no Python dependency). Returns True on success."""
    chrome = chrome or chrome_path()
    if not chrome:
        return False
    with tempfile.TemporaryDirectory() as td:
        try:
            r = subprocess.run([chrome, "--headless=new", "--disable-gpu", "--hide-scrollbars", f"--user-data-dir={td}",
                                "--default-background-color=00000000", f"--window-size={w},{h}",
                                f"--screenshot={out}", Path(svg).resolve().as_uri()], capture_output=True, timeout=60)
        except (subprocess.TimeoutExpired, OSError):
            return False
    return r.returncode == 0 and Path(out).exists() and Path(out).stat().st_size > 2000


def render_product_card(p, tile_png, out, label=""):
    from PIL import Image, ImageDraw
    im = Image.new("RGB", (OG_W, OG_H), (247, 246, 243))
    im.paste(_gradient(OG_W, 10), (0, 0))
    d = ImageDraw.Draw(im)
    tw, th = 560, 350
    x0, y0 = OG_W - tw - 60, (OG_H - th) // 2 + 6
    mask = Image.new("L", (tw, th), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, tw - 1, th - 1), 26, fill=255)
    if tile_png and Path(tile_png).exists():
        tile = Image.open(tile_png).convert("RGB").resize((tw, th))
    else:
        tile = Image.new("RGB", (tw, th), (241, 239, 235))
        td = ImageDraw.Draw(tile)
        f = _font(40)
        lw = td.textlength(label or "Product", font=f)
        td.text(((tw - lw) / 2, th / 2 - 24), label or "Product", font=f, fill=(90, 58, 166))
    im.paste(tile, (x0, y0), mask)
    left = 70
    chip = (label or p.get("category", "")).strip()
    if chip:
        f = _font(24)
        cw = d.textlength(chip, font=f) + 36
        d.rounded_rectangle((left, 92, left + cw, 136), 22, fill=(251, 233, 242))
        d.text((left + 18, 101), chip, font=f, fill=(184, 0, 107))
    tf = _font(46)
    y = 166
    for line in _wrap(d, p.get("title", ""), tf, x0 - left - 40, 4):
        d.text((left, y), line, font=tf, fill=(23, 21, 27))
        y += 58
    d.text((left, max(y + 14, 430)), "See today’s price on the store", font=_font(26, False), fill=(92, 87, 100))
    logo = _logo(54)
    if logo:
        im.paste(logo, (left, 532), logo)
    d.text((left + 66, 545), "Going Social Deals", font=_font(26), fill=(23, 21, 27))
    out.parent.mkdir(parents=True, exist_ok=True)
    im.save(out, "JPEG", quality=86, optimize=True, progressive=True)


def _h(*parts):
    h = hashlib.sha1()
    for x in parts:
        h.update(x if isinstance(x, bytes) else str(x).encode())
    return h.hexdigest()[:10]


def ensure_og(products, site=SITE, label_of=None, workers=4):
    """Create/refresh social cards. Returns (default_url, {product_key: url}). Fast when nothing changed."""
    site = Path(site)
    ogdir = site / "assets" / "og"
    state_p = CACHE / "cards.json"
    try:
        state = json.loads(state_p.read_text()) if state_p.exists() else {}
    except ValueError:
        state = {}
    # default card: owner's og-default (ingested) wins
    m = manifest(site)
    owner = m.get("og-default")
    if owner and (site / owner.lstrip("/")).exists():
        default_url = SITE_URL + owner
        for old in ogdir.glob("og-default-*.png"):  # generated card no longer needed
            old.unlink()
    else:
        key = _h("default", CARD_VERSION, (ROOT / "brand/upload-assets/gs-logo-square-transparent.png").stat().st_mtime
                 if (ROOT / "brand/upload-assets/gs-logo-square-transparent.png").exists() else 0)
        out = ogdir / f"og-default-{key}.png"
        if not out.exists():
            for old in ogdir.glob("og-default-*.png"):
                old.unlink()
            render_default_card(out)
        default_url = f"{SITE_URL}/assets/og/{out.name}"
    # product cards
    chrome = chrome_path()
    CACHE.mkdir(parents=True, exist_ok=True)
    jobs, urls, keep = [], {}, set()
    for p in products:
        k = p.get("asin") or p.get("key")
        if not k:
            continue
        svg = site / "img" / "p" / f"{k}.svg"
        svg_bytes = svg.read_bytes() if svg.exists() else b""
        label = label_of(p) if label_of else ""
        hk = _h(CARD_VERSION, svg_bytes, p.get("title", ""), label, bool(chrome))
        out = ogdir / "p" / f"{k}-{hk}.jpg"
        keep.add(out.name)
        urls[k] = f"{SITE_URL}/assets/og/p/{out.name}"
        if not out.exists():
            jobs.append((p, svg, out, label, hk))

    def work(job):
        p, svg, out, label, hk = job
        tile = None
        if chrome and svg.exists():
            tile = CACHE / f"{out.stem}-tile.png"
            if not tile.exists() and not rasterize_svg(svg, tile, chrome):
                tile = None
        render_product_card(p, tile, out, label)
        if tile and tile.exists():
            tile.unlink()
        return out.name

    if jobs:
        with ThreadPoolExecutor(max_workers=workers) as ex:
            list(ex.map(work, jobs))
    for f in (ogdir / "p").glob("*.*") if (ogdir / "p").exists() else []:
        if f.name not in keep:
            f.unlink()
    state.update({"version": CARD_VERSION, "products": len(urls), "generated_last_run": len(jobs)})
    state_p.write_text(json.dumps(state, indent=1) + "\n")
    return default_url, urls
