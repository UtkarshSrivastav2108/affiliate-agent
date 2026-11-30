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
  needs YT_CLIENT_ID, YT_CLIENT_SECRET, YT_REFRESH_TOKEN, YT_CHANNEL_ID in .env, YOUTUBE_UPLOAD=1, and --upload.
  Before each upload: metadata check (#shorts, affiliate disclosure, our link), ffprobe check (15 s,
  1080x1920, audio track), and the token's channel must equal YT_CHANNEL_ID (not made-for-kids).
  After upload the video is read back; if public was requested but YouTube kept it private (unaudited
  API project), data/history/youtube-block.json stops further uploads until the owner removes it.
  History in data/history/youtube.json (status, URL, timestamp, failure reason) prevents duplicates.
  Visuals: our own branded pin images (branded mode) or licensed images; audio: silent track (no music).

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
    f = lambda spec, size: gs.font(size, bold=(spec is FONT_BOLD))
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


RENDER_VERSION = 2  # bump when the video design changes so cached files are re-rendered


def input_hash(p):
    keys = ("asin", "url", "title", "price_inr", "image_url", "blurb")
    data = {k: p.get(k) for k in keys}
    if RENDER_VERSION > 1:
        data["render_version"] = RENDER_VERSION
    return hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()[:16]


def metadata(p, branded=False):
    link = gs.destination_for(p, "youtube", f"short-{gs.product_key(p)}")
    t = p["title"]
    if len(t) > 60:
        t = t[:60].rsplit(" ", 1)[0].rstrip(" -,|")
    title = f"{t} #shorts"
    price_line = "" if branded else (f"Price when this video was made: ₹{p['price_inr']:,} "
                                     f"(prices change; check the current price).\n\n")
    desc = (f"{p['title']}\n\n{p.get('blurb', '')}\n\n{price_line}Link to all picks is on the channel profile. Full page: {link}\n"
            f"More picks: {gs.SITE_URL}\n\n#ad · Affiliate link\n"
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


API = "https://www.googleapis.com/youtube/v3/"
BLOCK = gs.DATA / "history" / "youtube-block.json"  # written when YouTube forces uploads private; owner removes it
DONE_STATES = {"published", "uploaded_unconfirmed", "locked_private"}  # a video exists on YouTube: never re-upload
LAST_UPLOAD = {}  # resource returned by the most recent videos.insert


def _http_reason(e):
    try:
        err = json.loads(e.read().decode() or "{}").get("error", {})
    except Exception:
        return ""
    return ",".join(x.get("reason", "") for x in err.get("errors", [])) + f" {err.get('message', '')[:150]}"


def yt_get(path, token, opener=None):
    req = urllib.request.Request(API + path, headers={"Authorization": f"Bearer {token}"})
    try:
        with (opener or urllib.request.urlopen)(req, timeout=30) as r:
            return json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"YouTube API {e.code} {_http_reason(e)}") from e


def verify_channel(token, opener=None):
    """Refuse to upload unless the token belongs to exactly the channel saved as YT_CHANNEL_ID (set by
    scripts/youtube_oauth_setup.py after the owner confirms it) and the channel is not made-for-kids."""
    want = gs.env("YT_CHANNEL_ID")
    # Owner override (29 Nov 2026: "everything is authorized from my side"): the existing upload-only token is the
    # one that already uploaded to the channel the owner renamed to Going Social Deals. With
    # YT_CHANNEL_CHECK=owner-authorized, an unreadable channel (upload-only scope) is accepted and logged.
    override = gs.env("YT_CHANNEL_CHECK") == "owner-authorized"
    if not want and not override:
        raise RuntimeError("YT_CHANNEL_ID not set: run scripts/youtube_oauth_setup.py (it shows the channel and saves it)")
    try:
        items = yt_get("channels?part=snippet,status&mine=true", token, opener).get("items", [])
    except RuntimeError as e:
        if "insufficient" in str(e).lower():
            if override:
                return "unverified", "channel not readable with upload-only token (owner-authorized override)"
            raise RuntimeError("token cannot read the channel (upload-only scope): re-run scripts/youtube_oauth_setup.py") from e
        raise
    if override and not want and len(items) == 1:
        want = items[0]["id"]  # readable token: lock onto the token's single channel
    if len(items) != 1:
        raise RuntimeError(f"token has {len(items)} channels, expected 1")
    ch = items[0]
    if ch["id"] != want:
        raise RuntimeError(f"token channel {ch['id']} ({ch['snippet'].get('title')}) is not YT_CHANNEL_ID {want}")
    if ch.get("status", {}).get("madeForKids"):
        raise RuntimeError("channel is set as made for kids; affiliate Shorts are not allowed there")
    return ch["id"], ch["snippet"].get("title", "")


