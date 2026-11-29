#!/usr/bin/env python3
"""Local product image library: images we are allowed to STORE, with full provenance. Used by product_images.resolve.

What may be stored (and therefore lives here):
  owner        the owner's own photo of the exact product: drop it in deals-site/assets/products/owner/<ASIN>.jpg|png|webp
               (or `python3 scripts/video_assets.py add <ASIN> photo.jpg`, which also feeds videos) -> exact, verified
  openverse    a licensed REPRESENTATIVE photo ("similar item"), found automatically through the official Openverse API:
               only CC0 / Public Domain Mark / CC BY (commercial use + modification allowed); never NC, ND or BY-SA,
               never Amazon or affiliate-network hosts, never mature. Relevance uses the same strict rules as the video
               pipeline (video_render.relevance: product word in title AND tags, plus a product-scale form word for deity /
               animal products, temples and monuments rejected). Stored resized (max 800 px) as
               deals-site/assets/products/openverse/<ASIN>-<sha8>.jpg and ALWAYS shown labelled "Similar item" with the
               CC attribution (detail page caption + /image-credits.html).
What is never stored: Amazon images (Associates/Creators API content may only be shown from Amazon's URLs and refreshed
within 24 h: scripts/amazon_creators.py), brand images without written permission, anything with unclear rights.

Metadata per ASIN in data/image-library.json: product id, path, source, merchant, affiliate network, license / permission,
acquired_at, validated_at, sha256, store_local, expires_at (null: CC licences do not expire), exact, attribution.
Negative results are remembered for RETRY_DAYS so the same search is not repeated every day.

Run:  python3 scripts/image_library.py acquire [--limit 15]     # bounded, rate-limited; part of the morning run
      python3 scripts/image_library.py validate                  # files exist, checksums match, sizes OK
"""
import argparse
import datetime as dt
import hashlib
import shutil
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gs_common as gs  # noqa: E402

ROOT = gs.ROOT
SITE = ROOT / "deals-site"
LIB_DIR = SITE / "assets" / "products"
DB = gs.DATA / "image-library.json"
OWNER_DIR = LIB_DIR / "owner"
OWNER_EXT = (".jpg", ".jpeg", ".png", ".webp")
RETRY_DAYS = 14
MAX_SIDE = 800
MIN_SHORT, MIN_LONG = 400, 500  # site cards are ~400 px wide; videos use stricter minimums
PAUSE_S = 1.5                    # between Openverse searches (anonymous API rate limits)


def now():
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat()


def load():
    d = gs.load_json(DB, {})
    return d if isinstance(d, dict) else {}


def save(db):
    db["_about"] = ("Locally stored product images we may store (owner photos; CC0/PDM/CC BY representative photos from "
                    "Openverse). No Amazon images. See scripts/image_library.py.")
    gs.save_json(DB, db)


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def network_of(p):
    store = p.get("store", "amazon")
    return {"amazon": "amazon_associates", "wishlink": "wishlink", "earnkaro": "earnkaro", "cuelinks": "cuelinks"}.get(store, store)


# ------------------------------------------------------------------ owner photos (exact)

def owner_photo(key):
    """Path of the owner's own photo for this ASIN, or None. Also accepts video_assets' data/media/owner/<ASIN>/ images."""
    for ext in OWNER_EXT:
        f = OWNER_DIR / f"{key}{ext}"
        if f.is_file():
            return f
    media = gs.DATA / "media" / "owner" / str(key)
    if media.is_dir():
        for f in sorted(media.iterdir()):
            if f.suffix.lower() in OWNER_EXT and f.is_file():
                return f
    return None


def publish_owner(p, db, site=SITE):
    """Copy an owner photo (from data/media/owner/<ASIN>/ if needed) into the site, resized; record it. Returns entry."""
    key = gs.product_key(p)
    src = owner_photo(key)
    if not src:
        return None
    digest = sha256(src)
    old = db.get(key) or {}
    if old.get("source") == "owner" and old.get("source_sha256") == digest and (site / old.get("path", "").lstrip("/")).is_file():
        return old
    out = _store(src, site, "owner", key)
    if not out:
        return None
    rel, h = out
    entry = {"asin": key, "path": rel, "source": "owner", "exact": True, "merchant": p.get("store", "amazon"),
             "network": network_of(p), "license": "owner's own photo", "permission": "owner", "store_local": True,
             "acquired_at": now(), "validated_at": now(), "sha256": h, "source_sha256": digest, "expires_at": None,
             "attribution": ""}
    db[key] = entry
    return entry


