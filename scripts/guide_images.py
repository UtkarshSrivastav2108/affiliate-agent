#!/usr/bin/env python3
"""Banner image (1200x675 JPEG) for every buying guide: og:image for shares, Article "image" for Google, and the
picture at the top of the guide (Google Discover needs a large image; max-image-preview:large is already set).

Drawn with Pillow from the guide's own title (English or Hindi, mixed-script shaping via the video renderer's fonts),
in the site's colours. File name carries a hash of the text, so a changed title gets a new image and old ones are
removed. If the fonts or Pillow are missing (some cloud jobs), nothing is drawn and the existing committed images stay.

  python3 scripts/guide_images.py      # (re)draw missing banners; build_site calls banner_for() for each guide
"""
import hashlib
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "deals-site" / "assets" / "og" / "guides"
W, H = 1200, 675
DEVANAGARI = re.compile(r"[ऀ-ॿ]")


def _fonts():
    try:
        import video_render as vr
        have, raqm = vr.fonts_available()
        if not (raqm and have.get("deva") and have.get("latin")):
            return None
        return vr
    except Exception:  # noqa: BLE001
        return None


def _wrap(vr, words, size, max_w):
    space = vr._font("latin", size).getlength(" ")
    lines, cur, cur_w = [], [], 0.0
    for w in words:
        ww = vr._font("deva" if DEVANAGARI.search(w) else "latin", size).getlength(w)
        if cur and cur_w + space + ww > max_w:
            lines.append(cur)
            cur, cur_w = [w], ww
        else:
            cur_w += (space if cur else 0) + ww
            cur.append(w)
    if cur:
        lines.append(cur)
    return lines


def draw(title, kicker, path):
    vr = _fonts()
    if not vr:
        return False
    from PIL import Image, ImageDraw
    img = Image.new("RGB", (W, H), (20, 6, 22))
    px = img.load()
    for y in range(H):                      # diagonal plum -> deep pink gradient (site colours)
        for x in range(0, W, 4):
            t = (x / W) * 0.6 + (y / H) * 0.4
            c = (int(26 + 120 * t), int(6 + 4 * t), int(40 + 50 * (1 - t)))
            for k in range(4):
                if x + k < W:
                    px[x + k, y] = c
    d = ImageDraw.Draw(img, "RGBA")
    d.ellipse((W - 420, -180, W + 160, 400), fill=(255, 90, 174, 38))
    d.ellipse((-200, H - 260, 260, H + 200), fill=(179, 156, 240, 30))
    # kicker
    kf = vr._font("deva" if DEVANAGARI.search(kicker) else "latin", 30)
    d.rounded_rectangle((72, 70, 72 + kf.getlength(kicker) + 44, 70 + 54), radius=27, fill=(255, 255, 255, 34))
    d.text((94, 70 + 38), kicker, font=kf, fill=(255, 255, 255, 235), anchor="ls")
    # title, left aligned, shrink to fit 4 lines
    size, max_w = 76, W - 150
    while True:
        lines = _wrap(vr, title.split(), size, max_w)
        if len(lines) <= 4 or size <= 44:
            break
        size -= 4
    lh = int(size * 1.36)
    y = 190 + (4 - len(lines)) * lh // 3
    space = vr._font("latin", size).getlength(" ")
    for ln in lines:
        x = 72
        for w in ln:
            f = vr._font("deva" if DEVANAGARI.search(w) else "latin", size)
            d.text((x, y + size), w, font=f, fill=(255, 255, 255, 255), anchor="ls")
            x += f.getlength(w) + space
        y += lh
    # footer: brand
    bf = vr._font("latin", 32)
    d.text((72, H - 64), "Going Social Deals", font=bf, fill=(255, 255, 255, 240), anchor="ls")
    sf = vr._font("latin", 26)
    d.text((W - 72, H - 64), "goingsocial-deals.netlify.app", font=sf, fill=(255, 220, 238, 200), anchor="rs")
    d.rectangle((72, H - 112, 72 + 90, H - 106), fill=(255, 90, 174, 255))
    path.parent.mkdir(parents=True, exist_ok=True)
    img.save(path, "JPEG", quality=86, optimize=True, progressive=True)
    return True


