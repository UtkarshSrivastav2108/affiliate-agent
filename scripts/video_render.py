#!/usr/bin/env python3
"""Product-visual vertical videos: visual sourcing, voice (TTS), Pillow text overlays, ffmpeg composition and
validation. Used by scripts/video_pipeline.py (the scheduled entry point).

Visual sources, in priority order (never Amazon images, never affiliate-network CDN images, never a text card):
  1. owner assets   data/media/owner/<ASIN>/ (photos or clips; exact product -> READY)
  2. brand images   data/brand-images.json (only with a recorded permission note; exact product -> READY)
  3. Openverse      representative "similar product" image, license must allow commercial use + modification
                    (CC0, Public Domain Mark, CC BY; NC/ND excluded, BY-SA excluded because share-alike would
                    force the whole video under CC BY-SA). Used (and published automatically) only when it passes
                    license + relevance (title core word, tag product word, product-scale object word for deity/
                    animal types, no landmark) + resolution; candidates that fail are rejected and the next one is
                    tried. Nothing passes -> BLOCKED_NO_VALID_PRODUCT_VISUAL (the run skips the product). Always
                    labelled "मिलता-जुलता उत्पाद" on screen and credited in the description/caption.
                    Metadata in data/media/visuals.json. No manual approval step exists.
Voice: Piper (hi_IN-rohan-medium / en_US-ljspeech-medium) downloaded on demand into ~/.cache/goingsocial
(never committed); macOS `say` is a local-preview fallback only (Apple's licence: personal, non-commercial),
so videos voiced with it are BLOCKED_AUDIO_FAILURE for publishing.
"""
import datetime as dt
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.parse
import urllib.request
import wave
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gs_common as gs  # noqa: E402
import video_script as vs  # noqa: E402

MEDIA = gs.DATA / "media"
OWNER = MEDIA / "owner"
VISUALS = MEDIA / "visuals.json"
PREVIEWS = MEDIA / "previews"
CACHE = Path(os.environ.get("GS_MEDIA_CACHE") or Path.home() / ".cache" / "goingsocial")
W, H, FPS = 1080, 1920, 30
MIN_SECS, MAX_SECS = 6.0, 12.0     # owner, 2 Dec 2026: every Short about 10 s, never over 12 s
RENDER_VERSION = 1
UA = "GoingSocialDeals-video/1.0 (+https://goingsocial-deals.netlify.app)"

READY, SKIPPED_FACTS = "READY", "SKIPPED_INSUFFICIENT_FACTS"
B_VISUAL, B_PATH, B_AUDIO = "BLOCKED_NO_VALID_PRODUCT_VISUAL", "BLOCKED_NO_VALID_CLICKABLE_PATH", "BLOCKED_AUDIO_FAILURE"
B_DISCLOSURE, B_VIDEO = "BLOCKED_DISCLOSURE", "BLOCKED_INVALID_VIDEO"
STATUSES = (READY, B_VISUAL, B_PATH, B_AUDIO, B_DISCLOSURE, B_VIDEO, SKIPPED_FACTS)  # only READY publishes

# Layout (1080x1920). Shorts/Reels UI covers roughly the top 250 px and bottom 470 px: all text stays in between.
HEAD = (262, 392)
BOX = (0, 400, W, 1180)            # product area (x0, y0, x1, y1): nothing is drawn over it
LABEL = (1188, 1246)
SUB = (1252, 1392)
DISC = (1396, 1452)
DISC_MIN_FONT, DISC_MIN_SECS = 36, 3.0

IMAGE_EXT = {".jpg", ".jpeg", ".png", ".webp"}
CLIP_EXT = {".mp4", ".mov", ".m4v"}
BANNED_HOSTS = ("amazon.", "media-amazon.com", "images-amazon.com", "ssl-images-amazon.com", "amzn.") + gs.NETWORK_HOSTS
ALLOWED_LICENSES = {"cc0", "pdm", "by"}
LANDMARK = ["temple", "mandir", "museum", "monument", "ruins", "cave", "caves", "gopura", "gopuram", "procession", "festival",
            "ghat", "landmark", "tower", "palace", "fort", "park", "shrine", "church", "cathedral", "mosque", "exhibition"]
MIN_SHORT_SIDE, MIN_LONG_SIDE = 600, 900

