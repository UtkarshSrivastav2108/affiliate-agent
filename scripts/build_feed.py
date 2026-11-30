#!/usr/bin/env python3
"""Pinterest-compatible RSS 2.0 feed: deals-site/feed.xml (run after build_site.py).

One <item> per currently verified and published product (gs_common.eligible_products: 3.5★+,
available, not 0% commission, valid affiliate link, no duplicates). Each item has:
  title, description (the product's own one-line blurb + disclosure), link to the product's card on
  its category page on the claimed domain (https://goingsocial-deals.netlify.app/<page>#<ASIN> + UTM),
  and an absolute image URL to a unique branded 1000x1500 pin image generated here
  (deals-site/pins/p/<id>.png). Amazon product images are NOT used (allowed only via PA-API).
Items whose category page or card anchor is missing are skipped. Feed is validated as XML.

Pins from scripts/pin_plan.py come first: up to 3 per buying guide (title, then its FAQ questions, days apart) and
one per category/Hindi landing page, each with a real openly licensed topic photo found by scripts/guide_photos.py
(passed the photo check) and released on its own day, so Pinterest gets fresh pins daily. OWNER RULE
(1 Dec 2026): no pin without a real image, so guides without a photo wait until one is found, and product/coupon
text cards are never sent to Pinterest (their images are still drawn for other uses).
Usage: python3 scripts/build_feed.py
"""
import datetime as dt
import hashlib
import html
import sys
import xml.dom.minidom
from email.utils import format_datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gs_common as gs  # noqa: E402

SITE = gs.ROOT / "deals-site"
PINS = SITE / "pins" / "p"
BASE = gs.SITE_URL  # claimed domain
W, H = 1000, 1500
FONT = "/System/Library/Fonts/Helvetica.ttc"  # has ₹ and full Latin; index 1 = Bold
STOPS = [(233, 0, 138), (168, 59, 168), (36, 170, 224)]


def gradient():
    from PIL import Image
    g = Image.new("RGB", (1, H))
    for y in range(H):
        t = y / (H - 1)
        a, b, u = (STOPS[0], STOPS[1], t * 2) if t < .5 else (STOPS[1], STOPS[2], (t - .5) * 2)
        g.putpixel((0, y), tuple(int(a[i] + (b[i] - a[i]) * u) for i in range(3)))
    return g.resize((W, H))


def wrap(draw, text, font, maxw, max_lines):
    words, lines, cur = text.split(), [], ""
    for w in words:
        t = (cur + " " + w).strip()
        if draw.textlength(t, font=font) <= maxw:
            cur = t
        else:
            lines.append(cur)
            cur = w
    lines.append(cur)
    if len(lines) > max_lines:
        lines = lines[:max_lines]
        lines[-1] = lines[-1].rstrip(" ,.-") + "…"
    return lines


def make_pin(p, path, base_img, logo):
    from PIL import Image, ImageDraw, ImageFont
    f = lambda size, bold=True: gs.font(size, bold)
    im = base_img.copy()
    card = Image.new("RGBA", (W - 120, H - 260), (255, 255, 255, 240))
    im.paste(card, (60, 130), card)
    d = ImageDraw.Draw(im)
    d.text((110, 200), p["category"].upper(), font=f(40), fill=(194, 0, 115))
    y = 290
    for ln in wrap(d, p["title"], f(72), W - 220, 5):
        d.text((110, y), ln, font=f(72), fill=(23, 19, 28))
        y += 88
    y += 30
    for ln in wrap(d, p.get("blurb", ""), f(42, False), W - 220, 4):
        d.text((110, y), ln, font=f(42, False), fill=(93, 88, 102))
        y += 56
    d.rounded_rectangle((110, H - 420, W - 110, H - 300), radius=60, fill=(23, 19, 28))
    cta = "Check today’s price"
    d.text(((W - d.textlength(cta, font=f(46))) / 2, H - 392), cta, font=f(46), fill="white")
    if logo:
        im.paste(logo, (110, H - 250), logo)
    d.text((250, H - 215), "goingsocial-deals.netlify.app", font=f(38), fill=(60, 56, 70))
    im.save(path, optimize=True)


