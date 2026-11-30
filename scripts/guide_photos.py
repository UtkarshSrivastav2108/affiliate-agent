#!/usr/bin/env python3
"""A real, openly licensed photo for each buying guide's Pinterest pin (pins without a photo get ~0 views).

Source: the official Openverse API (no key), only CC0 / Public Domain Mark / CC BY (commercial use + modification
allowed), never mature, never Amazon/marketplace hosts. The photo illustrates the guide's TOPIC (a Buddha statue, a
wall clock, Christmas decorations), never a specific product, so it cannot be mistaken for the item on sale. The title
must contain one of the topic words; images under 900 px wide are skipped. CC BY photos are credited in the pin
description and on /image-credits.html.

The photo is stored resized (max 1400 px) in data/guide-photos/ (not deployed; only the finished pin is), with full
provenance in data/seo/guide-photos.json. `reject` in that file lists Openverse ids a person or a check turned down;
`query` overrides the search words for a guide;
`text_only` lists guides whose pin stays without a photo. A miss is remembered for RETRY_DAYS.

  python3 scripts/guide_photos.py run [--limit 8]     # morning: find photos for guides that have none
  python3 scripts/guide_photos.py show                # list the chosen photos
"""
import argparse
import datetime as dt
import io
import json
import re
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

ROOT = Path(__file__).resolve().parent.parent
DB = ROOT / "data" / "seo" / "guide-photos.json"
DIR = ROOT / "data" / "guide-photos"
RETRY_DAYS = 7
MIN_W = 900
MAX_SIDE = 1400
PAUSE_S = 1.5
UA = "GoingSocialDeals/1.0 (guide pins; https://goingsocial-deals.netlify.app)"
BAD_HOSTS = ("amazon.", "media-amazon", "ssl-images-amazon", "flipkart", "meesho", "myntra", "earnkaro", "wishlink")