PIPER_VOICES = {
    "hi": {"name": "hi_IN-rohan-medium", "path": "hi/hi_IN/rohan/medium",
           "license": "Piper voice hi_IN-rohan-medium; dataset IIT Madras IndicTTS 'Hindi Mono Male' under the "
                      "IITM 'License for Use of Indic TTS' (https://www.iitm.ac.in/donlab/indictts/downloads/license.pdf)",
           "commercial_ok": True},
    "en": {"name": "en_US-ljspeech-medium", "path": "en/en_US/ljspeech/medium",
           "license": "Piper voice en_US-ljspeech-medium; LJ Speech dataset, public domain", "commercial_ok": True},
}
SAY_VOICES = {"hi": "Lekha", "en": "Rishi"}


def voice_commercial_ok(lang, v):
    """Licence switch for the Piper Hindi voice (owner confirms the IITM licence once): data/automation.json
    video_voice.hindi_commercial_ok (default true). false -> Hindi videos are BLOCKED_AUDIO_FAILURE (never published)."""
    if lang == "hi":
        return bool((gs.automation("video_voice", {}) or {}).get("hindi_commercial_ok", v["commercial_ok"]))
    return v["commercial_ok"]
HF = "https://huggingface.co/rhasspy/piper-voices/resolve/main/"
PIPER_LENGTH_SCALE = "0.92"


def tool(name):
    return shutil.which(name) or (f"/opt/homebrew/bin/{name}" if Path(f"/opt/homebrew/bin/{name}").exists() else None)


def now():
    return dt.datetime.now().isoformat(timespec="seconds")


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


# ------------------------------------------------------------------ visuals

def banned_url(url):
    host = urllib.parse.urlparse(url or "").netloc.lower()
    return not host or any(b in host for b in BANNED_HOSTS)


def validate_image(path, min_short=MIN_SHORT_SIDE, min_long=MIN_LONG_SIDE):
    """None if the file is a real, decodable, large enough, non-blank photo; else the reason."""
    from PIL import Image, ImageStat
    p = Path(path)
    if not p.exists():
        return "image file missing"
    size = p.stat().st_size
    if not 10_000 <= size <= 25_000_000:
        return f"image file size {size} out of range"
    try:
        with Image.open(p) as im:
            im.verify()
        with Image.open(p) as im:
            fmt, (w, h) = im.format, im.size
            stat = ImageStat.Stat(im.convert("L").resize((64, 64)))
    except Exception as e:  # noqa: BLE001
        return f"not a valid image ({str(e)[:80]})"
    if fmt not in ("JPEG", "PNG", "WEBP", "MPO"):
        return f"unsupported image format {fmt}"
    if min(w, h) < min_short or max(w, h) < min_long:
        return f"resolution {w}x{h} too low (need {min_short}+ short side, {min_long}+ long side)"
    if max(w, h) / max(1, min(w, h)) > 3:
        return f"aspect ratio {w}x{h} too extreme"
    if stat.stddev[0] < 8:
        return "image is blank/near-uniform"
    return None


def probe(path, entries="stream=codec_type,codec_name,width,height,duration:format=duration"):
    r = subprocess.run([tool("ffprobe") or "ffprobe", "-v", "error", "-show_entries", entries, "-of", "json", str(path)],
                       capture_output=True, text=True)
    if r.returncode != 0:
        return None
    try:
        return json.loads(r.stdout or "{}")
    except ValueError:
        return None


def validate_clip(path):
    info = probe(path)
    if not info:
        return "clip unreadable (ffprobe failed)"
    v = next((s for s in info.get("streams", []) if s.get("codec_type") == "video"), None)
    if not v:
        return "clip has no video stream"
    try:
        dur = float(info["format"]["duration"])
    except (KeyError, ValueError, TypeError):
        return "clip duration unknown"
    if dur < 1.0:
        return f"clip too short ({dur:.1f}s)"
    if min(v.get("width") or 0, v.get("height") or 0) < 480:
        return f"clip resolution {v.get('width')}x{v.get('height')} too low"
    return None


def owner_visual(key):
    d = OWNER / str(key)
    if not d.is_dir():
        return None, []
    problems = []
    for f in sorted(d.iterdir()):
        ext = f.suffix.lower()
        if ext in IMAGE_EXT:
            why = validate_image(f)
        elif ext in CLIP_EXT:
            why = validate_clip(f)
        else:
            continue
        if why:
            problems.append(f"{f.name}: {why}")
            continue
        return {"source": "owner", "kind": "clip" if ext in CLIP_EXT else "image", "path": str(f), "exact": True,
                "sha256": sha256(f), "license": "owner's own media", "permission": "owner asset"}, problems
    return None, problems


