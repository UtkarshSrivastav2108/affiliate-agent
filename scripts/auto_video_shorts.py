#!/usr/bin/env python3
"""Faceless 15-second vertical Shorts from verified products, with optional YouTube upload.

Eligibility (strict): verified product (3.5★+, available, our affiliate link) AND an image from an
authorized source (`image_url` with `image_source` in pa-api/network-feed/owner) AND a verified price
(`price_inr` with `price_source` in pa-api/network-feed). Amazon images and prices may only come from
PA-API, so Amazon products are skipped until PA-API is connected. Nothing is invented.

Video: 1080x1920, 30 fps, 15 s, Ken Burns zoom/pan on the product image; text (product name, price,
the product's own one-line description, CTA "Link in Description & Bio") is a Pillow PNG overlay.
Output: data/videos/<key>.mp4 + <key>.json; manifest data/videos/manifest.json (skips identical inputs).

YouTube (optional, official Data API v3 resumable upload with OAuth 2.0 refresh token):
  needs YT_CLIENT_ID, YT_CLIENT_SECRET, YT_REFRESH_TOKEN in .env, YOUTUBE_UPLOAD=1, and --upload.
  History in data/history/youtube.json prevents duplicate uploads.

Usage:
  python3 scripts/auto_video_shorts.py --dry-run [--limit 3] [--product-id ASIN]
  python3 scripts/auto_video_shorts.py --limit 1               # render locally
  python3 scripts/auto_video_shorts.py --upload --limit 1      # render + upload (needs activation)
"""
import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gs_common as gs  # noqa: E402

NAME = "video-shorts"
OUT = gs.DATA / "videos"
# Helvetica.ttc has the ₹ glyph (Arial does not): index 1 = Bold, 0 = Regular
FONT_FILE = "/System/Library/Fonts/Helvetica.ttc"
FONT_BOLD, FONT = (FONT_FILE, 1), (FONT_FILE, 0)
W, H, FPS, SECS = 1080, 1920, 30, 15
CTA = "Link in Description & Bio"


def ffmpeg_path():
    return shutil.which("ffmpeg") or ("/opt/homebrew/bin/ffmpeg" if Path("/opt/homebrew/bin/ffmpeg").exists() else None)


def wrap(text, width):
    words, lines, cur = text.split(), [], ""
    for w in words:
        if len(cur) + len(w) + 1 > width:
            lines.append(cur)
            cur = w
        else:
            cur = (cur + " " + w).strip()
    if cur:
        lines.append(cur)
    return "\n".join(lines[:4])


def make_overlay(path, title, price, blurb, cta=CTA, cta_y=None):
    """Render all text onto a transparent 1080x1920 PNG with Pillow (works with any FFmpeg build;
    Homebrew's FFmpeg lacks the drawtext filter). Safe margins: 80 px sides, 160 px top/bottom."""
    try:
        from PIL import Image, ImageDraw, ImageFont
    except ImportError as e:
        raise RuntimeError("Pillow is required for text overlays: python3 -m pip install Pillow") from e
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    f = lambda spec, size: ImageFont.truetype(spec[0], size, index=spec[1])
    bold, reg = f(FONT_BOLD, 64), f(FONT, 46)

    def block(text, font, y, fill, bg, pad=28, spacing=12):
        box = d.multiline_textbbox((0, 0), text, font=font, spacing=spacing, align="center")
        tw, th = box[2] - box[0], box[3] - box[1]
        x = (W - tw) // 2
        d.rounded_rectangle((x - pad, y - pad, x + tw + pad, y + th + pad), radius=24, fill=bg)
        d.multiline_text((x, y - box[1]), text, font=font, fill=fill, spacing=spacing, align="center")
        return y + th + pad * 2

    if title:
        block(wrap(title, 26), bold, 180, "white", (0, 0, 0, 150))
    y = block(price, f(FONT_BOLD, 88), int(H * 0.58), "#FFD84D", (0, 0, 0, 150)) if price else int(H * 0.58)
    if blurb:
        block(wrap(blurb, 34), reg, y + 10, "white", (0, 0, 0, 150), spacing=10)
    if cta:
        block(cta, f(FONT_BOLD, 52 if cta_y else 58), cta_y or H - 300, "white", (233, 0, 138, 242), pad=22)
    im.save(path)
    return path


