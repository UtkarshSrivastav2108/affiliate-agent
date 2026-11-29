#!/usr/bin/env python3
"""Local product image library: images we are allowed to STORE, with full provenance. Used by product_images.resolve.

What may be stored (and therefore lives here):
  owner        the owner's own photo of the exact product: owner-photos/<ASIN>.jpg + `image_library.py owner-import`
               (or owner-add <ASIN> <file>, or `video_assets.py add <ASIN> photo.jpg`): checked, upright, metadata/GPS
               removed, website + video copies -> exact, verified (see "owner photos" section below)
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
# Workflow (no JSON editing): put photos named by ASIN in owner-photos/ (repo root; B0XXXXXXXX.jpg, any case,
# extra shots as B0XXXXXXXX-2.jpg), then `python3 scripts/image_library.py owner-import` (also runs in the morning
# images step). Each photo is checked (known ASIN, real image, >= OWNER_MIN_SHORT px, not blank), rotated upright
# (EXIF orientation), stripped of ALL metadata (EXIF/GPS location), resized and saved as
#   deals-site/assets/products/owner/<ASIN>-<sha8>.jpg   (website, max 800 px)
#   data/media/owner/<ASIN>/photo-<sha8>.jpg            (videos, max 1600 px; video_render.owner_visual)
# The product's "Similar item" photo is removed, the original moves to owner-photos/processed/. Report:
# reports/owner-photos.md. Phone photos carry GPS data: originals are never published, only the clean copies.
INBOX = ROOT / "owner-photos"
OWNER_MIN_SHORT = 500
VIDEO_MAX_SIDE = 1600
ASIN_FILE = __import__("re").compile(r"^(B0[A-Z0-9]{8})(?:[-_ ]\d{1,2})?$", __import__("re").I)  # B0..., B0...-2


def _clean_image(src, max_side):
    """Open, fix orientation, drop metadata, RGB, resize. PIL Image or raises ValueError(reason)."""
    from PIL import Image, ImageOps, UnidentifiedImageError
    try:
        with Image.open(src) as im:
            im.load()
            im = ImageOps.exif_transpose(im)
            im = im.convert("RGB")
    except (UnidentifiedImageError, OSError) as e:
        raise ValueError(f"not a readable image ({str(e)[:60]})")
    if min(im.size) < OWNER_MIN_SHORT:
        raise ValueError(f"too small ({im.size[0]}x{im.size[1]}; need at least {OWNER_MIN_SHORT} px on the short side)")
    small = im.resize((32, 32))
    px = list(small.getdata())
    lum = [0.299 * r + 0.587 * g + 0.114 * b for r, g, b in px]
    mean = sum(lum) / len(lum)
    if (sum((x - mean) ** 2 for x in lum) / len(lum)) ** 0.5 < 4:
        raise ValueError("image is blank or nearly one colour")
    im.thumbnail((max_side, max_side))
    clean = Image.new("RGB", im.size)
    clean.putdata(list(im.getdata()))  # fresh image: no EXIF, ICC or other metadata carried over
    return clean


def _save_jpeg(im, folder, stem):
    import tempfile as _t
    folder.mkdir(parents=True, exist_ok=True)
    with _t.TemporaryDirectory() as td:
        tmp = Path(td) / "x.jpg"
        im.save(tmp, "JPEG", quality=84, optimize=True, progressive=True)
        h = sha256(tmp)
        dest = folder / f"{stem}-{h[:8]}.jpg"
        shutil.copyfile(tmp, dest)
    return dest, h


def owner_entry(key, db=None):
    e = (db if db is not None else load()).get(key)
    return e if isinstance(e, dict) and e.get("source") == "owner" else None


def import_owner_photo(p, src, db, site=SITE, media_dir=None):
    """Validate + clean one owner photo for product p. Returns (entry, None) or (None, reason). Never raises."""
    key = gs.product_key(p)
    digest = sha256(src)
    old = owner_entry(key, db)
    if old and old.get("source_sha256") == digest and (site / old["path"].lstrip("/")).is_file():
        return old, None  # same photo already imported
    try:
        web = _clean_image(src, MAX_SIDE)
        vid = _clean_image(src, VIDEO_MAX_SIDE)
    except ValueError as e:
        return None, str(e)
    except ImportError:
        return None, "Pillow not installed"
    folder = site / "assets" / "products" / "owner"
    for f in folder.glob(f"{key}-*.jpg"):
        f.unlink()
    dest, h = _save_jpeg(web, folder, key)
    vdir = Path(media_dir or (gs.DATA / "media" / "owner")) / key
    for f in vdir.glob("photo-*.jpg") if vdir.is_dir() else []:
        f.unlink()
    vdest, _ = _save_jpeg(vid, vdir, "photo")
    prev = db.get(key) if isinstance(db.get(key), dict) else {}
    if prev.get("source") == "openverse" and prev.get("path"):  # the exact photo replaces the similar-item photo
        f = site / prev["path"].lstrip("/")
        if f.is_file():
            f.unlink()
    entry = {"asin": key, "path": "/" + str(dest.relative_to(site)), "video_path": str(vdest.relative_to(gs.ROOT))
             if str(vdest).startswith(str(gs.ROOT)) else str(vdest), "source": "owner", "exact": True,
             "merchant": p.get("store", "amazon"), "network": network_of(p), "license": "owner's own photo",
             "permission": "owner", "store_local": True, "metadata_stripped": True, "width": web.size[0],
             "height": web.size[1], "acquired_at": now(), "validated_at": now(), "sha256": h,
             "source_sha256": digest, "expires_at": None, "attribution": ""}
    db[key] = entry
    return entry, None


def inbox_files(inbox=None):
    inbox = Path(inbox or INBOX)
    if not inbox.is_dir():
        return []
    return sorted(f for f in inbox.iterdir() if f.is_file() and not f.name.startswith(".") and f.name.lower() != "readme.md")


def legacy_drops(site=SITE):
    """Originals dropped straight into deals-site/assets/products/owner/<ASIN>.jpg (older instructions): processed
    like the inbox, then moved out of the website folder so the uncleaned original is never deployed."""
    d = Path(site) / "assets" / "products" / "owner"
    if not d.is_dir():
        return []
    return sorted(f for f in d.iterdir() if f.is_file() and f.suffix.lower() in OWNER_EXT and ASIN_FILE.match(f.stem))


def import_owner_photos(products, inbox=None, site=SITE, media_dir=None, move=True):
    """Process every photo in the inbox (and legacy drops). Returns {"imported": [...], "skipped": [(file, reason)]}."""
    inbox = Path(inbox or INBOX)
    by_key = {str(gs.product_key(p)).upper(): p for p in products}
    db, out = load(), {"imported": [], "skipped": []}
    seen = set()
    for f in inbox_files(inbox) + legacy_drops(site):
        m = ASIN_FILE.match(f.stem)
        if not m:
            out["skipped"].append((f.name, "file name is not an ASIN (B0XXXXXXXX.jpg)"))
            continue
        key = m.group(1).upper()
        p = by_key.get(key)
        if not p:
            out["skipped"].append((f.name, f"{key} is not a product on the site"))
            continue
        if f.suffix.lower() not in OWNER_EXT:
            out["skipped"].append((f.name, "use .jpg, .png or .webp (iPhone HEIC: export as JPG)"))
            continue
        if key in seen:
            out["skipped"].append((f.name, "extra shot kept for later; the first photo is used"))
            continue
        entry, why = import_owner_photo(p, f, db, site, media_dir)
        if not entry:
            out["skipped"].append((f.name, why))
            continue
        seen.add(key)
        out["imported"].append(key)
        if move and f.exists():
            done = inbox / "processed"
            done.mkdir(parents=True, exist_ok=True)
            shutil.move(str(f), str(done / f.name))
    save(db)
    _owner_report(out)
    return out


def _owner_report(out):
    lines = [f"# Owner photos ({dt.date.today()})", "",
             f"- Imported (exact product photos, metadata removed): {len(out['imported'])}",
             f"- Not imported: {len(out['skipped'])}", ""]
    lines += [f"- {k}: imported" for k in out["imported"]]
    lines += [f"- {n}: {why}" for n, why in out["skipped"]]
    lines += ["", "How: put photos named by ASIN (B0XXXXXXXX.jpg) in owner-photos/ and run "
              "`python3 scripts/image_library.py owner-import` (also automatic in the morning run)."]
    f = ROOT / "reports" / "owner-photos.md"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text("\n".join(lines) + "\n")


def owner_photo(key):
    """Kept for callers that only need the processed path: the website copy of an imported owner photo, or None."""
    e = owner_entry(key)
    if e:
        f = SITE / e["path"].lstrip("/")
        return f if f.is_file() else None
    return None


def publish_owner(p, db, site=SITE):
    """Owner photo already imported for p (entry) or None. Importing happens in import_owner_photos()."""
    e = owner_entry(gs.product_key(p), db)
    return e if e and (site / e["path"].lstrip("/")).is_file() else None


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
    if inbox_files() or legacy_drops(site):
        import_owner_photos(products, site=site)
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
            problems.append(f"note: {k} shares its similar-item photo with {seen[e['sha256']]} (allowed when no other licensed match)")
        seen.setdefault(e.get("sha256"), k)
    return problems


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["acquire", "validate", "owner-import", "owner-add", "owner-status"])
    ap.add_argument("args", nargs="*", help="owner-add: <ASIN> <photo file>")
    ap.add_argument("--limit", type=int, default=15)
    a = ap.parse_args(argv)
    if a.cmd in ("owner-import", "owner-add", "owner-status"):
        products = gs.load_json(gs.DATA / "products.json", [])
        if a.cmd == "owner-status":
            db = load()
            have = sorted(k for k, v in db.items() if isinstance(v, dict) and v.get("source") == "owner")
            print(f"owner photos: {len(have)} of {len(products)} products" + (f" ({', '.join(have)})" if have else ""))
            print(f"inbox: {len(inbox_files())} file(s) waiting in {INBOX.relative_to(ROOT)}/")
            return 0
        if a.cmd == "owner-add":
            if len(a.args) != 2:
                print("usage: python3 scripts/image_library.py owner-add <ASIN> <photo.jpg>")
                return 2
            asin, src = a.args[0].upper(), Path(a.args[1]).expanduser()
            if not src.is_file():
                print(f"file not found: {src}")
                return 1
            INBOX.mkdir(exist_ok=True)
            shutil.copyfile(src, INBOX / f"{asin}{src.suffix.lower()}")
        out = import_owner_photos(products)
        print(f"owner photos: {len(out['imported'])} imported, {len(out['skipped'])} not imported (reports/owner-photos.md)")
        for n, why in out["skipped"]:
            print(f" - {n}: {why}")
        return 0 if not (a.cmd == "owner-add" and not out["imported"]) else 1
    if a.cmd == "validate":
        probs = validate()
        real = [x for x in probs if not x.startswith("note:")]
        print("image library:", "OK" if not real else f"{len(real)} problem(s)",
              f"({len(probs) - len(real)} note(s))" if len(probs) > len(real) else "")
        for x in probs:
            print(" -", x)
        return 1 if real else 0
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
