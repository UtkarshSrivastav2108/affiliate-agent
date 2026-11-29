"""Formless Realm product story card: own art background + product name + devotional line + space for
Instagram's link sticker + affiliate disclosure. 1080x1920 PNG.

usage: python3 make_story.py <background.png> <out.png> "<title>" "<hindi line>" "<detail>"
"""
import sys
from PIL import Image, ImageDraw, ImageFont, ImageFilter

W, H = 1080, 1920
bg_path, out, title, line, detail = sys.argv[1:6]
F = "/System/Library/Fonts/Kohinoor.ttc"
f_tag, f_title = ImageFont.truetype(F, 34, index=2), ImageFont.truetype(F, 84, index=3)
f_line, f_det, f_cta = ImageFont.truetype(F, 54, index=2), ImageFont.truetype(F, 40, index=1), ImageFont.truetype(F, 46, index=3)
GOLD, WHITE = (255, 205, 110), (255, 255, 255)

im = Image.open(bg_path).convert("RGB")
s = max(W / im.width, H / im.height)
im = im.resize((round(im.width * s), round(im.height * s)), Image.LANCZOS)
l, t = (im.width - W) // 2, int((im.height - H) * 0.35)
im = im.crop((l, t, l + W, t + H)).convert("RGBA")

# darken top band and the lower text area for legibility
shade = Image.new("L", (W, H), 0); d = ImageDraw.Draw(shade)
for y in range(H):
    a = 0
    if y < 420: a = int(150 * (1 - y / 420))
    if y > 980: a = max(a, int(225 * min(1, (y - 980) / 420)))
    d.line([(0, y), (W, y)], fill=a)
im = Image.alpha_composite(im, Image.merge("RGBA", (*[Image.new("L", (W, H), 0)] * 3, shade)))
d = ImageDraw.Draw(im)

def shadow_text(xy, text, font, fill, anchor="mm"):
    lay = Image.new("L", (W, H)); ImageDraw.Draw(lay).text(xy, text, font=font, fill=255, anchor=anchor)
    blk = Image.new("RGBA", (W, H), (0, 0, 0, 0)); blk.putalpha(lay.filter(ImageFilter.GaussianBlur(8)).point(lambda v: min(255, v * 2)))
    im.alpha_composite(blk); ImageDraw.Draw(im).text(xy, text, font=font, fill=fill, anchor=anchor)

def wrap(text, font, maxw):
    words, rows, cur = text.split(), [], ""
    for w_ in words:
        test = (cur + " " + w_).strip()
        if d.textlength(test, font=font) > maxw and cur: rows.append(cur); cur = w_
        else: cur = test
    rows.append(cur); return rows

# top: brand tag + disclosure
shadow_text((W / 2, 290), "FORMLESS REALM  •  BHAKTI PICKS", f_tag, GOLD)
d = ImageDraw.Draw(im); d.line([(W / 2 - 170, 322), (W / 2 + 170, 322)], fill=GOLD + (200,), width=2)
shadow_text((W / 2, 362), "#ad  ·  Affiliate link", ImageFont.truetype(F, 30, index=1), (235, 235, 235))

# lower block
y = 1120
for row in wrap(title, f_title, 940):
    shadow_text((W / 2, y), row, f_title, GOLD); y += 96
y += 10
for row in wrap(line, f_line, 940):
    shadow_text((W / 2, y), row, f_line, WHITE); y += 70
y += 6
shadow_text((W / 2, y), detail, f_det, (225, 225, 225)); y += 90

# call to action + arrow pointing at the empty sticker zone
shadow_text((W / 2, y), "नीचे Link पर tap करें", f_cta, WHITE); y += 50
d = ImageDraw.Draw(im)
cx = W / 2
d.polygon([(cx - 26, y), (cx + 26, y), (cx, y + 30)], fill=GOLD + (255,))
im.convert("RGB").save(out)
print(out, "sticker zone starts at y", y + 45)