# per topic: (Openverse queries, words one of which the photo title must contain, what the photo must clearly show)
TOPICS = {
    "buddha": (["buddha statue", "buddha idol", "buddha sculpture", "meditating buddha"], ["buddha"], "a Buddha statue or idol"),
    "mixer-grinder": (["mixer grinder", "kitchen blender", "mixie", "food processor", "blender"], ["mixer", "grinder", "blender", "mixie", "processor"], "an electric mixer grinder or blender"),
    "kettle": (["electric kettle", "kettle", "tea kettle", "kettle boiling water"], ["kettle"], "an electric kettle"),
    "hair-dryer": (["hair dryer", "hairdryer", "blow dryer"], ["dryer", "hairdryer", "blow"], "a hair dryer"),
    "wall-clock": (["wall clock", "clock on wall"], ["clock"], "a wall clock"),
    "deewar-ghadi": (["wall clock", "clock on wall"], ["clock"], "a wall clock"),
    "housewarming": (["gift box", "wrapped gift"], ["gift", "present"], "a wrapped gift or gift box"),
    "moon-lamp": (["moon lamp", "lunar lamp", "moon light lamp", "night lamp"], ["moon", "lunar", "lamp"], "a moon-shaped lamp"),
    "fairy-lights": (["fairy lights", "string lights", "led string lights", "christmas lights window", "diwali lights"], ["lights", "fairy"], "decorative string or fairy lights"),
    "keychains": (["keychain", "key chain", "keyring"], ["keychain", "key chain", "keyring", "key ring", "keys"], "a keychain or keyring"),
    "keychain": (["keychain", "key chain", "keyring"], ["keychain", "key chain", "keyring", "key ring", "keys"], "a keychain or keyring"),
    "shiv": (["shiva statue", "shiva painting", "lord shiva", "shiva idol", "nataraja", "mahadev", "shiva temple sculpture"], ["shiva", "shiv", "mahadev", "nataraja", "nataraj"], "Lord Shiva (a statue, idol, painting or picture)"),
    "shiva": (["shiva statue", "shiva painting", "lord shiva", "shiva idol", "nataraja", "mahadev", "shiva temple sculpture"], ["shiva", "shiv", "mahadev", "nataraja", "nataraj"], "Lord Shiva (a statue, idol, painting or picture)"),
    "mahadev": (["shiva statue", "shiva painting", "lord shiva", "shiva idol", "nataraja", "mahadev", "shiva temple sculpture"], ["shiva", "shiv", "mahadev", "nataraja", "nataraj"], "Lord Shiva (a statue, idol, painting or picture)"),
    "car-dashboard": (["ganesha idol", "ganesha statue"], ["ganesha", "ganesh", "ganpati"], "a small Ganesha idol"),
    "christmas": (["christmas decorations", "christmas ornaments", "christmas tree"], ["christmas", "xmas"], "Christmas decorations"),
    "new-year": (["new year celebration", "fireworks"], ["new year", "fireworks"], "a New Year celebration or fireworks"),
    "lohri": (["lohri bonfire", "bonfire"], ["lohri", "bonfire"], "a bonfire"),
    "sankranti": (["kite festival", "kites"], ["kite", "sankranti"], "kites"),
    "valentine": (["valentine gift", "red roses"], ["valentine", "heart", "rose"], "a Valentine gift, red roses or hearts"),
    "shivratri": (["shiva lingam", "shivling"], ["shiva", "lingam", "linga", "shivling"], "a Shiva lingam or Lord Shiva"),
    "shivling": (["shiva lingam", "shivling"], ["shiva", "lingam", "linga", "shivling"], "a Shiva lingam"),
    "murti": (["hindu idol", "ganesha idol"], ["idol", "murti", "statue", "ganesha"], "a Hindu deity idol or statue"),
    "puja": (["puja room", "home shrine hindu"], ["puja", "pooja", "mandir", "shrine", "altar"], "a home puja shrine or altar"),
    "pooja": (["puja room", "home shrine hindu"], ["puja", "pooja", "mandir", "shrine", "altar"], "a home puja shrine or altar"),
    "mandir": (["puja room", "home shrine hindu"], ["puja", "pooja", "mandir", "shrine", "altar"], "a home puja shrine or altar"),
    "winter": (["winter blanket", "woolen shawl"], ["winter", "blanket", "shawl", "wool"], "a warm blanket or shawl"),
}
CATEGORY_TOPIC = {   # fallback by the guide's main category page
    "devotional.html": (["hindu idol", "ganesha idol"], ["idol", "murti", "statue", "ganesha", "shiva"], "a Hindu deity idol or statue"),
    "home-decor.html": (["living room decor", "home interior"], ["living room", "decor", "interior"], "a decorated living room"),
    "ghar-sajane-ka-saman.html": (["living room decor", "home decor"], ["living room", "decor", "interior"], "a decorated living room"),
    "car.html": (["car dashboard", "car interior"], ["dashboard", "car"], "a car dashboard or interior"),
    "home-kitchen.html": (["indian kitchen", "kitchen", "kitchen utensils", "spice rack"], ["kitchen", "utensil", "spice"], "a kitchen or kitchen utensils"),
    "electronics.html": (["gadgets", "electronics"], ["gadget", "electronics", "phone", "earbuds"], "consumer gadgets"),
    "grooming.html": (["grooming kit", "trimmer"], ["grooming", "trimmer", "razor"], "grooming tools"),
    "fashion.html": (["handbag", "fashion accessories"], ["handbag", "bag", "fashion"], "a handbag or fashion accessory"),
}
MAX_VISION = 6   # photo checks per pin per run
VISION_PROMPT = ("Use the Read tool to look at photo.jpg in the current folder. Question: does the photo clearly show {subject} "
                 "as its main subject, in a way that is a fair and honest illustration for a shopping guide about it (not a "
                 "different object, not a landscape where it is tiny, not an old advertisement or text-heavy scan, no brand name, "
                 "logo or printed words as the main subject)? Answer with "
                 "exactly one line: YES or NO, then a dash and at most 10 words why.")


def today():
    return dt.date.today()


