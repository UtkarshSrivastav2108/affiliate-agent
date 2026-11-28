#!/usr/bin/env python3
"""Unified content engine: one verified product -> one bundle of platform-ready content.

For each verified product (data/products.json through gs.eligible_products; today's daily pool first) it
writes data/content/<date>/<key>.json with:
  telegram (the exact text telegram_post.py would send), pinterest (our branded pin), video (branded Short
  file/metadata from auto_video_shorts), youtube (title/description), instagram (Reel caption, link-in-bio
  wording because IG captions don't make links clickable), facebook (caption with a clickable link),
  carousel (slide plan from verified text only), whatsapp (short ready-to-post update), newsletter
  (recommendation snippet) and website (which page/section the product belongs to).
Plus data/content/<date>/collections.json: daily category collections and festival/seasonal collections
(data/festivals.json via campaigns.upcoming_categories).

Rules: only verified catalogue text (title, blurb, category, product type); no prices, ratings or discounts
unless the product has an authorized price_source (PA-API / Creators API / network feed); images only from
our own pins/tiles (scripts/product_images.py) - never Amazon images. Every link carries UTM tags:
  utm_source=<platform>&utm_medium=<format>&utm_campaign=<date or campaign id>&utm_content=<product key>
(docs/growth/utm.md). Every bundle carries the affiliate disclosure. Nothing is published here.

Usage: python3 scripts/content_engine.py [--date YYYY-MM-DD] [--limit 10] [--render] [--dry-run]
"""
import argparse
import datetime as dt
import json
import re
import sys
import urllib.parse
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gs_common as gs  # noqa: E402

NAME = "content-engine"
DISCLOSURE = "#ad · affiliate link"
PRICE_SOURCES = {"pa-api", "creators-api", "network-feed"}
# Sensible, specific hashtags per category (kept short: IG allows max 30, fewer reads better).
HASHTAGS = {
    "Shiva Paintings": ["#mahadev", "#shiva", "#walldecor", "#homedecorindia"],
    "Deity Paintings": ["#walldecor", "#poojaroom", "#homedecorindia"],
    "Car Dashboard Idols": ["#cardecor", "#cardashboard", "#bholenath"],
    "Keychains": ["#keychain", "#mahadev", "#giftideas"],
    "Devotional": ["#poojaroom", "#devotional", "#giftideas"],
    "Home Decor": ["#homedecorindia", "#roomdecor", "#interiordesign"],
    "Gifts & Decor": ["#giftideas", "#homedecorindia"],
    "Home & Kitchen": ["#kitchenessentials", "#homeessentials", "#newhome"],
    "Electronics": ["#gadgets", "#techdeals", "#budgetgadgets"],
    "Personal Care": ["#grooming", "#selfcare"],
    "Beauty": ["#beauty", "#selfcare"],
    "Car Accessories": ["#caraccessories", "#cardecor"],
    "Fashion": ["#fashionaccessories", "#style"],
}
BASE_TAGS = ["#amazonfinds", "#goingsocialdeals"]


# ------------------------------------------------------------------ helpers

def utm(url, source, medium, campaign, content):
    """Add UTM params (keeps an existing query and #fragment)."""
    base, frag = (url.split("#", 1) + [""])[:2]
    sep = "&" if "?" in base else "?"
    q = urllib.parse.urlencode({"utm_source": source, "utm_medium": medium, "utm_campaign": campaign,
                                "utm_content": content})
    return f"{base}{sep}{q}" + (f"#{frag}" if frag else "")


def landing(p, site=None):
    """Our page for the product: /p/<ASIN>.html when it exists, else its category page anchored to the card."""
    site = Path(site or gs.ROOT / "deals-site")
    k = gs.product_key(p)
    if p.get("asin") and (site / "p" / f"{p['asin']}.html").exists():
        return f"{gs.SITE_URL}/p/{p['asin']}.html"
    page = gs.CATEGORY_PAGE.get(p.get("category"), "picks.html")
    if not (site / page).exists():
        page = "picks.html"
    return f"{gs.SITE_URL}/{page}" + (f"#{k}" if p.get("asin") else "")