def banner_for(slug, title, lang="en"):
    """Site path of the guide's banner ("/assets/og/guides/<slug>-<hash>.jpg"), drawing it if needed; None if no image."""
    kicker = "हिंदी गाइड · Buying guide" if lang == "hi" else "Buying guide"
    h = hashlib.sha256(f"{title}|{kicker}|v1".encode()).hexdigest()[:8]
    name = f"{slug}-{h}.jpg"
    path = OUT / name
    if not path.exists():
        if not draw(title, kicker, path):
            old = sorted(OUT.glob(f"{slug}-*.jpg"))
            return f"/assets/og/guides/{old[-1].name}" if old else None
        for f in OUT.glob(f"{slug}-*.jpg"):
            if f.name != name:
                f.unlink()
    return f"/assets/og/guides/{name}"


PIN_OUT = ROOT / "deals-site" / "pins" / "g"
PW, PH = 1000, 1500  # Pinterest's recommended 2:3 portrait


def _words(d, vr, line, x, y, size, fill):
    space = vr._font("latin", size).getlength(" ")
    for w in line:
        f = vr._font("deva" if DEVANAGARI.search(w) else "latin", size)
        d.text((x, y), w, font=f, fill=fill, anchor="ls")
        x += f.getlength(w) + space


def draw_photo_pin(title, kicker, cta, photo, path):
    """Portrait pin with a real (openly licensed, topic) photo on top and the guide title below."""
    vr = _fonts()
    if not vr:
        return False
    from PIL import Image, ImageDraw, ImageOps
    top = 820
    img = Image.new("RGB", (PW, PH), (40, 8, 46))
    ph = ImageOps.fit(Image.open(photo).convert("RGB"), (PW, top), Image.LANCZOS, centering=(0.5, 0.45))
    img.paste(ph, (0, 0))
    d = ImageDraw.Draw(img, "RGBA")
    for y in range(top, PH):                 # plum -> deep pink panel
        t = (y - top) / (PH - top)
        d.line([(0, y), (PW, y)], fill=(int(46 + 90 * t), int(8 + 4 * t), int(60 - 20 * t)))
    kf = vr._font("deva" if DEVANAGARI.search(kicker) else "latin", 36)
    d.rounded_rectangle((56, 56, 56 + kf.getlength(kicker) + 52, 56 + 64), radius=32, fill=(20, 4, 24, 190))
    d.text((82, 56 + 45), kicker, font=kf, fill=(255, 255, 255, 245), anchor="ls")
    size, max_w = 76, PW - 140
    while True:
        lines = _wrap(vr, title.split(), size, max_w)
        if len(lines) <= 4 or size <= 52:
            break
        size -= 4
    y = top + 40
    for ln in lines[:4]:
        y += size
        _words(d, vr, ln, 70, y, size, (255, 255, 255, 255))
        y += int(size * 0.3)
    cf = vr._font("deva" if DEVANAGARI.search(cta) else "latin", 44)
    cy = max(y + 40, PH - 230)
    d.rounded_rectangle((70, cy, 70 + cf.getlength(cta) + 96, cy + 100), radius=50, fill=(255, 255, 255, 250))
    d.text((70 + 48, cy + 66), cta, font=cf, fill=(40, 10, 44, 255), anchor="ls")
    d.text((70, PH - 56), "Going Social Deals", font=vr._font("latin", 36), fill=(255, 255, 255, 240), anchor="ls")
    d.text((PW - 70, PH - 56), "goingsocial-deals.netlify.app", font=vr._font("latin", 28), fill=(255, 220, 238, 210),
           anchor="rs")
    path.parent.mkdir(parents=True, exist_ok=True)
    img.save(path, "JPEG", quality=86, optimize=True, progressive=True)
    return True


