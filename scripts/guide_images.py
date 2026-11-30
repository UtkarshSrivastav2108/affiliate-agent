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


if __name__ == "__main__":
    import guide_data
    for g in guide_data.GUIDES:
        print(banner_for(g["slug"], g["h1"], g.get("lang", "en")))
