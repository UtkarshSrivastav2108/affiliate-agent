#!/usr/bin/env python3
"""Animated product Shorts with Remotion: the owner's Content Agent video engine (tech-shorts "box world" scenes,
word-by-word captions), adapted 2 Dec 2026 for our Hindi product Shorts in video/remotion/.

video_pipeline.generate() calls render() when data/automation.json video_pipeline.engine == "remotion" and the
Remotion project is installed (npm ci in video/remotion). It keeps every product rule of the ffmpeg renderer:
  - frame 0 shows the product photo untouched in the product area (vr.BOX), so first_frame_matches() still proves it;
  - "#ad" is on screen for the whole Short (DISCLOSURE_BBOX, outside the product area, 46 px);
  - the "मिलता-जुलता उत्पाद" label shows whenever a similar (not exact) photo is on screen;
  - the voice is the same Piper track and line timings; nothing is said that the script does not say.
Scenes (3-line, 10 s script): 1) hook card over the photo card  2) list: what it is for + listed features (or the
product card with the photo)  3) CTA card over the photo card. The photo is always shown whole (contained on a cream card,
never cropped, no blur bars) and the product card shows the product photo itself, never a generic icon (a diya icon
on a trishul Short, 2 Dec 2026). Any failure -> the caller falls back to the ffmpeg renderer.
"""
import json
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gs_common as gs  # noqa: E402

PROJECT = gs.ROOT / "video" / "remotion"
FPS = 30
DISCLOSURE_BBOX = (850, 34, 1050, 114)     # mirrors DISCLOSURE_BOX in video/remotion/src/Product.tsx
CARD = (60, 400, 1020, 1400)               # photo card (x0, y0, x1, y1), mirrors CARD in Product.tsx
CARD_BG = (255, 248, 231)                  # cream card behind the photo (no blur bars, nothing cropped)
CARD_PAD = 20
DISCLOSURE_FONT = 46
CTA = {("youtube", "hi"): "लिंक चैनल प्रोफाइल में 👆", ("instagram", "hi"): "लिंक बायो में 👆",
       ("youtube", "en"): "Link on the channel profile 👆", ("instagram", "en"): "Link in bio 👆"}


