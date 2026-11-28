#!/usr/bin/env python3
"""One-time YouTube OAuth setup (official installed-app loopback flow). Writes YT_REFRESH_TOKEN to .env.

Before running:
  1. Google Cloud Console → APIs & Services → OAuth consent screen: External, add your Google account
     (the one that owns the YouTube channel) as a Test user.
  2. Credentials → Create credentials → OAuth client ID → Application type "Desktop app".
  3. Put the values in .env (never in chat):  YT_CLIENT_ID=...   YT_CLIENT_SECRET=...
Then run:  python3 scripts/youtube_oauth_setup.py
A browser opens; sign in with the channel's account, pick the Going Social Deals channel and allow access.
The script then shows the channel name/ID and, only after you confirm, saves YT_REFRESH_TOKEN and
YT_CHANNEL_ID to .env (secrets are never printed). Tip: set the OAuth app to "In production" first,
otherwise Google expires the refresh token after 7 days (Testing mode).
"""
import http.server
import secrets
import sys
import threading
import urllib.parse
import webbrowser
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gs_common as gs  # noqa: E402

# youtube.upload for Shorts + youtube (manage) for channel banner/description via channel setup script
SCOPE = "https://www.googleapis.com/auth/youtube.upload https://www.googleapis.com/auth/youtube"


def set_env(key, value):
    p = gs.ROOT / ".env"
    lines = p.read_text().splitlines() if p.exists() else []
    lines = [l for l in lines if not l.startswith(key + "=")] + [f"{key}={value}"]
    p.write_text("\n".join(lines) + "\n")


def main():
    status, missing = gs.integration_status("YT_CLIENT_ID", "YT_CLIENT_SECRET")
    if status != gs.CONFIGURED:
        print(f"Add {', '.join(missing)} to .env first (see the steps at the top of this file).")
        return 1
    result = {}

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            result.update({k: v[0] for k, v in q.items()})
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write("Done. You can close this tab and return to the terminal.".encode())
            threading.Thread(target=self.server.shutdown, daemon=True).start()

        def log_message(self, *a):
            pass

    # port 0 = any free port (Desktop OAuth clients accept any loopback port), so a stale run can't block us
    server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    state, redirect = secrets.token_urlsafe(16), f"http://127.0.0.1:{server.server_address[1]}/"
    url = "https://accounts.google.com/o/oauth2/v2/auth?" + urllib.parse.urlencode({
        "client_id": gs.env("YT_CLIENT_ID"), "redirect_uri": redirect, "response_type": "code",
        "scope": SCOPE, "access_type": "offline", "prompt": "consent", "state": state})
    print("Opening the Google consent page in your browser…")
    webbrowser.open(url)
    server.serve_forever()
    if result.get("state") != state or "code" not in result:
        print(f"Authorization failed: {result.get('error', 'state mismatch or no code')}")
        return 1
    tok = gs.http_json("POST", "https://oauth2.googleapis.com/token",
                       headers={"Content-Type": "application/x-www-form-urlencoded"},
                       body={"code": result["code"], "client_id": gs.env("YT_CLIENT_ID"),
                             "client_secret": gs.env("YT_CLIENT_SECRET"), "redirect_uri": redirect,
                             "grant_type": "authorization_code"})
    if not tok.get("refresh_token"):
        print("Google did not return a refresh token (try again; prompt=consent should force one).")
        return 1
    # Show which channel this login controls; save nothing unless the owner confirms it.
    import json
    import urllib.request
    req = urllib.request.Request("https://www.googleapis.com/youtube/v3/channels?part=snippet,status,statistics&mine=true",
                                 headers={"Authorization": f"Bearer {tok['access_token']}"})
    with urllib.request.urlopen(req, timeout=30) as r:
        items = json.load(r).get("items", [])
    if len(items) != 1:
        print(f"This login has {len(items)} YouTube channels; sign in again and pick the Going Social Deals channel.")
        return 1
    ch = items[0]
    print(f"\nChannel: {ch['snippet']['title']}  ({ch['id']})"
          f"\n  videos: {ch['statistics'].get('videoCount')}  subscribers: {ch['statistics'].get('subscriberCount')}"
          f"  made for kids: {ch['status'].get('madeForKids')}")
    if input("Is this the channel Going Social Shorts should go to? [y/N] ").strip().lower() != "y":
        print("Nothing saved.")
        return 1
    set_env("YT_REFRESH_TOKEN", tok["refresh_token"])
    set_env("YT_CHANNEL_ID", ch["id"])
    print("Saved YT_REFRESH_TOKEN and YT_CHANNEL_ID to .env. Uploads only go to this channel.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
