#!/usr/bin/env python3
"""Ingest the owner's homepage images into the site (originals are never modified).

Put images in ~/Downloads/gsd-banners/ (JPG/PNG/WebP), named:
  hero-desktop     2400x1000 (12:5)  subject on the right, calm left 40% for text
  hero-mobile      1080x1350 (4:5)   subject at the top, calm bottom (optional; desktop crop used otherwise)
  cat-devotional, cat-home-decor, cat-kitchen, cat-electronics, cat-grooming, cat-car, cat-fashion, cat-gifts
                   1200x900 (4:3) each
  seasonal-<name>  2400x600 (4:1), e.g. seasonal-december.jpg (newest one is shown under the hero)
  og-default       1200x630 (1.91:1) social share image (optional; a brand card is generated otherwise)
Optional ~/Downloads/gsd-banners/alt.json: {"hero-desktop": "alt text", "seasonal-december": {"alt": "...", "link": "/sale-x.html"}}

For each image: EXIF orientation applied then all metadata stripped, centre-cropped to the target ratio if it is
off by more than 3% (with a warning), resized to two widths (1x/2x) and saved as WebP + JPG with a content hash in the
filename (assets are cached for a year). Writes deals-site/assets/banners.json. Then run: python3 scripts/build_site.py

Usage: python3 scripts/ingest_banners.py [--src DIR] [--dry-run]
"""
import argparse
import datetime as dt
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SITE = ROOT / "deals-site"
SRC = Path.home() / "Downloads" / "gsd-banners"
# name -> (folder, target width, target height, output widths)
SPEC = {
    "hero-desktop": ("hero", 2400, 1000, [1200, 2400, 3200]),
    "hero-mobile": ("hero", 1080, 1350, [540, 720, 1080]),  # 720: 412px phones at DPR 1.75
    **{f"cat-{c}": ("categories", 1200, 900, [360, 600, 1200]) for c in
       ("devotional", "home-decor", "kitchen", "electronics", "grooming", "car", "fashion", "gifts")},
    "og-default": ("og", 1200, 630, [1200]),
}
SPEC["hero-desktop-alt"] = SPEC["hero-desktop"]
SPEC["hero-mobile-alt"] = SPEC["hero-mobile"]
SEASONAL = ("seasonal", 2400, 600, [1200, 2400])
# Hero desktop images are accepted as-is between these aspect ratios (owner art is often ~2.35-2.45:1).
HERO_RATIO = (1.7, 2.7)  # wide art kept as-is; CSS object-fit: cover anchored top-right does the rest
MOBILE_RIGHT_FRACTION = 0.58  # derived mobile hero: right part of the desktop image (subject side), full height
PREFERRED_FIRST = ["hero-desktop-alt2"]  # owner: cleanest empty left side -> shown first
CAT_RATIO = (1.25, 1.8)  # category images kept as-is in this aspect range (no crop)
# Interim low-res source (crops of a collage): ONLY category tiles are taken from it, and only when the root
# folder has no full-size file with the same name. Never upscaled.
INTERIM_DIR = "from-collage"
INTERIM_ALLOWED = ("cat-",)
DEFAULT_ALT = {"hero-desktop": "A warm, well-decorated Indian home", "hero-mobile": "A warm, well-decorated Indian home"}
EXTS = (".jpg", ".jpeg", ".png", ".webp")


def spec_for(stem):
    if stem in SPEC:
        return SPEC[stem]
    if stem.startswith("hero-desktop-"):  # any number of hero variants: hero-desktop-alt, -alt2, ...
        return SPEC["hero-desktop"]
    if stem.startswith("hero-mobile-"):
        return SPEC["hero-mobile"]
    if stem.startswith("seasonal-") and len(stem) > 9:
        return SEASONAL
    return None


def crop_to_ratio(im, tw, th, warn):
    w, h = im.size
    target, actual = tw / th, w / h
    if abs(actual - target) / target <= 0.03:
        return im
    warn(f"aspect {w}x{h} ({actual:.2f}) differs from {tw}x{th} ({target:.2f}); centre-cropping")
    if actual > target:
        nw = int(h * target)
        x = (w - nw) // 2
        return im.crop((x, 0, x + nw, h))
    nh = int(w / target)
    y = (h - nh) // 2
    return im.crop((0, y, w, y + nh))


def load_image(path):
    from PIL import Image, ImageOps
    with Image.open(path) as raw:
        return ImageOps.exif_transpose(raw).convert("RGB")  # apply orientation; drops EXIF/ICC/GPS metadata


def derive_mobile(desktop_im, fraction=MOBILE_RIGHT_FRACTION):
    """Mobile hero from the desktop image: the right (subject) part at full height. Shown ABOVE the text on phones."""
    w, h = desktop_im.size
    x = int(w * (1 - fraction))
    return desktop_im.crop((x, 0, w, h))