def verified_price(p):
    v = p.get("price_inr")
    if isinstance(v, (int, float)) and v > 0 and p.get("price_source") in PRICE_SOURCES:
        if p.get("store", "amazon") == "amazon" and p.get("price_source") not in ("pa-api", "creators-api"):
            return None
        return int(v)
    return None


def short(text, n=60):
    text = (text or "").strip()
    if len(text) <= n:
        return text
    return text[:n].rsplit(" ", 1)[0].rstrip(" -,|(") + "…"


def tags_for(p):
    return (HASHTAGS.get(p.get("category"), []) + BASE_TAGS)[:8]


def type_label(p):
    try:
        import product_images as pi
        return pi.LABELS.get(pi.product_type(p), "")
    except Exception:
        return ""


def image_refs(p, site=None):
    """Our own images only: branded pin (Pinterest/IG photo) and product tile."""
    site = Path(site or gs.ROOT / "deals-site")
    k = gs.product_key(p)
    out = {}
    if (site / "pins" / "p" / f"{k}.png").exists():
        out["pin"] = f"/pins/p/{k}.png"
    if (site / "img" / "p" / f"{k}.svg").exists():
        out["tile"] = f"/img/p/{k}.svg"
    return out


def video_ref(p):
    """Branded Short already rendered by auto_video_shorts (manifest), plus its YouTube metadata."""
    k = gs.product_key(p)
    manifest = gs.load_json(gs.DATA / "videos" / "manifest.json", {})
    f = (manifest.get(k) or {}).get("file")
    path = f"data/videos/{f}" if f and (gs.DATA / "videos" / f).exists() else None
    try:
        import auto_video_shorts as v
        meta = v.metadata(p, branded=True)
    except Exception:
        meta = {}
    return {"file": path, "rendered": bool(path),
            "render_cmd": f"python3 scripts/auto_video_shorts.py --mode branded --limit 1 --product-id {k}",
            "public_url_hint": f"{gs.SITE_URL}/media/{Path(path).name}" if path else None}, meta


# ------------------------------------------------------------------ bundle

def bundle(p, day, campaign=None, site=None):
    k = gs.product_key(p)
    camp = campaign or str(day)
    page = landing(p, site)
    title, blurb = p["title"], (p.get("blurb") or "").strip()
    name = short(title, 60)
    kind = type_label(p)
    price = verified_price(p)
    price_line = f"Price when checked: ₹{price:,} (prices change; check the store)." if price else ""
    hashtags = " ".join(tags_for(p))
    link = lambda src, med: utm(page, src, med, camp, k)  # noqa: E731

    try:
        import telegram_post
        telegram_text = telegram_post.message(p, gs.amazon_tag("telegram"))
    except Exception as e:  # never break the bundle because of one channel
        telegram_text = f"(telegram text unavailable: {e})"
    vid, ymeta = video_ref(p)
    imgs = image_refs(p, site)

    ig = "\n".join(x for x in [
        f"{name}",
        blurb,
        price_line,
        "🔗 Link in bio → Going Social Deals" + (f" (search \"{short(title, 30)}\")" if title else ""),
        DISCLOSURE,
        hashtags,
    ] if x)
    fb = "\n\n".join(x for x in [f"{name}", blurb, price_line, f"See it here: {link('facebook', 'post')}",
                                 DISCLOSURE] if x)
    slides = [{"n": 1, "text": name, "image": imgs.get("tile") or imgs.get("pin")},
              {"n": 2, "text": blurb or title}]
    if kind:
        slides.append({"n": 3, "text": f"{kind} · {p['category']}"})
    slides.append({"n": len(slides) + 1, "text": f"Link in bio · {DISCLOSURE}"})
    wa = "\n".join(x for x in [f"*{name}*", blurb, price_line, link("whatsapp", "channel"), f"_{DISCLOSURE}_"] if x)
    return {
        "key": k, "date": str(day), "campaign": camp, "title": title, "category": p["category"],
        "type": kind, "landing": page, "price_verified": bool(price), "images": imgs,
        "telegram": {"text": telegram_text},
        "pinterest": {"image": imgs.get("pin"), "title": name, "description": f"{blurb} {DISCLOSURE}".strip(),
                      "link": link("pinterest", "pin"),
                      "note": "Pinterest publishes from feed.xml automatically (scripts/build_feed.py)."},
        "video": vid,
        "youtube": {"title": ymeta.get("title"), "description": ymeta.get("description")},
        "instagram": {"reel_caption": ig[:2200], "bio_link": link("instagram", "bio"),
                      "video": vid.get("file"), "photo": imgs.get("pin")},
        "facebook": {"caption": fb, "link": link("facebook", "post"), "video": vid.get("file"), "photo": imgs.get("pin")},
        "carousel": {"slides": slides, "caption": ig[:2200]},
        "whatsapp": {"text": wa[:700], "share_link": "https://wa.me/?text=" + urllib.parse.quote(wa[:700])},
        "newsletter": {"heading": name, "text": blurb, "link": link("newsletter", "email"), "disclosure": DISCLOSURE},
        "website": {"page": page.replace(gs.SITE_URL, ""), "section": p["category"]},
    }