def build_ffmpeg_cmd(ffmpeg, image, out, overlay_png, fit="cover"):
    """FFmpeg argv: fit the image to 9:16 (cover = crop, contain = pad with brand purple, never stretch),
    Ken Burns zoom/pan, then the text overlay PNG. 15 s, 1080x1920, 30 fps."""
    frames = FPS * SECS
    if fit == "contain":
        # YouTube Shorts covers ~top 13% (controls) and ~bottom 24% (title, channel, buttons) plus a right
        # rail; keep the whole card inside the safe zone: 250 px top, 470 px bottom.
        safe_h = H - 250 - 470
        fitf = (f"scale={W - 140}:{safe_h}:force_original_aspect_ratio=decrease,"
                f"pad={W}:{H}:(ow-iw)/2-30:250:color=0x6f2fa0")
    else:
        fitf = f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H}"
    zmax, zstep = ("1.03", "0.0002") if fit == "contain" else ("1.12", "0.0007")  # text pins: barely zoom
    zoom = (f"{fitf},scale={W * 2}:{H * 2},zoompan=z='min(zoom+{zstep},{zmax})':x='iw/2-(iw/zoom/2)':"
            f"y='ih/2-(ih/zoom/2)':d={frames}:s={W}x{H}:fps={FPS}")
    graph = f"[0:v]{zoom}[bg];[bg][1:v]overlay=0:0,format=yuv420p[v]"
    return [ffmpeg, "-y", "-loop", "1", "-i", str(image), "-loop", "1", "-i", str(overlay_png),
            "-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo", "-filter_complex", graph,
            "-map", "[v]", "-map", "2:a", "-t", str(SECS), "-r", str(FPS), "-c:v", "libx264", "-preset", "medium",
            "-crf", "20", "-c:a", "aac", "-shortest", "-movflags", "+faststart", str(out)]


def download_image(url, dest):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=30) as r:
        ctype = r.headers.get("Content-Type", "")
        if not ctype.startswith("image/"):
            raise ValueError(f"not an image ({ctype})")
        data = r.read(15_000_000)
    if len(data) < 5_000:
        raise ValueError("image too small")
    Path(dest).write_bytes(data)


def input_hash(p):
    keys = ("asin", "url", "title", "price_inr", "image_url", "blurb")
    return hashlib.sha256(json.dumps({k: p.get(k) for k in keys}, sort_keys=True).encode()).hexdigest()[:16]


def metadata(p, branded=False):
    link = gs.destination_for(p, "youtube", f"short-{gs.product_key(p)}")
    t = p["title"]
    if len(t) > 60:
        t = t[:60].rsplit(" ", 1)[0].rstrip(" -,|")
    title = f"{t} #shorts"
    price_line = "" if branded else (f"Price when this video was made: ₹{p['price_inr']:,} "
                                     f"(prices change; check the current price).\n\n")
    desc = (f"{p['title']}\n\n{p.get('blurb', '')}\n\n{price_line}Link to all picks is on the channel profile. Full page: {link}\n"
            f"More picks: {gs.SITE_URL}\n\nAffiliate link: I may earn a small commission at no extra cost to you.\n"
            f"#shorts #homedecor #india")
    return {"title": title, "description": desc, "tags": ["shorts", "home decor", "india"], "link": link}


# ---------------------------------------------------------------- YouTube (official Data API v3)

def yt_access_token(opener=None):
    status, missing = gs.integration_status("YT_CLIENT_ID", "YT_CLIENT_SECRET", "YT_REFRESH_TOKEN")
    if status != gs.CONFIGURED:
        raise RuntimeError(f"YouTube {status}: missing {', '.join(missing)}")
    tok = gs.http_json("POST", "https://oauth2.googleapis.com/token",
                       headers={"Content-Type": "application/x-www-form-urlencoded"},
                       body={"client_id": gs.env("YT_CLIENT_ID"), "client_secret": gs.env("YT_CLIENT_SECRET"),
                             "refresh_token": gs.env("YT_REFRESH_TOKEN"), "grant_type": "refresh_token"},
                       opener=opener)
    return tok["access_token"]


def yt_upload(video_path, meta, opener=None):
    """Resumable upload: POST metadata to get an upload URL, then PUT the file. Returns video id."""
    token = yt_access_token(opener)
    body = json.dumps({"snippet": {"title": meta["title"][:100], "description": meta["description"][:4900],
                                   "tags": meta["tags"], "categoryId": "26"},
                       "status": {"privacyStatus": gs.env("YT_PRIVACY", "public"), "selfDeclaredMadeForKids": False},
                       # affiliate links = paid endorsement disclosure on YouTube
                       "paidProductPlacementDetails": {"hasPaidProductPlacement": True}}).encode()
    size = Path(video_path).stat().st_size
    req = urllib.request.Request(
        "https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&part=snippet,status,paidProductPlacementDetails",
        data=body, method="POST",
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json; charset=UTF-8",
                 "X-Upload-Content-Type": "video/mp4", "X-Upload-Content-Length": str(size)})
    try:
        with (opener or urllib.request.urlopen)(req, timeout=60) as r:
            upload_url = r.headers["Location"]
    except urllib.error.HTTPError as e:
        err = json.loads(e.read().decode() or "{}").get("error", {})
        reasons = ",".join(x.get("reason", "") for x in err.get("errors", []))
        raise RuntimeError(f"YouTube init {e.code} {reasons}: {err.get('message', '')[:200]}") from e
    put = urllib.request.Request(upload_url, data=Path(video_path).read_bytes(), method="PUT",
                                 headers={"Content-Type": "video/mp4", "Content-Length": str(size)})
    with (opener or urllib.request.urlopen)(put, timeout=600) as r:
        return json.loads(r.read().decode())["id"]