def draw_pin(title, kicker, sub, cta, path):
    """Portrait pin for the Pinterest RSS feed: the guide's own title + one-line summary, no product images."""
    vr = _fonts()
    if not vr:
        return False
    from PIL import Image, ImageDraw
    small = Image.new("RGB", (40, 60))
    for y in range(60):                      # same plum -> pink as the banners, drawn small and scaled up
        for x in range(40):
            t = (x / 40) * 0.35 + (y / 60) * 0.65
            small.putpixel((x, y), (int(26 + 120 * t), int(6 + 4 * t), int(40 + 50 * (1 - t))))
    img = small.resize((PW, PH), Image.BILINEAR)
    d = ImageDraw.Draw(img, "RGBA")
    d.ellipse((PW - 380, -160, PW + 220, 420), fill=(255, 90, 174, 40))
    d.ellipse((-260, PH - 420, 300, PH + 160), fill=(179, 156, 240, 32))
    kf = vr._font("deva" if DEVANAGARI.search(kicker) else "latin", 36)
    d.rounded_rectangle((70, 96, 70 + kf.getlength(kicker) + 52, 96 + 64), radius=32, fill=(255, 255, 255, 38))
    d.text((96, 96 + 45), kicker, font=kf, fill=(255, 255, 255, 240), anchor="ls")
    size, max_w = 96, PW - 140
    while True:
        lines = _wrap(vr, title.split(), size, max_w)
        if len(lines) <= 6 or size <= 56:
            break
        size -= 4
    lines = lines[:6]
    y = 260
    for ln in lines:
        y += size
        _words(d, vr, ln, 70, y, size, (255, 255, 255, 255))
        y += int(size * 0.36)
    y += 30
    d.rectangle((70, y, 70 + 110, y + 8), fill=(255, 90, 174, 255))
    y += 36
    sub_lines = _wrap(vr, sub.split(), 42, max_w)
    room = max(0, (PH - 420 - y) // 60)
    if len(sub_lines) > room:
        sub_lines = sub_lines[:room]
        if sub_lines:
            sub_lines[-1] = sub_lines[-1][:-1] + [sub_lines[-1][-1].rstrip(".,;:।") + "…"]
    for ln in sub_lines:
        y += 46
        _words(d, vr, ln, 70, y, 42, (255, 226, 241, 235))
        y += 14
    cf = vr._font("deva" if DEVANAGARI.search(cta) else "latin", 44)
    cw = cf.getlength(cta)
    d.rounded_rectangle((70, PH - 300, 70 + cw + 96, PH - 300 + 104), radius=52, fill=(255, 255, 255, 250))
    d.text((70 + 48, PH - 300 + 68), cta, font=cf, fill=(40, 10, 44, 255), anchor="ls")
    d.text((70, PH - 96), "Going Social Deals", font=vr._font("latin", 40), fill=(255, 255, 255, 240), anchor="ls")
    d.text((70, PH - 50), "goingsocial-deals.netlify.app", font=vr._font("latin", 30), fill=(255, 220, 238, 210),
           anchor="ls")
    path.parent.mkdir(parents=True, exist_ok=True)
    img.save(path, "JPEG", quality=86, optimize=True, progressive=True)
    return True


def pin_for(slug, title, lang="en", sub="", photo=None, kicker=None, cta=None):
    """Site path of a Pinterest pin ("/pins/g/<slug>-<hash>.jpg"), drawing it if needed; None if no image.
    slug is the pin key (guide slug, "<slug>--v2", "cat-<page>"); photo: a guide_photos entry -> photo pin."""
    hi = lang == "hi"
    kicker = kicker or ("हिंदी गाइड" if hi else "Buying guide")
    cta = cta or ("पूरी गाइड पढ़ें" if hi else "Read the full guide")
    pid = (photo or {}).get("id", "")
    h = hashlib.sha256(f"{title}|{sub}|{kicker}|{cta}|{pid}|pin2".encode()).hexdigest()[:8]
    name = f"{slug}-{h}.jpg"
    path = PIN_OUT / name
    if not path.exists():
        ok = (draw_photo_pin(title, kicker, cta, ROOT / photo["file"], path) if photo
              else draw_pin(title, kicker, sub, cta, path))
        if not ok:
            old = sorted(f for f in PIN_OUT.glob(f"{slug}-*.jpg") if re.fullmatch(rf"{re.escape(slug)}-[0-9a-f]{{8}}\.jpg", f.name))
            return f"/pins/g/{old[-1].name}" if old else None
        for f in PIN_OUT.glob(f"{slug}-*.jpg"):
            if f.name != name and re.fullmatch(rf"{re.escape(slug)}-[0-9a-f]{{8}}\.jpg", f.name):
                f.unlink()
    return f"/pins/g/{name}"


if __name__ == "__main__":
    import guide_data
    for g in guide_data.GUIDES:
        print(banner_for(g["slug"], g["h1"], g.get("lang", "en")))
        import guide_photos
        print(pin_for(g["slug"], g["h1"], g.get("lang", "en"), g["desc"], guide_photos.photo(g["slug"])))