def check_bundle(b):
    """Problems that must block publishing this bundle (empty list = OK)."""
    problems = []
    for field in ("telegram", "pinterest", "instagram", "facebook", "whatsapp", "newsletter", "carousel", "website"):
        if not b.get(field):
            problems.append(f"missing {field}")
    texts = [b["instagram"]["reel_caption"], b["facebook"]["caption"], b["whatsapp"]["text"], b["carousel"]["caption"]]
    if any(DISCLOSURE not in t for t in texts):
        problems.append("disclosure missing")
    for url in (b["facebook"]["link"], b["instagram"]["bio_link"], b["newsletter"]["link"], b["pinterest"]["link"]):
        if "utm_source=" not in url or "utm_content=" not in url:
            problems.append(f"UTM missing: {url}")
    if not b.get("price_verified") and any(re.search(r"₹\s?\d", t) for t in texts):
        problems.append("price shown without an authorized source")
    blob = json.dumps(b)
    if re.search(r"media-amazon\.com|ssl-images-amazon\.com", blob):
        problems.append("Amazon image referenced")
    return problems


# ------------------------------------------------------------------ collections

def collections(products, day):
    out, by_cat = [], {}
    for p in products:
        by_cat.setdefault(p["category"], []).append(p)
    for cat, items in by_cat.items():
        if len(items) < 2:
            continue
        page = gs.CATEGORY_PAGE.get(cat, "picks.html")
        out.append({"type": "daily-category", "title": f"{cat}: today's picks", "category": cat,
                    "items": [gs.product_key(p) for p in items[:6]],
                    "link": utm(f"{gs.SITE_URL}/{page}", "multi", "collection", str(day), cat)})
    try:
        import campaigns
        for occ in campaigns.upcoming_categories(30, on=day):
            items = [p for p in products if p["category"] in occ.get("categories", [])]
            if len(items) >= 2:
                out.append({"type": "festival" if not occ.get("season") else "season", "title": occ["name"],
                            "date": occ["date"], "date_status": occ.get("status"),
                            "items": [gs.product_key(p) for p in items[:8]],
                            "link": utm(f"{gs.SITE_URL}/picks.html", "multi", "collection", occ["id"], occ["id"])})
    except Exception as e:
        gs.log(NAME, f"festival collections skipped: {e}")
    return out


# ------------------------------------------------------------------ regional (Tier 2/3) Instagram/Facebook plan

