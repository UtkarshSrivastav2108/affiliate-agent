#!/usr/bin/env python3
"""One-time Google Search Console OAuth setup (read-only). Saves GSC_REFRESH_TOKEN + GSC_SITE_URL to .env.

Before running (owner, once):
  1. Google Cloud Console, same project as the YouTube client: APIs & Services → Library →
     "Google Search Console API" → Enable.
  2. Nothing else: this reuses YT_CLIENT_ID / YT_CLIENT_SECRET (Desktop OAuth client) unless
     GSC_CLIENT_ID / GSC_CLIENT_SECRET are set in .env.
Then run:  python3 scripts/gsc_oauth_setup.py
A browser opens: sign in with the Google account that owns the Search Console property for
goingsocial-deals.netlify.app and allow "View Search Console data". The script lists your properties,
you pick one and confirm; only then are the refresh token and property saved. Secrets are never printed.
Scope: https://www.googleapis.com/auth/webmasters.readonly (read-only; cannot change anything in GSC).
"""
import http.server
import json
import secrets
import sys
import threading
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gs_common as gs  # noqa: E402

SCOPE = "https://www.googleapis.com/auth/webmasters.readonly"
SITES_URL = "https://www.googleapis.com/webmasters/v3/sites"


def client():
    cid = gs.env("GSC_CLIENT_ID") or gs.env("YT_CLIENT_ID")
    sec = gs.env("GSC_CLIENT_SECRET") or gs.env("YT_CLIENT_SECRET")
    return cid, sec


def set_env(key, value):
    p = gs.ROOT / ".env"
    lines = p.read_text().splitlines() if p.exists() else []
    lines = [l for l in lines if not l.startswith(key + "=")] + [f"{key}={value}"]
    p.write_text("\n".join(lines) + "\n")


def list_sites(access_token, opener=None):
    req = urllib.request.Request(SITES_URL, headers={"Authorization": f"Bearer {access_token}"})
    with (opener or urllib.request.urlopen)(req, timeout=30) as r:
        return [s for s in json.loads(r.read().decode()).get("siteEntry", [])
                if s.get("permissionLevel") != "siteUnverifiedUser"]


def pick_site(sites, answer):
    """Owner's choice by number; returns the siteUrl or None."""
    try:
        i = int(answer)
    except (TypeError, ValueError):
        return None
    return sites[i - 1]["siteUrl"] if 1 <= i <= len(sites) else None


def main():
    cid, sec = client()
    if not (cid and sec):
        print("Add GSC_CLIENT_ID/GSC_CLIENT_SECRET (or YT_CLIENT_ID/YT_CLIENT_SECRET) to .env first.")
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

    server = http.server.HTTPServer(("127.0.0.1", 0), Handler)  # any free loopback port
    state, redirect = secrets.token_urlsafe(16), f"http://127.0.0.1:{server.server_address[1]}/"
    url = "https://accounts.google.com/o/oauth2/v2/auth?" + urllib.parse.urlencode({
        "client_id": cid, "redirect_uri": redirect, "response_type": "code",
        "scope": SCOPE, "access_type": "offline", "prompt": "consent", "state": state})
    print("Opening the Google consent page in your browser…")
    webbrowser.open(url)
    server.serve_forever()
    if result.get("state") != state or "code" not in result:
        print(f"Authorization failed: {result.get('error', 'state mismatch or no code')}")
        return 1
    tok = gs.http_json("POST", "https://oauth2.googleapis.com/token",
                       headers={"Content-Type": "application/x-www-form-urlencoded"},
                       body={"code": result["code"], "client_id": cid, "client_secret": sec,
                             "redirect_uri": redirect, "grant_type": "authorization_code"})
    if not tok.get("refresh_token"):
        print("Google did not return a refresh token; run again.")
        return 1
    try:
        sites = list_sites(tok["access_token"])
    except urllib.error.HTTPError as e:
        try:
            msg = json.loads(e.read().decode()).get("error", {}).get("message", "")
        except Exception:
            msg = ""
        print(f"Google said HTTP {e.code}: {msg[:300] or e.reason}")
        if e.code == 403 and ("disabled" in msg or "not been used" in msg):
            print("-> The Search Console API is not enabled in this Google Cloud project yet.\n"
                  "   Open https://console.cloud.google.com/apis/library/searchconsole.googleapis.com, pick the SAME\n"
                  "   project as your YouTube client, click Enable, wait 1-2 minutes, then run this again.")
        elif e.code == 403:
            print("-> The signed-in account may not have access to the property. Run again and pick the account\n"
                  "   that owns goingsocial-deals.netlify.app in Search Console.")
        return 1
    if not sites:
        print("This Google account has no verified Search Console properties. Sign in with the owner account.")
        return 1
    for i, s in enumerate(sites, 1):
        print(f"  {i}. {s['siteUrl']}  ({s.get('permissionLevel')})")
    ours = [s for s in sites if "goingsocial-deals" in s["siteUrl"] and s.get("permissionLevel") in ("siteOwner", "siteFullUser")]
    if len(ours) == 1:  # exactly one Going Social Deals property the account owns: use it, no questions
        site = ours[0]["siteUrl"]
        print(f"Using {site}")
    else:
        site = pick_site(sites, input("Number of the Going Social Deals property: ").strip())
        if not site or input(f"Use {site}? [y/N] ").strip().lower() != "y":
            print("Nothing saved.")
            return 1
    set_env("GSC_REFRESH_TOKEN", tok["refresh_token"])
    set_env("GSC_SITE_URL", site)
    print("Saved GSC_REFRESH_TOKEN and GSC_SITE_URL to .env. Run: python3 scripts/seo_gsc_report.py")
    return 0


if __name__ == "__main__":
    sys.exit(main())
