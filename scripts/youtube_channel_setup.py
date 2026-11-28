#!/usr/bin/env python3
"""Set the YouTube channel banner, description and keywords via the official Data API v3.

What the API can change: banner (channelBanners.insert + channels.update brandingSettings.image),
description, keywords, country. What it CANNOT change (do these in YouTube Studio → Customization):
channel name, handle, profile picture, header links.

Needs the "youtube" scope: re-run scripts/youtube_oauth_setup.py after it was updated to request it.
Usage:
  python3 scripts/youtube_channel_setup.py --check     # show which channel the token controls
  python3 scripts/youtube_channel_setup.py --apply     # upload banner + update description/keywords
"""
import argparse
import json
import sys
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gs_common as gs  # noqa: E402
import auto_video_shorts as v  # noqa: E402

BANNER = gs.ROOT / "brand" / "youtube-banner-2560x1440.png"
DESCRIPTION = ("Hand-picked, well-rated finds from Amazon India for your home, car and devotion: "
               "Shiva paintings, dashboard idols, home decor and more.\n\n"
               "All picks: https://goingsocial-deals.netlify.app\n"
               "Daily picks on Telegram: https://t.me/goingsocial\n\n"
               "Links are affiliate links: I may earn a small commission at no extra cost to you.")
KEYWORDS = '"home decor" "shiva painting" "car dashboard idol" "amazon finds india" "going social deals"'


def api(method, url, token, body=None, ctype="application/json"):
    data = body if isinstance(body, (bytes, type(None))) else json.dumps(body).encode()
    req = urllib.request.Request(url, data=data, method=method,
                                 headers={"Authorization": f"Bearer {token}", "Content-Type": ctype})
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            return json.loads(r.read().decode() or "{}")
    except urllib.error.HTTPError as e:
        err = json.loads(e.read().decode() or "{}").get("error", {})
        reasons = ",".join(x.get("reason", "") for x in err.get("errors", []))
        raise SystemExit(f"YouTube API {e.code} {reasons}: {err.get('message', '')[:200]}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--apply", action="store_true")
    a = ap.parse_args()
    token = v.yt_access_token()
    ch = api("GET", "https://www.googleapis.com/youtube/v3/channels?part=snippet,brandingSettings&mine=true", token)
    items = ch.get("items", [])
    if not items:
        raise SystemExit("No channel found for this Google account.")
    c = items[0]
    print(f"Channel: {c['snippet']['title']} (id {c['id']})")
    if not a.apply:
        return 0
    if not BANNER.exists():
        raise SystemExit(f"Banner missing: {BANNER}")
    up = api("POST", "https://www.googleapis.com/upload/youtube/v3/channelBanners/insert?uploadType=media",
             token, BANNER.read_bytes(), ctype="image/png")
    branding = c.get("brandingSettings", {})
    branding.setdefault("channel", {}).update({"description": DESCRIPTION, "keywords": KEYWORDS, "country": "IN"})
    branding.setdefault("image", {})["bannerExternalUrl"] = up["url"]
    api("PUT", "https://www.googleapis.com/youtube/v3/channels?part=brandingSettings", token,
        {"id": c["id"], "brandingSettings": {"channel": branding["channel"], "image": branding["image"]}})
    print("Banner, description and keywords updated. Name, handle, picture and links: change in YouTube Studio.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