# ------------------------------------------------------------------ representative photos (Openverse, licensed)

def _store(src, site, sub, key):
    """Resize to MAX_SIDE, save JPEG as <key>-<sha8>.jpg (immutable cache-friendly name). (site path, sha256) or None."""
    try:
        from PIL import Image
    except ImportError:
        return None
    folder = Path(site) / "assets" / "products" / sub
    folder.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td) / "x.jpg"
        try:
            with Image.open(src) as im:
                im = im.convert("RGB")
                im.thumbnail((MAX_SIDE, MAX_SIDE))
                if min(im.size) < 200:
                    return None
                im.save(tmp, "JPEG", quality=82, optimize=True, progressive=True)
        except Exception:  # noqa: BLE001 - corrupt/unsupported image
            return None
        h = sha256(tmp)
        dest = folder / f"{key}-{h[:8]}.jpg"
        for old in folder.glob(f"{key}-*.jpg"):
            if old != dest:
                old.unlink()
        shutil.copyfile(tmp, dest)
    return "/" + str(dest.relative_to(site)), h


def _words(text):
    import re
    return [w[:-1] if len(w) > 3 and w.endswith("s") else w for w in re.findall(r"[a-z0-9]+", (text or "").lower())]


def phrase_in(title, phrase):
    """The whole product phrase appears in the title, in order ("mixer grinder" in "...Mixer Grinder 750W"; also
    "smart watch" == "smartwatch"); singular/plural ignored. A part ("mixer" of "cement mixer") is not enough."""
    t, ph = _words(title), _words(phrase)
    if not ph:
        return False
    if any(t[i:i + len(ph)] == ph for i in range(len(t) - len(ph) + 1)):
        return True
    joined = "".join(ph)
    return any("".join(t[i:i + n]) == joined for n in (1, 2, 3) for i in range(len(t) - n + 1))


def strict_title_match(r, f):
    """Website rule on top of the video relevance rules: the photo's title must name the product type itself
    (TYPES query or English noun), so a 'cement mixer' never stands in for a 'mixer grinder'."""
    title = r.get("title") or ""
    return phrase_in(title, f.get("query", "")) or phrase_in(title, f.get("noun_en", ""))


# Brand / logo words: a similar-item photo must not show ANOTHER brand's product (a Samsung watch for a Noise watch) or an
# unrelated logo (a Bitcoin keychain for a Mahadev keychain). Our catalogue brands come from data/brands.json.
OTHER_BRANDS = {"pebble", "westclox", "unix", "samsung", "apple", "iphone", "google", "pixel", "sony", "lg", "panasonic", "general electric", "ge",
                "sunbeam", "chilewich", "ikea", "bosch", "kenwood", "breville", "dyson", "fitbit", "garmin", "huawei",
                "oneplus", "realme", "oppo", "vivo", "nokia", "motorola", "lenovo", "dell", "hp", "asus", "acer",
                "logitech", "microsoft", "amazon", "alexa", "echo", "bitcoin", "crypto", "ethereum", "starbucks",
                "coca", "pepsi", "nike", "adidas", "puma", "disney", "marvel", "pokemon", "lego", "hello kitty"}


def other_brand(title, product_title):
    """A brand/logo word in the photo title that the product's own title doesn't contain, else ''."""
    import re
    known = {b.lower() for b in (gs.load_json(gs.DATA / "brands.json", {}) or {}).get("known", [])}
    t, mine = " " + " ".join(_words(title)) + " ", " " + " ".join(_words(product_title)) + " "
    for b in sorted(OTHER_BRANDS | known, key=len, reverse=True):
        w = " " + " ".join(_words(b)) + " "
        if w.strip() and w in t and w not in mine:
            return b
    return ""