def download(url, dest, opener=None, max_bytes=25_000_000):
    if banned_url(url):
        raise ValueError(f"source host not allowed: {urllib.parse.urlparse(url).netloc}")
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with (opener or urllib.request.urlopen)(req, timeout=40) as r:
        final = getattr(r, "geturl", lambda: url)()
        if banned_url(final):
            raise ValueError("redirected to a host that is not allowed")
        ctype = (r.headers.get("Content-Type", "") if getattr(r, "headers", None) else "")
        if ctype and not ctype.startswith("image/"):
            raise ValueError(f"not an image ({ctype})")
        data = r.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise ValueError("image too large")
    Path(dest).parent.mkdir(parents=True, exist_ok=True)
    Path(dest).write_bytes(data)
    return dest


def brand_visual(key, opener=None):
    entry = gs.load_json(gs.DATA / "brand-images.json", {}).get(str(key))
    if not isinstance(entry, dict) or not entry.get("image_url"):
        return None, []
    if not str(entry.get("license_note", "")).strip():
        return None, ["brand image has no permission note"]
    url = entry["image_url"]
    dest = CACHE / "brand" / f"{key}{Path(urllib.parse.urlparse(url).path).suffix or '.jpg'}"
    try:
        if not dest.exists():
            download(url, dest, opener)
    except Exception as e:  # noqa: BLE001
        return None, [f"brand image: {str(e)[:120]}"]
    why = validate_image(dest)
    if why:
        return None, [f"brand image: {why}"]
    return {"source": "brand", "kind": "image", "path": str(dest), "url": url, "exact": True, "sha256": sha256(dest),
            "license": entry["license_note"], "permission": entry["license_note"], "source_page": entry.get("source_page")}, []


def has_kw(text, words):
    t = f" {text.lower()} "
    return [w for w in words if f" {w} " in t.replace("-", " ").replace(",", " ").replace("(", " ").replace(")", " ")
            or (" " in w and w in t)]


def relevance(result, f):
    """(confident, reason). Title must contain a core keyword, tags a core/extra keyword, and for subject types
    (deities, animals) the title must also name the right kind of object (painting/canvas, idol/statue...)."""
    title = result.get("title") or ""
    tags = " ".join(t.get("name", "") for t in result.get("tags") or [] if isinstance(t, dict))
    landmark = has_kw(title, LANDMARK)
    if landmark:  # a temple statue or museum piece is not a similar *product* (scale/kind differ)
        return False, f"title names a place/landmark ({landmark[0]!r}), not a product"
    in_title = has_kw(title, f["core"])
    in_tags = has_kw(tags, f["core"] + f["extra"])
    form = has_kw(title, f.get("form") or []) if f.get("form") else ["-"]
    if in_title and in_tags and form:
        return True, f"title has {in_title[0]!r}, tags have {in_tags[0]!r}" + (f", form {form[0]!r}" if f.get("form") else "")
    return False, ("title lacks core keyword" if not in_title else "tags lack product keywords" if not in_tags
                   else f"no {'/'.join(f['form'][:4])} in the title (may be the wrong kind of object)")


def license_ok(result):
    lic = (result.get("license") or "").lower()
    return lic in ALLOWED_LICENSES, lic


def openverse_search(query, opener=None):
    q = urllib.parse.urlencode({"q": query, "license_type": "commercial,modification", "page_size": 20,
                                "mature": "false", "extension": "jpg,png"})
    req = urllib.request.Request(f"https://api.openverse.org/v1/images/?{q}", headers={"User-Agent": UA})
    with (opener or urllib.request.urlopen)(req, timeout=30) as r:
        return json.loads(r.read().decode()).get("results", [])


def attribution(r):
    lic = (r.get("license") or "").upper()
    lic = "CC0" if lic == "CC0" else "Public Domain Mark" if lic == "PDM" else f"CC {lic} {r.get('license_version') or ''}".strip()
    by = f" by {r['creator']}" if r.get("creator") else ""
    return f"Image: \"{(r.get('title') or 'untitled')[:80]}\"{by}, {lic} ({r.get('license_url') or ''}), via Openverse: {r.get('foreign_landing_url') or ''}"


def query_variants(f):
    """The type's Openverse query plus at most one variant (the English noun) when it differs."""
    qs = [f["query"]]
    alt = (f.get("noun_en") or "").lower()
    if alt and alt != f["query"].lower():
        qs.append(alt)
    return qs