def card_image(src_png, out_png):
    """The WHOLE product photo, contained (never cropped) on a cream card of exactly CARD's size. Owner, 2 Dec 2026:
    the old product area cropped the photo and filled the sides with blur."""
    from PIL import Image, ImageOps
    w, h = CARD[2] - CARD[0], CARD[3] - CARD[1]
    im = Image.open(src_png).convert("RGB")
    fit = ImageOps.contain(im, (w - 2 * CARD_PAD, h - 2 * CARD_PAD))
    card = Image.new("RGB", (w, h), CARD_BG)
    card.paste(fit, ((w - fit.width) // 2, (h - fit.height) // 2))
    card.save(out_png)
    return out_png


def available():
    return (PROJECT / "node_modules" / "remotion").exists() and bool(shutil.which("npx"))


def scenes(lines, f, p, platform, lang, similar):
    """One visual per script line (the script has 4: hook, where, why + features, CTA)."""
    hi = lang == "hi"
    noun = f["noun_hi"] if hi else f["noun_en"].capitalize()
    store = f["store_hi"] if hi else f["store_en"]
    sub = (f"असली उत्पाद {store} पर" if hi else f"Real product on {store}") if similar else \
          (f"{store} पर उपलब्ध" if hi else f"Available on {store}")
    items = []
    if hi:
        import video_script as vs
        if f.get("why_hi"):
            items.append(f["why_hi"])
        feats = [x for x in (f.get("features_hi") or []) if x not in items and x not in (f.get("why_hi") or "")]
        if similar:   # the screen shows a similar item: never list a look (finish, material) it may not have
            feats = [x for x in feats if x not in vs.APPEARANCE]
        items += feats[:2]
    out = []
    for i, ln in enumerate(lines):
        if i == 0:
            out.append({"type": "photo", "headline": ln["text"]})
        elif i == len(lines) - 1:
            out.append({"type": "outro", "headline": CTA.get((platform, lang), CTA[("youtube", lang if lang in ("hi", "en") else "hi")]),
                        "photo": True})
        elif len(items) >= 2:   # 3-line script (10 s): what it is for + listed features on screen, not spoken
            out.append({"type": "list", "items": items[:3]})
        else:
            out.append({"type": "box", "label": noun, "sub": items[0] if items else sub, "photo": True})   # the photo, not an icon
    return out


def durations(timings, total):
    """Frames per line: line i runs from its voice start to the next line's start (line 0 from 0, last to the end)."""
    starts = [0.0] + [s for s, _ in timings[1:]]
    ends = starts[1:] + [total]
    frames = [max(1, round((e - s) * FPS)) for s, e in zip(starts, ends)]
    return frames


def episode(lines, timings, total, f, p, platform, lang, similar, n=0, assets=None, similar_label=None, disclosure="#ad"):
    vis = scenes(lines, f, p, platform, lang, similar)
    frames = durations(timings, total)
    a = assets or {}
    return {"id": str(gs.product_key(p)), "n": n, "title": f.get("noun_hi") or f.get("noun_en"), "fps": FPS, "width": 1080,
            "height": 1920, "style": {"world": "box-world", "palette": "bhakti", "structure": "straight"}, "music": None,
            "voice": a.get("voice"), "bg": a.get("bg"), "product": a.get("product"), "box": list(CARD),
            "similar": similar_label if similar else None, "disclosure": disclosure,
            "lines": [{"text": ln["text"], "visual": v, "durationInFrames": d} for ln, v, d in zip(lines, vis, frames)]}


def overlays(lines, timings, total, lang, similar, similar_label, disclosure="#ad"):
    """Overlay records in the ffmpeg renderer's shape, so video_render.validate_disclosure() checks them the same way."""
    out = [{"kind": "disclosure", "text": disclosure, "font_size": DISCLOSURE_FONT, "bbox": list(DISCLOSURE_BBOX),
            "start": 0.0, "end": total}]
    if similar:
        out.append({"kind": "similar", "text": similar_label, "font_size": 40, "bbox": [240, 1196, 840, 1262],
                    "start": 0.0, "end": total, "scenes": "photo"})
    starts = [0.0] + [s for s, _ in timings[1:]]
    for i, ln in enumerate(lines):
        end = starts[i + 1] if i + 1 < len(starts) else total
        out.append({"kind": "subtitle", "text": ln["text"], "bbox": [70, 1440, 1010, 1640], "font_size": 76,
                    "start": starts[i], "end": end})
    return out


def render(ep, bg_png, box_png, voice_wav, out_mp4, timeout=900, runner=subprocess.run):
    """(ok, detail). Copies the assets into video/remotion/public/run/<id>/ and renders the "Product" composition.
    box_png is the card image from card_image() (the whole photo on the cream card)."""
    if not available():
        return False, "remotion project not installed (npm ci in video/remotion)"
    out_mp4 = Path(out_mp4)
    run_dir = PROJECT / "public" / "run" / out_mp4.stem
    run_dir.mkdir(parents=True, exist_ok=True)
    try:
        shutil.copy(bg_png, run_dir / "bg.png")
        shutil.copy(box_png, run_dir / "box.png")
        shutil.copy(voice_wav, run_dir / "voice.wav")
        rel = f"run/{out_mp4.stem}"
        ep = dict(ep, bg=f"{rel}/bg.png", product=f"{rel}/box.png", voice=f"{rel}/voice.wav")
        props = run_dir / "episode.json"
        props.write_text(json.dumps(ep, ensure_ascii=False))
        cmd = ["npx", "remotion", "render", "src/index.ts", "Product", str(out_mp4.resolve()), f"--props={props.resolve()}",
               "--log=error", "--codec=h264", "--audio-codec=aac"]
        try:
            r = runner(cmd, cwd=PROJECT, capture_output=True, text=True, timeout=timeout)
        except subprocess.TimeoutExpired:
            return False, f"remotion render timed out after {timeout}s"
        if r.returncode != 0 or not out_mp4.exists():
            return False, f"remotion render failed: {((r.stderr or '') + (r.stdout or ''))[-300:]}"
        return True, "ok"
    finally:
        shutil.rmtree(run_dir, ignore_errors=True)