def find_representative(p, search=None, opener=None, used=None):
    """First Openverse result that passes license + safety + resolution + relevance checks: (result, problems)."""
    import video_render as vr
    import video_script as vs
    f = vs.facts(p)
    if not f:
        return None, ["no product type for a similar-image search"]
    search = search or vr.openverse_search
    try:
        results = search(f["query"], opener)
    except Exception as e:  # noqa: BLE001
        return None, [f"openverse search failed: {str(e)[:120]}"]
    problems, reuse = [], None
    used = used or {}
    rejected = (gs.load_json(gs.DATA / "image-rejects.json", {}) or {}).get("rejected", {})
    for r in results:
        rid = r.get("id")
        if str(rid) in rejected:
            problems.append(f"{rid}: rejected earlier ({rejected[str(rid)].get('reason', 'audit')})")
            continue
        ok, lic = vr.license_ok(r)
        if not ok:
            problems.append(f"{rid}: license {lic or '?'} not allowed")
            continue
        if r.get("mature") or vr.banned_url(r.get("url")):
            problems.append(f"{rid}: mature or host not allowed")
            continue
        w, h = r.get("width") or 0, r.get("height") or 0
        if w and h and (min(w, h) < MIN_SHORT or max(w, h) < MIN_LONG):
            problems.append(f"{rid}: {w}x{h} too small")
            continue
        confident, why = vr.relevance(r, f)
        if not confident:
            problems.append(f"{rid}: not relevant ({why})")
            continue
        if not strict_title_match(r, f):
            problems.append(f"{rid}: title does not name the product type ({f.get('query')})")
            continue
        brand = other_brand(r.get("title"), p.get("title"))
        if brand:
            problems.append(f"{rid}: shows another brand/logo ({brand})")
            continue
        cand = {**r, "_relevance": why, "_query": f["query"]}
        if rid in used and used[rid] != gs.product_key(p):
            reuse = reuse or cand  # already shown for another product: keep looking for a different photo
            continue
        return cand, problems
    if reuse:
        return reuse, problems + ["reusing a photo already shown for a similar product (no other licensed match)"]
    return None, problems or ["no results"]


def acquire_one(p, db, site=SITE, search=None, opener=None, download=None):
    """Find, download, validate, resize and record a representative photo for p. Returns (entry or None, reason)."""
    import video_render as vr
    key = gs.product_key(p)
    used = {e.get("openverse_id"): k for k, e in db.items() if isinstance(e, dict) and e.get("openverse_id") and k != key}
    r, problems = find_representative(p, search, opener, used)
    if not r:
        db[key] = {"asin": key, "status": "none", "checked_at": now(), "reasons": problems[-5:]}
        return None, "; ".join(problems[-2:])
    with tempfile.TemporaryDirectory() as td:
        raw = Path(td) / "raw"
        try:
            (download or vr.download)(r["url"], raw, opener)
        except Exception as e:  # noqa: BLE001
            db[key] = {"asin": key, "status": "none", "checked_at": now(), "reasons": [f"download failed: {str(e)[:100]}"]}
            return None, "download failed"
        bad = vr.validate_image(raw, MIN_SHORT, MIN_LONG)
        if bad:
            db[key] = {"asin": key, "status": "none", "checked_at": now(), "reasons": [bad]}
            return None, bad
        out = _store(raw, site, "openverse", key)
    if not out:
        db[key] = {"asin": key, "status": "none", "checked_at": now(), "reasons": ["could not store image"]}
        return None, "could not store image"
    rel, h = out
    lic = (r.get("license") or "").lower()
    entry = {"asin": key, "path": rel, "source": "openverse", "exact": False, "merchant": p.get("store", "amazon"),
             "network": network_of(p), "license": lic, "license_version": r.get("license_version"),
             "license_url": r.get("license_url"), "permission": "CC licence allows commercial use and modification",
             "store_local": True, "acquired_at": now(), "validated_at": now(), "sha256": h, "expires_at": None,
             "openverse_id": r.get("id"), "title": r.get("title"), "creator": r.get("creator"),
             "creator_url": r.get("creator_url"), "foreign_landing_url": r.get("foreign_landing_url"),
             "provider": r.get("source"), "attribution": vr.attribution(r) + " (resized)",
             "relevance": r.get("_relevance"), "query": r.get("_query")}
    db[key] = entry
    return entry, "ok"