def make_coupon_pin(c, brand_name, path, base_img, logo):
    """Our own coupon card (no brand logos or store images): brand name, the network's offer title, code/deal note."""
    from PIL import Image, ImageDraw
    f = lambda size, bold=True: gs.font(size, bold)
    im = base_img.copy()
    card = Image.new("RGBA", (W - 120, H - 260), (255, 255, 255, 240))
    im.paste(card, (60, 130), card)
    d = ImageDraw.Draw(im)
    d.text((110, 200), "COUPON", font=f(40), fill=(194, 0, 115))
    y = 290
    for ln in wrap(d, brand_name, f(84), W - 220, 2):
        d.text((110, y), ln, font=f(84), fill=(23, 19, 28))
        y += 100
    y += 20
    for ln in wrap(d, c.get("title", ""), f(56), W - 220, 5):
        d.text((110, y), ln, font=f(56), fill=(60, 56, 70))
        y += 72
    y += 30
    note = "Code available" if c.get("code") else "No code needed"
    d.text((110, y), note, font=f(44, False), fill=(93, 88, 102))
    d.rounded_rectangle((110, H - 420, W - 110, H - 300), radius=60, fill=(23, 19, 28))
    cta = "See the offer & terms"
    d.text(((W - d.textlength(cta, font=f(46))) / 2, H - 392), cta, font=f(46), fill="white")
    if logo:
        im.paste(logo, (110, H - 250), logo)
    d.text((250, H - 215), "goingsocial-deals.netlify.app", font=f(38), fill=(60, 56, 70))
    im.save(path, optimize=True)


def coupon_items(base_img, logo, now, wanted):
    """Feed items for coupons selected for Pinterest (scripts/coupon_distribute.py: caps, no duplicates, live only)."""
    import coupon_distribute as cd
    import coupons_lib as cl
    db = cl.load()
    cd.select_pinterest(db=db)
    brands = cl.by_id(db, "brands", "slug")
    out = []
    for c in cd.pinterest_feed_coupons(db=db):
        name = brands.get(c["brand"], {}).get("name", c["brand"])
        img = PINS / f"coupon-{c['id']}.png"
        stamp = PINS / f".coupon-{c['id']}.{cd.signature(c)}"
        if not (img.exists() and stamp.exists()):
            for old in PINS.glob(f".coupon-{c['id']}.*"):
                old.unlink()
            make_coupon_pin(c, name, img, base_img, logo)
            stamp.touch()
        wanted.add(img.name)
        link = cd.coupon_url(c, SITE, source="pinterest")
        img_url = f"{BASE}/pins/p/{img.name}"
        desc = f"{name} offer: {c['title']}. Code and terms on Going Social Deals; terms set by {name}. Affiliate link."
        out.append(
            f"  <item>\n    <title>{html.escape((name + ' coupon: ' + c['title'])[:100])}</title>\n    <link>{html.escape(link)}</link>\n"
            f"    <guid isPermaLink=\"false\">gs-coupon-{c['id']}</guid>\n    <description>{html.escape(desc)}</description>\n"
            f"    <category>Coupons</category>\n    <pubDate>{now}</pubDate>\n"
            f"    <enclosure url=\"{img_url}\" length=\"{img.stat().st_size}\" type=\"image/png\"/>\n"
            f"    <media:content url=\"{img_url}\" medium=\"image\" type=\"image/png\" width=\"{W}\" height=\"{H}\"/>\n  </item>")
    return out