def validate_meta(meta):
    """None if the metadata is publishable, else the reason."""
    t, d = meta.get("title", ""), meta.get("description", "")
    if not t or len(t) > 100 or "#shorts" not in t:
        return "title empty, over 100 chars or missing #shorts"
    if len(d) > 5000:
        return "description over 5000 chars"
    if "affiliate link" not in d.lower():   # owner wording: "#ad · affiliate link" (never "commission")
        return "affiliate disclosure missing from description"
    if not str(meta.get("link", "")).startswith(gs.SITE_URL):
        return "destination link is not our site"
    return None


def validate_video(path, run=subprocess.run):
    """None if the file is a 15 s 1080x1920 video with an audio track, else the reason."""
    probe = shutil.which("ffprobe") or "/opt/homebrew/bin/ffprobe"
    if not Path(path).exists():
        return "video file missing"
    size = Path(path).stat().st_size
    if not 50_000 < size < 256_000_000:
        return f"unexpected file size {size}"
    r = run([probe, "-v", "error", "-show_entries", "stream=codec_type,width,height:format=duration",
             "-of", "json", str(path)], capture_output=True, text=True)
    if r.returncode != 0:
        return "ffprobe failed"
    try:
        info = json.loads(r.stdout)
        vids = [s for s in info["streams"] if s.get("codec_type") == "video"]
        dur = float(info["format"]["duration"])
    except (ValueError, KeyError, TypeError):
        return "ffprobe output unreadable"
    if not vids or (vids[0].get("width"), vids[0].get("height")) != (W, H):
        return "not a 1080x1920 vertical video"
    if not any(s.get("codec_type") == "audio" for s in info["streams"]):
        return "no audio track"
    if abs(dur - SECS) > 0.5:
        return f"duration {dur:.1f}s, expected {SECS}s"
    return None


def confirm_upload(vid, token, want_privacy, opener=None):
    """Read the video back from YouTube: (status, actual_privacy, upload_status)."""
    items = yt_get(f"videos?part=status&id={vid}", token, opener).get("items", [])
    if not items:
        return "failed", None, "not found after upload"
    st = items[0].get("status", {})
    up, actual = st.get("uploadStatus"), st.get("privacyStatus")
    if up in ("failed", "rejected", "deleted"):
        return "failed", actual, f"{up} {st.get('failureReason') or st.get('rejectionReason') or ''}".strip()
    if want_privacy == "public" and actual != "public":
        return "locked_private", actual, up  # unaudited API project: YouTube locks API uploads to private
    return "published", actual, up


def yt_upload(video_path, meta, opener=None, token=None):
    """Resumable upload: POST metadata to get an upload URL, then PUT the file. Returns video id."""
    token = token or yt_access_token(opener)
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
        res = json.loads(r.read().decode())
        LAST_UPLOAD.clear()
        LAST_UPLOAD.update(res)  # the inserted video resource (includes status) — used if read-back isn't permitted
        return res["id"]


# ---------------------------------------------------------------- main