def openverse_visual(key, f, opener=None, search=openverse_search, max_results=20):
    """(visual, problems). Returns only a candidate that passes license + source + resolution + relevance
    (incl. object form and no-landmark) + download + image validation; every failing candidate is rejected
    and the next is tried, over a bounded list (query + one variant, max_results each). None -> skip product."""
    problems, seen = [], set()
    # Same rules as the website image library (scripts/image_library.py): photos rejected in the visual audit
    # (data/image-rejects.json) are never used, the photo title must name the product type itself, and a photo
    # showing another brand/logo is rejected.
    import image_library as lib
    rejected = (gs.load_json(gs.DATA / "image-rejects.json", {}) or {}).get("rejected", {})
    product_title = next((x.get("title", "") for x in gs.load_json(gs.DATA / "products.json", [])
                          if str(gs.product_key(x)) == str(key)), "")
    for query in query_variants(f):
        try:
            results = search(query, opener)[:max_results]
        except Exception as e:  # noqa: BLE001
            problems.append(f"openverse search failed ({query}): {str(e)[:120]}")
            continue
        for r in results:
            rid = r.get("id")
            if rid in seen:
                continue
            seen.add(rid)
            if str(rid) in rejected:
                problems.append(f"{rid}: rejected in the image audit ({rejected[str(rid)].get('reason', '')})")
                continue
            ok, lic = license_ok(r)
            if not ok:
                problems.append(f"{rid}: license {lic or '?'} not allowed")
                continue
            if r.get("mature") or banned_url(r.get("url")):
                problems.append(f"{rid}: mature or source host not allowed")
                continue
            w, h = r.get("width") or 0, r.get("height") or 0
            if w and h and (min(w, h) < MIN_SHORT_SIDE or max(w, h) < MIN_LONG_SIDE):
                problems.append(f"{rid}: {w}x{h} below minimum resolution")
                continue
            confident, why = relevance(r, f)
            if not confident:
                problems.append(f"{rid}: not relevant ({why})")
                continue
            if not lib.strict_title_match(r, f):
                problems.append(f"{rid}: title does not name the product type ({f.get('query')})")
                continue
            brand = lib.other_brand(r.get("title"), product_title)
            if brand:
                problems.append(f"{rid}: shows another brand/logo ({brand})")
                continue
            ext = ".png" if (r.get("filetype") or "").lower() == "png" else ".jpg"
            dest = CACHE / "openverse" / f"{rid}{ext}"
            try:
                if not dest.exists():
                    download(r["url"], dest, opener)
            except Exception as e:  # noqa: BLE001
                problems.append(f"{rid}: download failed ({str(e)[:80]})")
                continue
            bad = validate_image(dest)
            if bad:
                problems.append(f"{rid}: {bad}")
                continue
            return {"source": "openverse", "kind": "image", "path": str(dest), "exact": False, "sha256": sha256(dest),
                    "id": rid, "url": r.get("url"), "title": r.get("title"), "creator": r.get("creator"),
                    "creator_url": r.get("creator_url"), "license": r.get("license"), "license_version": r.get("license_version"),
                    "license_url": r.get("license_url"), "foreign_landing_url": r.get("foreign_landing_url"),
                    "provider": r.get("source"), "tags": [t.get("name") for t in r.get("tags") or [] if isinstance(t, dict)][:20],
                    "attribution": attribution(r), "confident": True, "relevance": why, "query": query}, problems
    return None, problems or ["openverse returned no results"]


def record_visual(key, vis, status):
    """Openverse/brand metadata in data/media/visuals.json (committed; no image bytes)."""
    db = gs.load_json(VISUALS, {})
    if not isinstance(db, dict):
        db = {}
    db.setdefault("_about", "Visual sources used for videos (metadata only; files are cached, never committed). "
                            "owner = exact; openverse = representative 'similar product' with license + attribution.")
    entry = {k: v for k, v in vis.items() if k not in ("path",)} if vis else {}
    db[str(key)] = {**entry, "status": status, "checked_at": now()}
    gs.save_json(VISUALS, db)


def pick_visual(p, f, opener=None, search=openverse_search):
    """(visual or None, problems) following the source priority. Never falls back to a text card."""
    key = gs.product_key(p)
    problems = []
    vis, pr = owner_visual(key)
    problems += pr
    if vis:
        return vis, problems
    vis, pr = brand_visual(key, opener)
    problems += pr
    if vis:
        return vis, problems
    if not f:
        return None, problems + ["no product facts for a similar-image search"]
    vis, pr = openverse_visual(key, f, opener, search)
    return vis, problems + pr


# ------------------------------------------------------------------ voice