# ---------------------------------------------------------------- main

def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--limit", type=int, default=1)
    ap.add_argument("--product-id")
    ap.add_argument("--upload", action="store_true")
    ap.add_argument("--mode", choices=["product", "branded"], default="product",
                    help="product: licensed image + verified price; branded: our own pin image, no price")
    a = ap.parse_args(argv)

    ff = ffmpeg_path()
    if not ff:
        gs.log(NAME, "FFmpeg not found. Install with: brew install ffmpeg  (not installed automatically)")
        return 2
    products = gs.load_json(gs.DATA / "products.json", [])
    if a.product_id:
        products = [p for p in products if gs.product_key(p) == a.product_id]
    branded = a.mode == "branded"
    if branded:
        # Our own pin image per verified product (scripts/build_feed.py); no Amazon images, no prices.
        ok, rejected = gs.eligible_products(products)
        pins = gs.ROOT / "deals-site" / "pins" / "p"
        keep = []
        for p in ok:
            if (pins / f"{p.get('asin')}.png").exists():
                keep.append(p)
            else:
                rejected.append((p, "no branded pin image (run scripts/build_feed.py)"))
        ok = keep
    else:
        ok, rejected = gs.eligible_products(products, need_image=True, need_price=True)
    for p, why in rejected[:10]:
        gs.log(NAME, f"skip {gs.product_key(p)}: {why}")
    if len(rejected) > 10:
        gs.log(NAME, f"... {len(rejected) - 10} more skipped")
    manifest = gs.load_json(OUT / "manifest.json", {})
    history = gs.History("youtube")
    uploaded_products = {k.split("|")[0] for k, v in history.items.items() if v.get("status") == "published"}
    made = 0
    for p in ok:
        if made >= a.limit:
            break
        key = gs.product_key(p)
        if a.upload and key in uploaded_products:
            continue  # each product is uploaded once; don't spend today's slots on it
        h = input_hash(p) + ("b" if branded else "")
        meta = metadata(p, branded=branded)
        out = OUT / f"{key}-{h}.mp4"
        if manifest.get(key, {}).get("hash") == h and out.exists():
            gs.log(NAME, f"{key}: unchanged video exists, not regenerating")
        elif a.dry_run:
            gs.log(NAME, f"DRY RUN would render {out.name}: {p['title'][:50]}" + ("" if branded else f" | ₹{p['price_inr']}"))
        else:
            OUT.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryDirectory() as td:
                if branded:
                    img = pins / f"{p['asin']}.png"
                    overlay = make_overlay(Path(td) / "overlay.png", "", "", "", cta="")
                    fit = "contain"
                else:
                    img = Path(td) / "img"
                    try:
                        download_image(p["image_url"], img)
                    except Exception as e:
                        gs.log(NAME, f"{key}: image download failed ({e}); skipped")
                        continue
                    overlay = make_overlay(Path(td) / "overlay.png", p["title"], f"₹{p['price_inr']:,}", p.get("blurb", ""))
                    fit = "cover"
                r = subprocess.run(build_ffmpeg_cmd(ff, img, out, overlay, fit=fit), capture_output=True, text=True)
                if r.returncode != 0:
                    gs.log(NAME, f"{key}: ffmpeg failed: {r.stderr[-400:]}")
                    continue
            gs.save_json(out.with_suffix(".json"), {**meta, "product": key, "hash": h})
            manifest[key] = {"hash": h, "file": out.name}
            gs.save_json(OUT / "manifest.json", manifest)
            gs.log(NAME, f"rendered {out.name}")
        made += 1
        if a.upload:
            if a.dry_run or not gs.production_enabled("YOUTUBE_UPLOAD"):
                gs.log(NAME, f"{key}: upload skipped (dry run or YOUTUBE_UPLOAD!=1)")
                continue
            hkey = f"{key}|{h}"
            if history.done(hkey):
                gs.log(NAME, f"{key}: already uploaded")
                continue
            try:
                vid = yt_upload(out, meta)
                history.record(hkey, status="published", video_id=vid, url=f"https://youtube.com/shorts/{vid}",
                               privacy=gs.env("YT_PRIVACY", "public"))
                gs.log(NAME, f"{key}: uploaded https://youtube.com/shorts/{vid}")
            except Exception as e:
                history.record(hkey, status="failed", error=str(e)[:300])
                gs.log(NAME, f"{key}: upload failed: {e}")
    gs.log(NAME, f"done: eligible {len(ok)}, processed {made}, skipped {len(rejected)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