def needs_search(entry, today=None):
    if not entry:
        return True
    if entry.get("source") in ("owner", "openverse"):
        return False
    when = str(entry.get("checked_at") or "")[:10]
    try:
        age = ((today or dt.date.today()) - dt.date.fromisoformat(when)).days
    except ValueError:
        return True
    return age >= RETRY_DAYS


def acquire(products, limit=15, site=SITE, search=None, opener=None, download=None, sleep=time.sleep, has_exact=None):
    """Owner photos for everyone; representative photos for up to `limit` products without an exact image.
    One failure never stops the rest. Returns a summary dict."""
    db = load()
    stats = {"owner": 0, "acquired": 0, "none": 0, "skipped_recent": 0, "errors": []}
    try:
        import PIL  # noqa: F401 - resizing needs Pillow; without it nothing is searched (and nothing marked "none")
    except ImportError:
        stats["errors"].append("Pillow not installed: image library skipped")
        return stats
    tried = 0
    for p in products:
        key = gs.product_key(p)
        try:
            if publish_owner(p, db, site):
                stats["owner"] += 1
                continue
            if has_exact and has_exact(p):
                continue
            if not needs_search(db.get(key)):
                stats["skipped_recent"] += 1
                continue
            if tried >= limit:
                continue
            if tried:
                sleep(PAUSE_S)
            tried += 1
            entry, why = acquire_one(p, db, site, search, opener, download)
            stats["acquired" if entry else "none"] += 1
        except Exception as e:  # noqa: BLE001
            stats["errors"].append(f"{key}: {str(e)[:120]}")
    save(db)
    return stats


def entry_for(key, site=SITE):
    """Valid stored entry for this ASIN (file present, checksum matches) or None."""
    e = load().get(key)
    if not e or e.get("source") not in ("owner", "openverse"):
        return None
    f = site / e["path"].lstrip("/")
    if not f.is_file() or sha256(f) != e.get("sha256"):
        return None
    if e["source"] == "openverse" and e.get("license") not in ("cc0", "pdm", "by"):
        return None
    return e


def validate(site=SITE):
    """Problems in the stored library: missing files, checksum mismatches, licences, duplicates."""
    db, problems, seen = load(), [], {}
    for k, e in db.items():
        if not isinstance(e, dict) or e.get("source") not in ("owner", "openverse"):
            continue
        f = site / e["path"].lstrip("/")
        if not f.is_file():
            problems.append(f"{k}: file missing {e['path']}")
            continue
        if sha256(f) != e.get("sha256"):
            problems.append(f"{k}: checksum mismatch")
        if e["source"] == "openverse" and e.get("license") not in ("cc0", "pdm", "by"):
            problems.append(f"{k}: licence {e.get('license')} not allowed")
        if e.get("sha256") in seen:
            problems.append(f"{k}: same image as {seen[e['sha256']]}")
        seen.setdefault(e.get("sha256"), k)
    return problems


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["acquire", "validate"])
    ap.add_argument("--limit", type=int, default=15)
    a = ap.parse_args(argv)
    if a.cmd == "validate":
        probs = validate()
        print("image library:", "OK" if not probs else f"{len(probs)} problem(s)")
        for x in probs:
            print(" -", x)
        return 0
    products, _ = gs.eligible_products(gs.load_json(gs.DATA / "products.json", []))
    import product_images as pi
    s = acquire(products, a.limit, has_exact=lambda p: pi.has_exact_photo(p))
    print(f"image library: {s['owner']} owner photos, {s['acquired']} new representative photos, {s['none']} without a "
          f"suitable licensed image, {s['skipped_recent']} checked recently, {len(s['errors'])} errors")
    for x in s["errors"][:10]:
        print(" -", x)
    return 0


if __name__ == "__main__":
    sys.exit(main())