def process(path, dest_root=SITE, dry=False, log=print, image=None, stem=None, interim=False):
    from PIL import Image
    stem = (stem or path.stem).lower()
    spec = spec_for(stem)
    if not spec:
        log(f"skip {path.name}: unknown name (see docstring for allowed names)")
        return None
    folder, tw, th, widths = spec
    warns = []
    im = image if image is not None else load_image(path)
    hero_d, hero_m = stem.startswith("hero-desktop"), stem.startswith("hero-mobile")
    if hero_d:
        ratio = im.width / im.height
        if not HERO_RATIO[0] <= ratio <= HERO_RATIO[1]:
            im = crop_to_ratio(im, tw, th, warns.append)
        if im.width < 1600:
            warns.append(f"only {im.width}px wide; 1600px+ recommended for large screens")
    elif hero_m and (image is not None or 0.55 <= im.width / im.height <= 1.5):
        pass  # derived crop or owner portrait/square: keep the natural aspect (CSS anchors it to the top)
    if not (hero_d or hero_m) and image is None:  # trim 0.6% borders: removes thin gutter lines from collage crops
        bx, by = max(1, int(im.width * .006)), max(1, int(im.height * .006))
        im = im.crop((bx, by, im.width - bx, im.height - by))
    if hero_d or hero_m:
        pass
    elif stem.startswith("cat-") and CAT_RATIO[0] <= im.width / im.height <= CAT_RATIO[1]:
        if im.width < widths[-1] * 0.75:
            warns.append(f"only {im.width}px wide; recommended {tw}px" + (" (interim low-res source)" if interim else ""))
        tw, th = im.width, im.height  # tiles are shown 16:10 with object-fit: cover, so 5:4..16:9 is fine as-is
    else:
        if im.width < widths[-1] * 0.75:
            warns.append(f"only {im.width}px wide; recommended {tw}px (will look soft on large screens)")
        im = crop_to_ratio(im, tw, th, warns.append)
    if hero_d or hero_m:  # flexible aspect: record the real one
        tw, th = im.width, im.height
    digest = hashlib.sha1(im.tobytes()).hexdigest()[:8]
    out_dir = dest_root / "assets" / folder
    base = f"/assets/{folder}/{stem}-{digest}"
    made = []
    use_widths = sorted({w for w in widths if w <= im.width} | {min(widths[-1], im.width)})
    for w in use_widths:
        h = round(w * th / tw)
        r = im.resize((w, h), Image.LANCZOS)
        for ext, kw in (("webp", {"quality": 80, "method": 6}), ("jpg", {"quality": 82, "optimize": True, "progressive": True})):
            f = dest_root / f"{base.lstrip('/')}-{w}.{ext}"
            made.append(f)
            if not dry:
                out_dir.mkdir(parents=True, exist_ok=True)
                r.save(f, "WEBP" if ext == "webp" else "JPEG", **kw)
    for wmsg in warns:
        log(f"warn {path.name}: {wmsg}")
    w_max = use_widths[-1]
    entry = {"base": base, "widths": use_widths, "w": w_max, "h": round(w_max * th / tw), "source": path.name,
             "added": dt.datetime.now().isoformat(timespec="seconds")}
    if image is not None:
        entry["derived"] = True
    if interim:
        entry["interim"] = True  # replaced automatically when a full-size file appears in the root folder
    if stem == "og-default":
        entry = {"path": f"{base}-{use_widths[-1]}.jpg"}
    log(f"ok   {path.name} -> {len(made)} files ({', '.join(str(w) for w in use_widths)}px)")
    return stem, entry


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", default=str(SRC))
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--with-seasonal", action="store_true", help="also ingest seasonal-* strips (off until reviewed)")
    ap.add_argument("--interim", default=None, help=f"low-res source folder for category tiles only (default: <src>/{INTERIM_DIR})")
    a = ap.parse_args(argv)
    src = Path(a.src).expanduser()
    if not src.is_dir():
        print(f"No folder {src}. Create it and add images (see the names at the top of this script).")
        return 1
    alts = {}
    if (src / "alt.json").exists():
        try:
            alts = json.loads((src / "alt.json").read_text())
        except ValueError:
            print("warn alt.json is not valid JSON; ignoring")
    mf_path = SITE / "assets" / "banners.json"
    mf = json.loads(mf_path.read_text()) if mf_path.exists() else {}
    files = sorted(p for p in src.iterdir() if p.is_file() and p.suffix.lower() in EXTS)
    stems = {p.stem.lower() for p in files}
    interim_dir = Path(a.interim).expanduser() if a.interim else src / INTERIM_DIR
    interim = []
    if interim_dir.is_dir():
        for p in sorted(interim_dir.iterdir()):
            s = p.stem.lower()
            if p.is_file() and p.suffix.lower() in EXTS and s.startswith(INTERIM_ALLOWED) and s not in stems:
                interim.append(p)
            elif p.is_file() and p.suffix.lower() in EXTS and s not in stems and not s.startswith(INTERIM_ALLOWED):
                print(f"skip {interim_dir.name}/{p.name}: interim folder is used for category tiles only (too small for {s})")
        if interim:
            print(f"warn using {len(interim)} interim low-res category image(s) from {interim_dir}; full-size files in "
                  f"{src} with the same names will replace them on the next run")
    if not files and not interim:
        print(f"No images in {src}.")
        return 1
    seasonal = {s["name"]: s for s in mf.get("seasonal", [])}
    results = []
    for p in interim:
        res = process(p, dry=a.dry_run, interim=True)
        if res:
            results.append(res)
    if not a.with_seasonal:
        skipped = [p.name for p in files if p.stem.lower().startswith("seasonal-")]
        files = [p for p in files if not p.stem.lower().startswith("seasonal-")]
        if skipped:
            print(f"skip {len(skipped)} seasonal strip(s) (use --with-seasonal after reviewing them)")
        mf.pop("seasonal", None)
        seasonal = {}
    for p in files:
        res = process(p, dry=a.dry_run)
        if not res:
            continue
        results.append(res)
        stem = res[0]
        if stem.startswith("hero-desktop"):  # derive the phone version when the owner gave none
            mstem = stem.replace("hero-desktop", "hero-mobile")
            if mstem not in stems and "hero-mobile" not in stems:  # owner's hero-mobile serves every variant
                mres = process(p, dry=a.dry_run, image=derive_mobile(load_image(p)), stem=mstem)
                if mres:
                    results.append(mres)
    for stem, entry in results:
        meta = alts.get(stem)
        alt = meta.get("alt") if isinstance(meta, dict) else meta
        if stem == "og-default":
            mf["og-default"] = entry["path"]
        elif stem.startswith("seasonal-"):
            entry.update(name=stem[9:], alt=alt or "", link=(meta or {}).get("link") if isinstance(meta, dict) else None)
            seasonal[stem[9:]] = entry
        else:
            entry["alt"] = alt if alt is not None else DEFAULT_ALT.get(stem, "") or (
                "A warm, well-decorated Indian home" if stem.startswith("hero-") else "")
            mf[stem] = entry
    if seasonal:
        mf["seasonal"] = list(seasonal.values())
    if "hero-mobile" in stems:  # owner portrait replaces all auto-derived phone crops
        for k in [k for k, v in mf.items() if k.startswith("hero-mobile-") and isinstance(v, dict) and v.get("derived")]:
            del mf[k]
    for k in [k for k in mf if k.startswith("hero-desktop") and k not in stems and isinstance(mf[k], dict)]:
        del mf[k]  # removed from the owner folder -> drop from the rotation
    # Hero rotation order (one per day, deterministic): an explicit "hero_order" in alt.json wins; otherwise the
    # owner's preferred first image, then the rest by name. Rotation starts from today's ingest date.
    heroes = sorted(k for k in mf if k.startswith("hero-desktop"))
    order = [h for h in alts.get("hero_order", []) if h in heroes] if isinstance(alts.get("hero_order"), list) else []
    preferred = [h for h in PREFERRED_FIRST if h in heroes and h not in order]
    mf["hero_order"] = order + preferred + [h for h in heroes if h not in order + preferred]
    if not mf.get("hero_anchor") or set(mf["hero_order"]) != set(mf.get("_hero_set", [])):
        mf["hero_anchor"] = dt.date.today().isoformat()
    mf["_hero_set"] = sorted(mf["hero_order"])
    if a.dry_run:
        print("DRY RUN: nothing written")
        return 0
    mf_path.parent.mkdir(parents=True, exist_ok=True)
    mf_path.write_text(json.dumps(mf, indent=1, ensure_ascii=False) + "\n")
    # remove superseded versions of re-ingested images (only files this script made: <name>-<hash8>-<w>.<ext>)
    refs = {mf["og-default"]} if mf.get("og-default") else set()
    for k, v in mf.items():
        for ent in (v if k == "seasonal" else [v]):
            if isinstance(ent, dict) and ent.get("base"):
                refs |= {f"{ent['base']}-{w}.{x}" for w in ent["widths"] for x in ("webp", "jpg")}
    for folder in ("hero", "categories", "seasonal", "og"):
        for f in (SITE / "assets" / folder).glob("*-????????-*.*") if (SITE / "assets" / folder).exists() else []:
            if "/assets/" + f.relative_to(SITE / "assets").as_posix() not in refs:
                f.unlink()
    print(f"wrote {mf_path.relative_to(ROOT)}. Now run: python3 scripts/build_site.py")
    return 0


if __name__ == "__main__":
    sys.exit(main())