def load():
    try:
        d = json.loads(DB.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        d = {}
    d.setdefault("photos", {})
    d.setdefault("reject", [])
    d.setdefault("query", {})
    d.setdefault("misses", {})
    return d


def save(d):
    d["_about"] = ("Openly licensed topic photos (CC0/PDM/CC BY via Openverse) behind the guides' Pinterest pins. "
                   "See scripts/guide_photos.py. reject = Openverse ids not to use; query = per-guide search words.")
    DB.parent.mkdir(parents=True, exist_ok=True)
    DB.write_text(json.dumps(d, ensure_ascii=False, indent=1, sort_keys=True) + "\n", encoding="utf-8")


def topic_for(g, d=None):
    """(queries, must-words, subject) for a guide: explicit override, else the first topic word in the slug, else its category."""
    slug = g["slug"]
    if d and slug in d.get("query", {}):
        q = d["query"][slug]
        return [q], [w for w in q.lower().split() if len(w) > 2], q
    for key, val in TOPICS.items():
        if re.search(rf"(^|-){re.escape(key)}(-|$)", slug):
            return val
    lf = g.get("link_from") or ""
    for page in (lf if isinstance(lf, (list, tuple)) else [lf]):   # some guides list several category pages
        if page in CATEGORY_TOPIC:
            return CATEGORY_TOPIC[page]
    return ([], [], "")


def search(query, opener=None):
    q = urllib.parse.urlencode({"q": query, "license": "cc0,pdm,by", "page_size": 20, "mature": "false",
                                "extension": "jpg,jpeg,png"})
    req = urllib.request.Request(f"https://api.openverse.org/v1/images/?{q}", headers={"User-Agent": UA})
    with (opener or urllib.request.urlopen)(req, timeout=30) as r:
        return json.loads(r.read().decode()).get("results", [])


def acceptable(r, must, rejected=()):
    """(ok, reason) for one Openverse result."""
    lic = (r.get("license") or "").lower()
    if lic not in ("cc0", "pdm", "by"):
        return False, f"licence {lic or '?'}"
    if r.get("mature"):
        return False, "mature"
    if r.get("id") in rejected:
        return False, "rejected before"
    url = (r.get("url") or "").lower()
    if not url or any(h in url for h in BAD_HOSTS):
        return False, "host not allowed"
    if (r.get("width") or 0) < MIN_W:
        return False, f"too small ({r.get('width')})"
    title = f" {(r.get('title') or '').lower()} "
    if not any(w in title for w in must):
        return False, "title lacks the topic"
    return True, "ok"


def credit(p):
    lic = p["license"].upper()
    lic = "CC0" if lic == "CC0" else "Public Domain" if lic == "PDM" else f"CC BY {p.get('license_version') or ''}".strip()
    by = f" by {p['creator']}" if p.get("creator") else ""
    return f"Photo: \"{p['title'][:70]}\"{by}, {lic}"


def download(url, opener=None):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with (opener or urllib.request.urlopen)(req, timeout=60) as r:
        return r.read()


def store(raw, slug, rid):
    from PIL import Image, ImageOps
    im = ImageOps.exif_transpose(Image.open(io.BytesIO(raw))).convert("RGB")
    if im.width < MIN_W:
        raise ValueError("image smaller than expected")
    im.thumbnail((MAX_SIDE, MAX_SIDE))
    DIR.mkdir(parents=True, exist_ok=True)
    for old in DIR.glob(f"{slug}-*.jpg"):   # only this key's own file ("<key>-<8 hex>.jpg"), never "<key>--v2-…"
        if re.fullmatch(rf"{re.escape(slug)}-[0-9A-Za-z_-]{{8}}\.jpg", old.name):
            old.unlink()
    path = DIR / f"{slug}-{rid[:8]}.jpg"
    im.save(path, "JPEG", quality=88, optimize=True)  # re-encoded: no EXIF/GPS kept
    return path


def vision_check(path, subject, timeout=240):
    """(ok, reason): Claude looks at the photo (Read tool only, in an empty folder holding just the photo) and says
    whether it clearly shows the subject. No Claude CLI / login -> (None, reason): the photo is not used."""
    import shutil
    import subprocess
    import tempfile
    exe = shutil.which("claude")
    if not exe:
        return None, "claude CLI not installed"
    try:
        import discover_trending as dtg
        env = dtg._safe_env()
    except Exception:  # noqa: BLE001
        import os
        env = dict(os.environ)
    with tempfile.TemporaryDirectory() as td:
        shutil.copy(path, Path(td) / "photo.jpg")
        try:
            r = subprocess.run([exe, "-p", VISION_PROMPT.format(subject=subject), "--model", "sonnet",
                                "--tools", "Read", "--allowedTools", "Read", "--permission-mode", "dontAsk",
                                "--setting-sources", "", "--strict-mcp-config", "--mcp-config", '{"mcpServers":{}}',
                                "--no-session-persistence", "--output-format", "text"],
                               cwd=td, capture_output=True, text=True, timeout=timeout, env=env,
                               stdin=subprocess.DEVNULL)
        except subprocess.TimeoutExpired:
            return None, "photo check timed out"
    out = (r.stdout or "").strip().splitlines()
    line = next((l.strip() for l in reversed(out) if re.match(r"^\W*(YES|NO)\b", l.strip(), re.I)), "")
    if not line:
        return None, f"photo check gave no answer: {((r.stdout or '') + (r.stderr or '')).strip()[:120]}"
    return line.upper().lstrip("*# ").startswith("YES"), line[:120]


def find(g, d, search_fn=search, fetch=download, check=vision_check):
    """g: a pin target from pin_plan (key, slug, topic) or a plain guide dict (slug)."""
    key = g.get("key", g["slug"])
    if g["slug"] in d.get("text_only", []):
        return None, "no photo wanted for this guide (text_only in guide-photos.json)"
    queries, must, subject = topic_for(g.get("topic", g), d)
    if not queries:
        return None, "no topic words for this guide"
    used = {p["id"] for s, p in d["photos"].items() if s != key}
    why, checks = [], 0
    for query in queries:
        try:
            results = search_fn(query)
        except Exception as e:  # noqa: BLE001
            why.append(f"search failed: {str(e)[:60]}")
            continue
        for r in results:
            ok, reason = acceptable(r, must, set(d["reject"]) | used)
            if not ok:
                why.append(reason)
                continue
            if checks >= MAX_VISION:
                return None, f"{MAX_VISION} photos checked, none clearly showed {subject}"
            try:
                path = store(fetch(r["url"]), key, r["id"])
            except Exception as e:  # noqa: BLE001
                why.append(f"download: {str(e)[:60]}")
                continue
            checks += 1
            seen, note = check(path, subject)
            if seen is None:              # cannot check now: keep nothing, try again on a later run
                path.unlink(missing_ok=True)
                return None, note
            if not seen:
                path.unlink(missing_ok=True)
                d["reject"].append(r["id"])
                d.setdefault("reject_why", {})[r["id"]] = f"{key}: {note}"
                why.append("photo check said no")
                continue
            return {"id": r["id"], "title": (r.get("title") or "untitled")[:120], "creator": r.get("creator") or "",
                    "license": r["license"].lower(), "license_version": r.get("license_version") or "",
                    "license_url": r.get("license_url") or "", "landing": r.get("foreign_landing_url") or "",
                    "file": str(path.relative_to(ROOT)), "query": query, "subject": subject, "checked": note,
                    "found": str(today())}, "ok"
    return None, f"no usable photo of {subject} ({', '.join(sorted(set(why))[:4])})"


def photo(slug, d=None):
    """Stored photo entry for a guide (with an existing file), or None."""
    d = d or load()
    p = d["photos"].get(slug)
    if p and p.get("checked") and (ROOT / p["file"]).exists() and p["id"] not in d["reject"]:
        return p
    return None


def run(limit=8, guides=None, search_fn=search, fetch=download, sleep=time.sleep, check=vision_check, today_=None):
    """Find photos for pin targets (pin_plan) released within the next 7 days, earliest first."""
    import pin_plan
    d = load()
    day = today_ or today()
    if guides is not None and guides and "key" not in guides[0]:
        targets = [dict(g, key=g["slug"], release=day) for g in guides]
    else:
        targets = guides if guides is not None else pin_plan.targets(save=True)
    targets = sorted((t for t in targets if t["release"] <= day + dt.timedelta(days=7)), key=lambda t: t["release"])
    done, misses = 0, 0
    for t in targets:
        if done + misses >= limit:
            break
        key = t["key"]
        if photo(key, d):
            continue
        miss = d["misses"].get(key)
        if miss and (day - dt.date.fromisoformat(miss)).days < RETRY_DAYS:
            continue
        entry, why = find(t, d, search_fn, fetch, check)
        if entry:
            d["photos"][key] = entry
            d["misses"].pop(key, None)
            done += 1
            print(f"[guide-photos] {key}: {entry['title'][:50]} ({entry['license']})")
        else:
            d["misses"][key] = str(day)
            misses += 1
            print(f"[guide-photos] {key}: {why}")
        save(d)                      # keep progress if the job is stopped
        sleep(PAUSE_S)
    save(d)
    print(f"[guide-photos] found {done}, missed {misses}, with photo {sum(1 for s in d['photos'] if photo(s, d))}")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--limit", type=int, default=8)
    sub.add_parser("show")
    a = ap.parse_args(argv)
    if a.cmd == "run":
        return run(a.limit)
    d = load()
    for s, p in sorted(d["photos"].items()):
        print(f"{s}: {credit(p)} {p['landing']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