def piper_bin():
    found = shutil.which("piper")
    if found:
        return found
    venv = CACHE / "piper" / "venv"
    exe = venv / "bin" / "piper"
    if exe.exists():
        return str(exe)
    if os.environ.get("GS_PIPER_INSTALL", "1") != "1":
        return None
    try:  # on-demand install into the cache (free, open source; never committed)
        subprocess.run([sys.executable, "-m", "venv", str(venv)], check=True, capture_output=True, timeout=300)
        subprocess.run([str(venv / "bin" / "pip"), "install", "-q", "piper-tts"], check=True, capture_output=True, timeout=900)
    except Exception:  # noqa: BLE001
        return None
    return str(exe) if exe.exists() else None


def piper_model(lang, opener=None):
    v = PIPER_VOICES[lang]
    d = CACHE / "piper"
    model = d / f"{v['name']}.onnx"
    for suffix in (".onnx", ".onnx.json"):
        dest = d / f"{v['name']}{suffix}"
        if dest.exists() and dest.stat().st_size > 1000:
            continue
        d.mkdir(parents=True, exist_ok=True)
        req = urllib.request.Request(f"{HF}{v['path']}/{v['name']}{suffix}", headers={"User-Agent": UA})
        with (opener or urllib.request.urlopen)(req, timeout=300) as r:
            dest.write_bytes(r.read())
    return model if model.stat().st_size > 1_000_000 else None


def to_wav(src, dest, run=subprocess.run):
    r = run([tool("ffmpeg") or "ffmpeg", "-y", "-v", "error", "-i", str(src), "-ar", "22050", "-ac", "1",
             "-sample_fmt", "s16", str(dest)], capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"audio convert failed: {r.stderr[-200:]}")


def synth_line(text, lang, dest, engine, run=subprocess.run):
    if engine["engine"] == "piper":
        raw = Path(str(dest) + ".raw.wav")
        # slightly brisker than Piper's default pace so what + why + features + CTA fit in 12-25 s
        r = run([engine["bin"], "-m", str(engine["model"]), "--length-scale", PIPER_LENGTH_SCALE, "-f", str(raw)],
                input=text, capture_output=True, text=True, timeout=180)
        if r.returncode != 0 or not raw.exists():
            raise RuntimeError(f"piper failed: {(r.stderr or '')[-200:]}")
        to_wav(raw, dest, run)
    else:
        raw = Path(str(dest) + ".aiff")
        r = run(["say", "-v", engine["voice"], "-o", str(raw), text], capture_output=True, text=True, timeout=120)
        if r.returncode != 0 or not raw.exists():
            raise RuntimeError(f"say failed: {(r.stderr or '')[-200:]}")
        to_wav(raw, dest, run)


def voice_engine(lang):
    """Piper first; macOS say only as a local preview fallback (not licensed for commercial use)."""
    try:
        exe, model = piper_bin(), piper_model(lang)
        if exe and model:
            v = PIPER_VOICES[lang]
            return {"engine": "piper", "bin": exe, "model": model, "name": v["name"], "license": v["license"],
                    "commercial_ok": voice_commercial_ok(lang, v)}
    except Exception:  # noqa: BLE001
        pass
    if shutil.which("say"):
        return {"engine": "say", "voice": SAY_VOICES[lang], "name": f"macOS say {SAY_VOICES[lang]}",
                "license": "macOS system voice: Apple licence allows personal, non-commercial use only", "commercial_ok": False}
    return None


def synthesize(lines, lang, workdir, engine=None, retries=2, run=subprocess.run, sleep=time.sleep, gap=0.35):
    """Voice for every script line, concatenated with short pauses. Returns (wav_path, timings, engine).
    Each line is retried `retries` times. Raises RuntimeError when no voice could be produced."""
    engine = engine or voice_engine(lang)
    if not engine:
        raise RuntimeError("no TTS engine available (Piper could not be installed, no macOS say)")
    workdir = Path(workdir)
    frames, timings, t = [], [], 0.0
    params = None
    for i, ln in enumerate(lines):
        part = workdir / f"line{i}.wav"
        err = None
        for attempt in range(retries + 1):
            try:
                synth_line(ln["speech"], lang, part, engine, run)
                err = None
                break
            except Exception as e:  # noqa: BLE001
                err = e
                sleep(1.5 * (attempt + 1))
        if err:
            raise RuntimeError(f"TTS failed for line {i + 1} after {retries + 1} attempts: {err}")
        with wave.open(str(part), "rb") as w:
            params = params or w.getparams()
            data = w.readframes(w.getnframes())
            dur = w.getnframes() / w.getframerate()
        frames.append(data)
        timings.append((round(t, 3), round(t + dur, 3)))
        t += dur
        if i < len(lines) - 1:
            frames.append(b"\x00\x00" * int(params.framerate * gap))
            t += gap
    out = workdir / "voice.wav"
    with wave.open(str(out), "wb") as w:
        w.setparams(params)
        w.writeframes(b"".join(frames))
    return out, timings, engine