REGIONAL_CATS = {
    "kitchen-home": {"categories": ["Home & Kitchen"]},
    "everyday-gadgets": {"categories": ["Electronics"]},  # owner's "budget gadgets": no cheapness claim without a verified price
    "home-organization": {"types": {"container", "shelves", "tiffin"}},
    "pooja-room": {"categories": ["Shiva Paintings", "Deity Paintings", "Devotional"]},
    "gifts": {"categories": ["Gifts & Decor", "Home Decor", "Keychains"]},
}
HOOKS = {
    "hinglish": {"kitchen-home": "Kitchen ka kaam aasaan karne wali cheez 👇", "everyday-gadgets": "Roz kaam aane wala gadget 👇",
                 "home-organization": "Ghar ko organised rakhne ka simple tareeka 👇", "pooja-room": "Pooja ghar ke liye sundar choice 🙏",
                 "gifts": "Gift dhoondh rahe ho? Ye dekho 🎁", "festival": "{festival} ki taiyari 🪔"},
    "hi": {"kitchen-home": "रसोई का काम आसान करने वाली चीज़ 👇", "everyday-gadgets": "रोज़ काम आने वाला गैजेट 👇",
           "home-organization": "घर को व्यवस्थित रखने का आसान तरीका 👇", "pooja-room": "पूजा घर के लिए सुंदर विकल्प 🙏",
           "gifts": "तोहफ़ा ढूंढ रहे हैं? ये देखिए 🎁", "festival": "{festival} की तैयारी 🪔"},
    "en": {"kitchen-home": "Makes everyday kitchen work easier 👇", "everyday-gadgets": "A gadget you'll actually use every day 👇",
           "home-organization": "A simple way to keep your home organised 👇", "pooja-room": "A lovely pick for your pooja room 🙏",
           "gifts": "Looking for a gift? Take a look 🎁", "festival": "Getting ready for {festival} 🪔"},
}
# Extra languages: natural short lines (not literal translations); always flagged needs_native_qa.
EXTRA_LINES = {
    "bn": ("ঘরের জন্য কাজের জিনিস 👇", "দাম রোজ বদলায় — Amazon-এ দেখে নিন।", "লিংক বায়োতে 🔗", "এখানে দেখুন: {url}"),
    "mr": ("घरासाठी उपयोगी वस्तू 👇", "किंमत रोज बदलते — Amazon वर तपासा.", "लिंक बायोमध्ये 🔗", "इथे पाहा: {url}"),
    "gu": ("ઘર માટે કામની વસ્તુ 👇", "કિંમત રોજ બદલાય છે — Amazon પર તપાસો.", "લિંક બાયોમાં 🔗", "અહીં જુઓ: {url}"),
    "ta": ("வீட்டுக்குப் பயனுள்ள பொருள் 👇", "விலை தினமும் மாறும் — Amazon-இல் பாருங்கள்.", "லிங்க் பயோவில் 🔗", "இங்கே பாருங்கள்: {url}"),
    "te": ("ఇంటికి ఉపయోగపడే వస్తువు 👇", "ధర రోజూ మారుతుంది — Amazon లో చూడండి.", "లింక్ బయోలో 🔗", "ఇక్కడ చూడండి: {url}"),
    "kn": ("ಮನೆಗೆ ಉಪಯುಕ್ತ ವಸ್ತು 👇", "ಬೆಲೆ ದಿನವೂ ಬದಲಾಗುತ್ತದೆ — Amazon ನಲ್ಲಿ ನೋಡಿ.", "ಲಿಂಕ್ ಬಯೋದಲ್ಲಿ 🔗", "ಇಲ್ಲಿ ನೋಡಿ: {url}"),
}
BASE_LINES = {  # price disclaimer, IG link line, FB link line
    "hinglish": ("Price roz badalta hai — Amazon par check karein.", "Link bio mein 🔗", "Yahan dekhein: {url}"),
    "hi": ("कीमत रोज़ बदलती है — Amazon पर देखें।", "लिंक बायो में 🔗", "यहाँ देखें: {url}"),
    "en": ("Price changes daily — check on Amazon.", "Link in bio 🔗", "See it here: {url}"),
}


def regional_groups(products, day):
    """{category_id: (products, festival_name)} for categories with real products, plus unavailable reasons."""
    groups, unavailable = {}, {}
    for cid, rule in REGIONAL_CATS.items():
        if "types" in rule:
            items = [p for p in products if _ptype(p) in rule["types"]]
        else:
            items = [p for p in products if p.get("category") in rule["categories"]]
        if items:
            groups[cid] = (items, None)
        else:
            unavailable[cid] = "no verified products in this category"
    under = [p for p in products if (verified_price(p) or 10 ** 9) <= 299]
    if under:
        groups["under-299"] = (under, None)
    else:
        unavailable["under-299"] = "no product has an authorized verified price ≤ ₹299 (Amazon prices need PA-API/Creators API)"
    drops = gs.load_json(gs.DATA / "price-drops.json", {})
    dropped = [p for p in products if p.get("asin") in drops and p.get("price_source") in ("pa-api", "creators-api")]
    if dropped:
        groups["price-drops"] = (dropped, None)
    else:
        unavailable["price-drops"] = "no verified price drops (PA-API/network data only)"
    try:
        import campaigns
        for occ in campaigns.upcoming_categories(21, on=day):
            items = [p for p in products if p.get("category") in occ.get("categories", [])]
            if len(items) >= 2 and not occ.get("season"):
                groups["festival"] = (items, occ["name"])
                break
    except Exception:
        pass
    if "festival" not in groups:
        unavailable["festival"] = "no festival with matching products in the next 21 days"
    return groups, unavailable