def guide_items(today=None):
    """Feed items for the Pinterest pin plan (scripts/pin_plan.py: up to 3 pins per guide + category pages), each
    released on its own day and only with a real checked photo. Returns (items, count)."""
    import guide_images
    import guide_photos
    import pin_plan
    photos = guide_photos.load()
    day = today or dt.datetime.now(dt.timezone(dt.timedelta(hours=5, minutes=30))).date()
    out = []
    for t in sorted(pin_plan.targets(site=SITE, save=SITE == pin_plan.SITE), key=lambda t: (t["release"], t["key"]), reverse=True):
        if t["release"] > day or not (SITE / t["path"].lstrip("/")).exists():
            continue
        photo = guide_photos.photo(t["key"], photos)
        if not photo:
            continue  # owner rule: no text-only pins
        rel = guide_images.pin_for(t["key"], t["image_title"], t["lang"], t["desc"], photo, t.get("kicker"), t.get("cta"))
        if not rel:
            continue
        img = SITE / rel.lstrip("/")
        if not img.exists():
            continue
        hi = t["lang"] == "hi"
        link = f"{BASE}{t['path']}?utm_source=pinterest&utm_medium=rss&utm_campaign=pin-{t['key']}"
        tail = (" पूरी गाइड Going Social Deals पर।" if hi else " Full guide on Going Social Deals.") if t["kind"] == "guide" \
            else (" Going Social Deals पर देखें।" if hi else " See the picks on Going Social Deals.")
        desc = t["desc"].strip() + tail + f" {guide_photos.credit(photo)}, cropped, text added."
        guid = f"gs-guide-{t['slug']}" if (t["kind"] == "guide" and t["variant"] == 1) else f"gs-pin-{t['key']}"
        when = dt.datetime.combine(t["release"], dt.time(6, 0), dt.timezone(dt.timedelta(hours=5, minutes=30)))
        cat = ("हिंदी गाइड" if hi else "Buying guides") if t["kind"] == "guide" else ("हमारी पसंद" if hi else "Our picks")
        out.append(
            f"  <item>\n    <title>{html.escape(t['title'][:100])}</title>\n    <link>{html.escape(link)}</link>\n"
            f"    <guid isPermaLink=\"false\">{guid}</guid>\n    <description>{html.escape(desc[:500])}</description>\n"
            f"    <category>{cat}</category>\n    <pubDate>{format_datetime(when)}</pubDate>\n"
            f"    <enclosure url=\"{BASE}{rel}\" length=\"{img.stat().st_size}\" type=\"image/jpeg\"/>\n"
            f"    <media:content url=\"{BASE}{rel}\" medium=\"image\" type=\"image/jpeg\" width=\"1000\" height=\"1500\"/>\n  </item>")
    used = {Path(x.split('<enclosure url="', 1)[1].split('"', 1)[0]).name for x in out}
    keep_ahead = {k for k in photos.get("photos", {})}   # pins drawn for later release stay until their day
    for f in (SITE / "pins" / "g").glob("*.jpg"):
        if f.name not in used and not any(f.name.startswith(k + "-") and len(f.name) == len(k) + 13 for k in keep_ahead):
            f.unlink()
    return out, len(out)