# ------------------------------------------------------------------ overlays

FONT_DIRS = {
    "deva": [("/System/Library/Fonts/Kohinoor.ttc", 3), ("/usr/share/fonts/truetype/noto/NotoSansDevanagari-Bold.ttf", 0),
             ("/usr/share/fonts/opentype/noto/NotoSansDevanagari-Bold.otf", 0),
             ("/System/Library/Fonts/Supplemental/DevanagariMT.ttc", 1)],
    "latin": [("/System/Library/Fonts/Helvetica.ttc", 1), ("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 0),
              ("/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf", 0)],
}


def fonts_available():
    from PIL import features
    have = {k: next(((p, i) for p, i in v if Path(p).exists()), None) for k, v in FONT_DIRS.items()}
    return have, features.check("raqm")


def _font(kind, size):
    from PIL import ImageFont
    have, _ = fonts_available()
    path, idx = have[kind]
    return ImageFont.truetype(path, size, index=idx, layout_engine=ImageFont.Layout.RAQM)


def _word_font(word, size):
    return _font("deva" if vs.DEVANAGARI.search(word) else "latin", size)


def _wrap(words, size, max_w):
    space = _font("latin", size).getlength(" ")
    lines, cur, cur_w = [], [], 0.0
    for w in words:
        ww = _word_font(w, size).getlength(w)
        if cur and cur_w + space + ww > max_w:
            lines.append(cur)
            cur, cur_w = [w], ww
        else:
            cur_w += (space if cur else 0) + ww
            cur.append(w)
    if cur:
        lines.append(cur)
    return lines


def draw_text(img, text, box, size, fill=(255, 255, 255, 255), band=(0, 0, 0, 165), max_w=W - 120, min_size=30):
    """Centered, wrapped mixed-script text inside the vertical box; shrinks to fit. Returns (bbox, size)."""
    from PIL import ImageDraw
    d = ImageDraw.Draw(img)
    y0, y1 = box
    while True:
        lines = _wrap(text.split(), size, max_w)
        lh = int(size * 1.42)
        if lh * len(lines) <= (y1 - y0) or size <= min_size:
            break
        size -= 2
    space = _font("latin", size).getlength(" ")
    widths = [sum(_word_font(w, size).getlength(w) for w in ln) + space * (len(ln) - 1) for ln in lines]
    total_h = lh * len(lines)
    top = y0 + ((y1 - y0) - total_h) // 2
    bx0, bx1 = int((W - max(widths)) / 2) - 24, int((W + max(widths)) / 2) + 24
    bbox = (max(0, bx0), top - 6, min(W, bx1), top + total_h + 6)
    if band:
        d.rounded_rectangle(bbox, radius=18, fill=band)
    for i, ln in enumerate(lines):
        x = (W - widths[i]) / 2
        baseline = top + i * lh + (lh + size) / 2 - size * 0.08  # shared baseline: Latin and Devanagari line up
        for w in ln:
            f = _word_font(w, size)
            d.text((x, baseline), w, font=f, fill=fill, stroke_width=2, stroke_fill=(0, 0, 0, 255), anchor="ls")
            x += f.getlength(w) + space
    return bbox, size


def static_overlay(path, headline, similar_label, disclosure):
    """Persistent texts: headline above the product, similar-product label + disclosure below it."""
    from PIL import Image
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    items = []
    bbox, s = draw_text(img, headline, HEAD, 74, band=(0, 0, 0, 150))
    items.append({"kind": "headline", "text": headline, "bbox": bbox, "font_size": s})
    if similar_label:
        bbox, s = draw_text(img, similar_label, LABEL, 40, fill=(255, 236, 160, 255), band=(70, 40, 0, 200))
        items.append({"kind": "similar_label", "text": similar_label, "bbox": bbox, "font_size": s})
    bbox, s = draw_text(img, disclosure, DISC, 38, band=(0, 0, 0, 200), min_size=DISC_MIN_FONT)
    items.append({"kind": "disclosure", "text": disclosure, "bbox": bbox, "font_size": s})
    img.save(path)
    return items


def subtitle_png(path, text):
    from PIL import Image
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    bbox, s = draw_text(img, text, SUB, 56, fill=(255, 255, 255, 255), band=(0, 0, 0, 175))
    img.save(path)
    return bbox, s


# ------------------------------------------------------------------ composition

def _fit(im, size, mode):
    from PIL import ImageOps
    return ImageOps.fit(im, size) if mode == "cover" else ImageOps.contain(im, size)


def visual_frame(vis, workdir):
    """A still of the visual (the clip's first frame for clips) as a PIL image."""
    from PIL import Image
    if vis["kind"] == "clip":
        out = Path(workdir) / "clip0.png"
        subprocess.run([tool("ffmpeg") or "ffmpeg", "-y", "-v", "error", "-i", vis["path"], "-frames:v", "1", str(out)],
                       check=True, capture_output=True)
        return Image.open(out).convert("RGB")
    return Image.open(vis["path"]).convert("RGB")


def layers(vis, workdir):
    """bg.png (blurred, darkened full frame) and box.png (product contained in the product area)."""
    from PIL import Image, ImageEnhance, ImageFilter
    src = visual_frame(vis, workdir)
    bg = ImageEnhance.Brightness(_fit(src, (W, H), "cover").filter(ImageFilter.GaussianBlur(28))).enhance(0.45)
    bw, bh = BOX[2] - BOX[0], BOX[3] - BOX[1]
    box = bg.crop(BOX).copy()
    prod = _fit(src, (bw, bh), "contain")
    box.paste(prod, ((bw - prod.width) // 2, (bh - prod.height) // 2))
    bg.save(Path(workdir) / "bg.png")
    box.save(Path(workdir) / "box.png")
    return Path(workdir) / "bg.png", Path(workdir) / "box.png"


def ffmpeg_cmd(vis, bg, box, static_png, subs, voice, out, total):
    """subs: [(png, start, end)]. Product area: Ken Burns on stills, owner clips used directly (their audio dropped)."""
    ff = tool("ffmpeg") or "ffmpeg"
    bw, bh = BOX[2] - BOX[0], BOX[3] - BOX[1]
    frames = int(total * FPS) + FPS
    cmd = [ff, "-y", "-v", "error", "-loop", "1", "-i", str(bg)]
    if vis["kind"] == "clip":
        cmd += ["-stream_loop", "-1", "-i", vis["path"]]
        boxf = (f"[1:v]scale={bw}:{bh}:force_original_aspect_ratio=decrease,pad={bw}:{bh}:(ow-iw)/2:(oh-ih)/2:color=black,"
                f"fps={FPS},setsar=1[box]")
    else:
        cmd += ["-loop", "1", "-i", str(box)]
        boxf = (f"[1:v]scale={bw * 2}:{bh * 2},zoompan=z='min(1+0.0006*on,1.10)':x='iw/2-(iw/zoom/2)':"
                f"y='ih/2-(ih/zoom/2)':d={frames}:s={bw}x{bh}:fps={FPS},setsar=1[box]")
    cmd += ["-loop", "1", "-i", str(static_png)]
    for png, _, _ in subs:
        cmd += ["-loop", "1", "-i", str(png)]
    ai = 3 + len(subs)
    cmd += ["-i", str(voice)]
    g = [boxf, f"[0:v][box]overlay={BOX[0]}:{BOX[1]}:shortest=0[v0]", "[v0][2:v]overlay=0:0[v1]"]
    last = "v1"
    for i, (_, s, e) in enumerate(subs):
        g.append(f"[{last}][{3 + i}:v]overlay=0:0:enable='between(t,{s:.3f},{e:.3f})'[s{i}]")
        last = f"s{i}"
    g.append(f"[{last}]format=yuv420p[v]")
    g.append(f"[{ai}:a]alimiter=limit=0.89:level=false,apad[a]")  # TTS peaks can't clip (max ≈ -1 dB)
    return cmd + ["-filter_complex", ";".join(g), "-map", "[v]", "-map", "[a]", "-t", f"{total:.3f}", "-r", str(FPS),
                  "-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-pix_fmt", "yuv420p",
                  "-c:a", "aac", "-b:a", "128k", "-ar", "44100", "-movflags", "+faststart", str(out)]


# ------------------------------------------------------------------ validation

def mean_volume(path):
    r = subprocess.run([tool("ffmpeg") or "ffmpeg", "-v", "info", "-i", str(path), "-vn", "-af", "volumedetect", "-f", "null", "-"],
                       capture_output=True, text=True)
    for line in r.stderr.splitlines():
        if "mean_volume:" in line:
            try:
                return float(line.split("mean_volume:")[1].split("dB")[0])
            except ValueError:
                return None
    return None


def validate_audio(path, info=None, volume=mean_volume):
    """(None|reason, details). Audio stream present, audible (mean volume > -50 dB), duration ≈ video."""
    info = info or probe(path)
    if not info:
        return "ffprobe failed", {}
    streams = info.get("streams", [])
    a = next((s for s in streams if s.get("codec_type") == "audio"), None)
    v = next((s for s in streams if s.get("codec_type") == "video"), None)
    if not a:
        return "no audio stream", {}
    mv = volume(path)
    det = {"mean_volume_db": mv, "audio_codec": a.get("codec_name")}
    if mv is None or mv <= -50:
        return f"audio is silent (mean volume {mv} dB)", det
    try:
        ad, vd = float(a.get("duration") or info["format"]["duration"]), float((v or {}).get("duration") or info["format"]["duration"])
    except (KeyError, ValueError, TypeError):
        return "audio duration unknown", det
    det.update(audio_seconds=round(ad, 2), video_seconds=round(vd, 2))
    if abs(ad - vd) > 0.6:
        return f"audio {ad:.1f}s vs video {vd:.1f}s", det
    return None, det


def frame_diff(a, b):
    """Mean absolute grayscale difference (0-255) of two PIL images at 54x39."""
    from PIL import ImageChops, ImageStat
    a, b = a.convert("L").resize((54, 39)), b.convert("L").resize((54, 39))
    return ImageStat.Stat(ImageChops.difference(a, b)).mean[0]


def first_frame_matches(video, box_png, workdir, limit=22.0, box=None):
    """Frame 0's product area (BOX, or `box` for the animated card layout) must match the product visual."""
    from PIL import Image
    out = Path(workdir) / "frame0.png"
    r = subprocess.run([tool("ffmpeg") or "ffmpeg", "-y", "-v", "error", "-i", str(video), "-frames:v", "1", str(out)],
                       capture_output=True)
    if r.returncode != 0 or not out.exists():
        return False, None
    got = Image.open(out).convert("RGB").crop(tuple(box or BOX))
    want = Image.open(box_png).convert("RGB")
    diff = frame_diff(got, want)
    return diff <= limit, round(diff, 2)


def validate_video(path, info=None):
    info = info or probe(path)
    if not info:
        return "file unreadable", {}
    v = next((s for s in info.get("streams", []) if s.get("codec_type") == "video"), None)
    if not v:
        return "no video stream", {}
    try:
        dur = float(info["format"]["duration"])
    except (KeyError, ValueError, TypeError):
        return "duration unknown", {}
    det = {"width": v.get("width"), "height": v.get("height"), "codec": v.get("codec_name"), "seconds": round(dur, 2)}
    if (v.get("width"), v.get("height")) != (W, H):
        return f"not 9:16 {W}x{H} ({v.get('width')}x{v.get('height')})", det
    if not MIN_SECS - 0.05 <= dur <= MAX_SECS + 0.05:
        return f"duration {dur:.1f}s outside {MIN_SECS:.0f}-{MAX_SECS:.0f}s", det
    return None, det


def overlaps(a, b):
    return not (a[2] <= b[0] or b[2] <= a[0] or a[3] <= b[1] or b[3] <= a[1])


def validate_disclosure(overlays, total, lang, caption, static_png=None):
    """None if the disclosure is on screen (exact text, readable size, >= 3 s, not over the product) and in the caption."""
    want = vs.DISCLOSURE[lang]
    d = next((o for o in overlays if o.get("kind") == "disclosure"), None)
    if not d or d.get("text") != want:
        return "disclosure overlay missing"
    if (d.get("font_size") or 0) < DISC_MIN_FONT:
        return f"disclosure font {d.get('font_size')}px below {DISC_MIN_FONT}px"
    if (d.get("end", total) - d.get("start", 0)) < DISC_MIN_SECS:
        return "disclosure on screen for less than 3 s"
    if overlaps(d["bbox"], BOX):
        return "disclosure covers the product"
    if want.rstrip("।.") not in (caption or ""):
        return "disclosure missing from description/caption"
    if static_png:
        from PIL import Image
        alpha = Image.open(static_png).getchannel("A").crop(tuple(d["bbox"]))
        if alpha.getextrema()[1] < 128:
            return "disclosure not drawn on the overlay"
    return None
