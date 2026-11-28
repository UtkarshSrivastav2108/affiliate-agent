#!/usr/bin/env python3
"""Shorts review queue: render branded Shorts locally and validate them. Never uploads.

Renders up to --limit videos with auto_video_shorts (branded mode: our own pin image per verified
product, no Amazon images, no prices), copies each into data/videos/review/ and validates
1080x1920, 14.5-15.5 s, H.264 video + audio, file > 100 KB. Results: data/videos/review/review.json.
Products already uploaded (data/history/youtube.json) or already in review are skipped (idempotent).
Usage: python3 scripts/shorts_review.py [--limit 2]
"""
import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gs_common as gs  # noqa: E402
import auto_video_shorts as avs  # noqa: E402

REVIEW = gs.DATA / "videos" / "review"


def probe(path, ffprobe=None):
    ffprobe = ffprobe or (avs.ffmpeg_path() or "ffprobe").replace("ffmpeg", "ffprobe")
    r = subprocess.run([ffprobe, "-v", "error", "-show_entries",
                        "stream=codec_type,codec_name,width,height:format=duration", "-of", "json", str(path)],
                       capture_output=True, text=True)
    return json.loads(r.stdout or "{}")


def validate(path, info):
    problems = []
    streams = info.get("streams", [])
    v = next((s for s in streams if s.get("codec_type") == "video"), None)
    if not v:
        problems.append("no video stream")
    else:
        if (v.get("width"), v.get("height")) != (1080, 1920):
            problems.append(f"size {v.get('width')}x{v.get('height')} (need 1080x1920)")
        if v.get("codec_name") != "h264":
            problems.append(f"codec {v.get('codec_name')}")
    if not any(s.get("codec_type") == "audio" for s in streams):
        problems.append("no audio track")
    dur = float(info.get("format", {}).get("duration") or 0)
    if not 14.5 <= dur <= 15.5:
        problems.append(f"duration {dur:.1f}s")
    if not Path(path).exists() or Path(path).stat().st_size < 100_000:
        problems.append("file missing or too small")
    return problems


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=2)
    a = ap.parse_args(argv)
    REVIEW.mkdir(parents=True, exist_ok=True)
    review = gs.load_json(REVIEW / "review.json", {})
    uploaded = {k.split("|")[0] for k, v in gs.History("youtube").items.items() if v.get("status") == "published"}
    manifest_before = set(gs.load_json(gs.DATA / "videos" / "manifest.json", {}))
    products, _ = gs.eligible_products(gs.load_json(gs.DATA / "products.json", []))
    todo = [p for p in products if gs.product_key(p) not in uploaded and gs.product_key(p) not in review]
    added = 0
    for p in todo[: a.limit]:
        key = gs.product_key(p)
        avs.main(["--mode", "branded", "--limit", "1", "--product-id", key])
        m = gs.load_json(gs.DATA / "videos" / "manifest.json", {}).get(key)
        if not m:
            review[key] = {"status": "render_failed"}
            continue
        src = gs.DATA / "videos" / m["file"]
        dst = REVIEW / m["file"]
        shutil.copy2(src, dst)
        problems = validate(dst, probe(dst))
        meta = gs.load_json(src.with_suffix(".json"), {})
        review[key] = {"file": f"data/videos/review/{m['file']}", "title": meta.get("title"),
                       "description": meta.get("description"), "valid": not problems, "problems": problems,
                       "status": "ready_for_review" if not problems else "invalid", "upload": "not uploaded (review only)"}
        added += 1
    gs.save_json(REVIEW / "review.json", review)
    ready = sum(1 for v in review.values() if v.get("status") == "ready_for_review")
    print(f"review queue: +{added} new, {ready} ready, {len(review)} total"
          + (f" (manifest had {len(manifest_before)} before)" if manifest_before else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