def main():
    try:
        from PIL import Image
    except ImportError:
        print("Pillow missing: python3 -m pip install Pillow; feed not built")
        return 1
    products = gs.load_json(gs.DATA / "products.json", [])
    ok, rejected = gs.eligible_products(products)
    PINS.mkdir(parents=True, exist_ok=True)
    base_img = gradient()
    logo_path = gs.ROOT / "brand" / "gs-square-transparent.png"
    logo = Image.open(logo_path).convert("RGBA").resize((120, 120)) if logo_path.exists() else None
    now = format_datetime(dt.datetime.now(dt.timezone.utc))
    text_cards = False  # owner rule (1 Dec 2026): text-only cards never go to Pinterest
    items, skipped, wanted = [], [], set()
    for p in ok:
        key = gs.product_key(p)
        pid = p.get("asin") or hashlib.sha1(key.encode()).hexdigest()[:12]
        page = gs.CATEGORY_PAGE.get(p["category"], "picks.html")
        page_file = SITE / page
        if not page_file.exists() or f'id="{pid}"' not in page_file.read_text(encoding="utf-8"):
            page, page_file = "picks.html", SITE / "picks.html"
            if f'id="{pid}"' not in page_file.read_text(encoding="utf-8"):
                skipped.append((key, "product card not on the site"))
                continue
        img = PINS / f"{pid}.png"
        sig = hashlib.sha1((p["title"] + p.get("blurb", "") + p["category"]).encode()).hexdigest()[:8]
        stamp = PINS / f".{pid}.{sig}"
        if not (img.exists() and stamp.exists()):
            for old in PINS.glob(f".{pid}.*"):
                old.unlink()
            make_pin(p, img, base_img, logo)
            stamp.touch()
        wanted.add(img.name)
        link = f"{BASE}/{page}?utm_source=pinterest&utm_medium=rss&utm_campaign={pid}#{pid}"
        img_url = f"{BASE}/pins/p/{img.name}"
        if not text_cards:
            continue  # image kept for other uses; text-only cards are not sent to Pinterest
        desc = f"{p.get('blurb', '').strip()} Well-rated pick; see today's price on the store. Affiliate link."
        items.append(
            f"  <item>\n    <title>{html.escape(p['title'][:100])}</title>\n    <link>{html.escape(link)}</link>\n"
            f"    <guid isPermaLink=\"false\">gs-product-{pid}</guid>\n    <description>{html.escape(desc)}</description>\n"
            f"    <category>{html.escape(p['category'])}</category>\n    <pubDate>{now}</pubDate>\n"
            f"    <enclosure url=\"{img_url}\" length=\"{img.stat().st_size}\" type=\"image/png\"/>\n"
            f"    <media:content url=\"{img_url}\" medium=\"image\" type=\"image/png\" width=\"{W}\" height=\"{H}\"/>\n  </item>")
    try:  # coupon items (never breaks the product feed)
        coupon_feed = coupon_items(base_img, logo, now, wanted) if text_cards else []
    except Exception as ex:  # noqa: BLE001
        coupon_feed = []
        print("coupon feed items skipped:", str(ex)[:160])
    items += coupon_feed
    try:  # guide items first (never breaks the rest of the feed)
        guide_feed, guide_photos_n = guide_items()
    except Exception as ex:  # noqa: BLE001
        guide_feed, guide_photos_n = [], 0
        print("guide feed items skipped:", str(ex)[:160])
    product_n = len(items) - len(coupon_feed)
    items = guide_feed + items
    for stale in PINS.glob("*.png"):  # products no longer eligible: remove their images
        if stale.name not in wanted:
            stale.unlink()
    xml_text = ('<?xml version="1.0" encoding="UTF-8"?>\n'
                '<rss version="2.0" xmlns:media="http://search.yahoo.com/mrss/" xmlns:atom="http://www.w3.org/2005/Atom">\n'
                f'<channel>\n  <title>Going Social Deals</title>\n  <link>{BASE}/</link>\n'
                f'  <atom:link href="{BASE}/feed.xml" rel="self" type="application/rss+xml"/>\n'
                '  <description>Buying guides in Hindi and English: home decor, devotional finds, gifts. Links on the site are affiliate links.</description>\n'
                f'  <language>en-in</language>\n  <lastBuildDate>{now}</lastBuildDate>\n'
                + "\n".join(items) + "\n</channel>\n</rss>\n")
    xml.dom.minidom.parseString(xml_text.encode())  # raises if invalid
    (SITE / "feed.xml").write_text(xml_text)
    print(f"feed.xml: {len(items)} items ({len(guide_feed)} guides, {guide_photos_n} with a photo; {product_n} products, "
          f"{len(coupon_feed)} coupons; text cards {'on' if text_cards else 'off'}; "
          f"eligible {len(ok)}, rejected {len(rejected)}, skipped {len(skipped)})")
    for k, why in skipped:
        print(f"  skipped {k}: {why}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