def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--limit", type=int, default=1)
    ap.add_argument("--product-id")
    ap.add_argument("--upload", action="store_true")
    ap.add_argument("--mode", choices=["product", "branded", "hindi"], default="product",
                    help="product: licensed image + verified price; branded: our own pin image, no price; "
                         "hindi: the product-visual Hindi-first pipeline (scripts/video_pipeline.py run)")
    a = ap.parse_args(argv)

    if a.mode == "hindi":  # new pipeline: own switch (data/automation.json video_pipeline), own publish gate
        import video_pipeline
        video_pipeline.run(dry_run=a.dry_run, upload=a.upload, cap=a.limit)
        return 0

    if a.mode == "branded":  # OWNER RULE (1 Dec 2026): no pin, reel or Short without a real image; never text cards
        gs.log(NAME, "REFUSED: text-card (branded) Shorts are not allowed (owner rule: every video needs a real image). "
                     "Use --mode hindi (product-visual pipeline). Nothing rendered or uploaded.")
        return 0

    if gs.shorts_paused():
        gs.log(NAME, "PAUSED: static Shorts are paused (data/automation.json shorts_paused; SHORTS_PAUSED=0 resumes). "
                     "Nothing rendered or uploaded.")
        return 0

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
    uploaded_products = {k.split("|")[0] for k, v in history.items.items() if v.get("status") in DONE_STATES}
    auth = {}  # token + verified channel, fetched once per run when the first upload is attempted
    if a.upload and not a.dry_run and gs.production_enabled("YOUTUBE_UPLOAD") and BLOCK.exists():
        gs.log(NAME, f"uploads blocked: {gs.load_json(BLOCK, {}).get('reason', '')} (delete {BLOCK.name} to resume)")
        a.upload = False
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
            if history.items.get(hkey, {}).get("status") in DONE_STATES:
                gs.log(NAME, f"{key}: already uploaded")
                continue
            # Never upload unless render, metadata and channel checks all pass.
            why = validate_meta(meta) or validate_video(out)
            if why:
                history.record(hkey, status="failed", stage="validation", error=why)
                gs.log(NAME, f"{key}: not uploaded, validation failed: {why}")
                continue
            want = gs.env("YT_PRIVACY", "private")
            try:
                if not auth:
                    auth["token"] = yt_access_token()
                    auth["channel"] = verify_channel(auth["token"])
                    gs.log(NAME, f"channel verified: {auth['channel'][1]} ({auth['channel'][0]})")
            except Exception as e:
                history.record(hkey, status="failed", stage="auth/channel", error=str(e)[:300])
                gs.log(NAME, f"{key}: not uploaded, {e}")
                break  # same failure would repeat for every product
            try:
                vid = yt_upload(out, meta, token=auth["token"])
            except Exception as e:
                history.record(hkey, status="failed", stage="upload", error=str(e)[:300])
                gs.log(NAME, f"{key}: upload failed: {e}")
                continue
            url = f"https://youtube.com/shorts/{vid}"
            base = dict(video_id=vid, url=url, privacy_requested=want, channel=auth["channel"][0], title=meta["title"])
            history.record(hkey, status="uploaded_unconfirmed", **base)  # a video exists: never re-upload it
            try:
                status, actual, up = confirm_upload(vid, auth["token"], want)
            except Exception as e:
                st = LAST_UPLOAD.get("status", {}) if LAST_UPLOAD.get("id") == vid else {}
                if not st:
                    gs.log(NAME, f"{key}: uploaded {url} but read-back failed: {e}")
                    continue
                # Upload-only token: use the status YouTube returned with the insert response.
                actual, up = st.get("privacyStatus"), st.get("uploadStatus")
                status = ("failed" if up in ("failed", "rejected", "deleted")
                          else "locked_private" if want == "public" and actual != "public" else "published")
            history.record(hkey, status=status, privacy=actual, upload_status=up, **base)
            if status == "published":
                gs.log(NAME, f"{key}: uploaded {url} (privacy {actual}, {up})")
            elif status == "locked_private":
                reason = (f"YouTube kept {vid} {actual} although {want} was requested: the Google Cloud API project "
                          f"needs the YouTube API compliance audit before API uploads can be public")
                gs.save_json(BLOCK, {"at": history.items[hkey]["at"],"video_id": vid, "reason": reason})
                gs.log(NAME, f"{key}: {reason}. Further uploads blocked.")
                break
            else:
                gs.log(NAME, f"{key}: YouTube reports {url} as failed: {up}")
    gs.log(NAME, f"done: eligible {len(ok)}, processed {made}, skipped {len(rejected)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