def _ptype(p):
    try:
        import product_images as pi
        return pi.product_type(p)
    except Exception:
        return ""


def regional_caption(lang, cat, items, festival, platform, url):
    if lang in BASE_LINES:
        hook = HOOKS[lang].get(cat, HOOKS[lang]["gifts"]).format(festival=festival or "")
        disclaimer, ig_link, fb_link = BASE_LINES[lang]
    else:
        hook, disclaimer, ig_link, fb_link = EXTRA_LINES[lang]
    lines = [hook]
    if len(items) == 1:
        p = items[0]
        lines += [short(p["title"], 70), (p.get("blurb") or "").strip()]
    else:
        lines += [f"• {short(p['title'], 50)}" for p in items[:5]]
    prices = [verified_price(p) for p in items]
    lines.append(f"₹{prices[0]:,} (price when checked)" if len(items) == 1 and prices[0] else disclaimer)
    lines.append(ig_link if platform == "instagram" else fb_link.format(url=url))
    lines += [DISCLOSURE, " ".join(tags_for(items[0]))]
    return "\n".join(x for x in lines if x)[:2200]


def recent_regional_keys(day, days):
    used = set()
    for back in range(1, days + 1):
        cal = gs.load_json(gs.DATA / "regional" / f"calendar-{day - dt.timedelta(days=back)}.json", {})
        for e in cal.get("entries", []):
            used |= set(e.get("products", []))
    return used


def build_regional(day, products=None, config=None):
    config = config or gs.load_json(gs.DATA / "regional" / "clusters.json", {})
    products = products if products is not None else ordered_products(day)
    clusters = config.get("clusters") or [{"id": "all", "name": "All", "cities": [], "languages": ["hinglish", "hi", "en"]}]
    langcfg = config.get("languages", {})
    groups, unavailable = regional_groups(products, day)
    cats = sorted(groups)
    n = day.toordinal()
    cluster = clusters[n % len(clusters)]
    langs = list(langcfg.get("always", ["hinglish", "hi", "en"]))
    if langcfg.get("extra_enabled"):
        langs += [l for l in cluster.get("languages", []) if l in EXTRA_LINES and l not in langs]
    recent = recent_regional_keys(day, int(config.get("cooldown_days", 7)))
    entries, used_today = [], set()

    def pick(cat, k):
        items = [p for p in groups[cat][0] if gs.product_key(p) not in recent | used_today]
        items = items or [p for p in groups[cat][0] if gs.product_key(p) not in used_today]
        chosen = items[:k]
        used_today.update(gs.product_key(p) for p in chosen)
        return chosen

    def entry(slot, fmt, cat, items):
        camp = f"{cluster['id']}-{cat}-{day}"
        single = len(items) == 1
        page = landing(items[0]) if single else f"{gs.SITE_URL}/{gs.CATEGORY_PAGE.get(items[0]['category'], 'picks.html')}"
        vid, _ = video_ref(items[0])
        links = {pl: utm(page, pl, fmt, camp, gs.product_key(items[0])) for pl in ("instagram", "facebook")}
        caps = {l: {"instagram": regional_caption(l, cat, items, groups[cat][1], "instagram", links["instagram"]),
                    "facebook": regional_caption(l, cat, items, groups[cat][1], "facebook", links["facebook"]),
                    "needs_native_qa": l in EXTRA_LINES} for l in langs}
        return {"slot": slot, "format": fmt, "cluster": cluster["id"], "category": cat, "festival": groups[cat][1],
                "products": [gs.product_key(p) for p in items], "utm_campaign": camp, "links": links,
                "media": {"video": vid.get("file") if fmt == "reel" else None,
                          "images": [image_refs(p).get("pin") for p in items]},
                "captions": caps}

    if cats:
        reel_cat = cats[n % len(cats)]
        p = pick(reel_cat, 1)
        if p:
            entries.append(entry("primary", "reel", reel_cat, p))
            if not entries[-1]["media"]["video"]:
                entries[-1]["note"] = "branded Short not rendered yet (content_engine --render)"
        car_cat = cats[(n + 1) % len(cats)]
        items = pick(car_cat, 5)
        if len(items) >= 3:
            entries.append(entry("secondary", "carousel", car_cat, items))
        elif items:
            entries.append(entry("secondary", "image", car_cat, items[:1]))
        if entries:
            story = dict(entries[0], slot="story", format="story")
            story["note"] = "Instagram Stories via API: business accounts only; FB Page stories not automated"
            story["media"] = {"video": entries[0]["media"]["video"], "images": entries[0]["media"]["images"][:1]}
            story["captions"] = {l: {"instagram": "", "facebook": "", "needs_native_qa": False} for l in langs}
            entries.append(story)
    cal = {"date": str(day), "label": config.get("label", "test markets"), "cluster": cluster["id"],
           "languages": langs, "entries": entries, "unavailable": unavailable,
           "geo_note": "Organic posts cannot be guaranteed to reach a city. FB Page posts can set targeting.geo_locations "
                       "(hard visibility limit, not reach); Instagram has no organic geo targeting."}
    gs.save_json(gs.DATA / "regional" / f"calendar-{day}.json", cal)
    ads = {"status": "DRAFT_ONLY", "note": "No ads API is called. Budget empty until the owner approves a budget.",
           "drafts": [{"cluster": c["id"], "objective": (config.get("ads") or {}).get("objective", "OUTCOME_TRAFFIC"),
                       "locations": [{"city": city, "radius_km": (config.get("ads") or {}).get("radius_km", 25)}
                                     for city in c.get("cities", [])],
                       "needs_cities": not c.get("cities"), "budget_inr": None,
                       "creative": next((e["slot"] for e in entries if e["cluster"] == c["id"]), None),
                       "status": "DRAFT_ONLY"} for c in clusters]}
    gs.save_json(gs.DATA / "regional" / f"ads-drafts-{day}.json", ads)
    return cal


# ------------------------------------------------------------------ main

def ordered_products(day):
    products = gs.load_json(gs.DATA / "products.json", [])
    ok, _ = gs.eligible_products(products)
    pool = gs.load_json(gs.DATA / "pool" / f"{day}.json", {}).get("items", [])
    rank = {i.get("key"): n for n, i in enumerate(pool)}
    return sorted(ok, key=lambda p: rank.get(gs.product_key(p), 10_000))


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--date")
    ap.add_argument("--limit", type=int, default=10)
    ap.add_argument("--render", action="store_true", help="render missing branded Shorts (FFmpeg)")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--regional", action="store_true", help="also write data/regional/calendar-<date>.json")
    a = ap.parse_args(argv)
    day = dt.date.fromisoformat(a.date) if a.date else dt.date.today()
    products = ordered_products(day)
    picked = products[: a.limit]
    out_dir = gs.DATA / "content" / str(day)
    made, blocked = [], []
    for p in picked:
        if a.render and not a.dry_run:
            try:
                import auto_video_shorts as v
                v.main(["--mode", "branded", "--limit", "1", "--product-id", gs.product_key(p)])
            except Exception as e:
                gs.log(NAME, f"{gs.product_key(p)}: render failed: {e}")
        b = bundle(p, day)
        problems = check_bundle(b)
        b["checks"] = {"ok": not problems, "problems": problems}
        (blocked if problems else made).append(b["key"])
        if not a.dry_run:
            gs.save_json(out_dir / f"{b['key']}.json", b)
    cols = collections(products, day)
    if not a.dry_run:
        gs.save_json(out_dir / "collections.json", cols)
        gs.save_json(out_dir / "index.json", {"date": str(day), "bundles": made, "blocked": blocked,
                                              "collections": len(cols)})
    gs.log(NAME, f"{'DRY RUN: ' if a.dry_run else ''}{len(made)} bundles OK, {len(blocked)} blocked, "
                 f"{len(cols)} collections -> data/content/{day}/")
    if a.regional and not a.dry_run:
        cal = build_regional(day, products)
        gs.log(NAME, f"regional: cluster {cal['cluster']}, {len(cal['entries'])} entries, "
                     f"unavailable: {', '.join(cal['unavailable']) or 'none'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
