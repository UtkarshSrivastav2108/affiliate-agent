#!/usr/bin/env python3
"""One-time GA4 read access (Google Analytics Data API, scope analytics.readonly). Saves GA4_REFRESH_TOKEN and
GA4_PROPERTY_ID to .env. Reuses the Search Console OAuth client (YT_CLIENT_ID/YT_CLIENT_SECRET, Desktop app) and the
same loopback flow as scripts/gsc_oauth_setup.py. Secrets are never printed.

Before running (owner, once): Google Cloud project -> APIs & Services -> enable "Google Analytics Data API".
Run: python3 scripts/ga4_oauth_setup.py   then: bash scripts/cutover.sh secrets
Sign in with the Google account that has access to the GA4 property (Going Social Deals, 566100170).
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
import ga4_report  # noqa: E402
from gsc_oauth_setup import set_env  # noqa: E402


def main():
    cid = gs.env("GA4_CLIENT_ID") or gs.env("YT_CLIENT_ID")
    sec = gs.env("GA4_CLIENT_SECRET") or gs.env("YT_CLIENT_SECRET")
    if not (cid and sec):
        print("Add YT_CLIENT_ID/YT_CLIENT_SECRET (Desktop OAuth client) to .env first.")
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

    server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    state, redirect = secrets.token_urlsafe(16), f"http://127.0.0.1:{server.server_address[1]}/"
    url = "https://accounts.google.com/o/oauth2/v2/auth?" + urllib.parse.urlencode({
        "client_id": cid, "redirect_uri": redirect, "response_type": "code", "scope": ga4_report.SCOPE,
        "access_type": "offline", "prompt": "consent", "state": state})
    print("Opening the Google consent page in your browser…")
    webbrowser.open(url)
    server.serve_forever()
    if result.get("state") != state or "code" not in result:
        print(f"Authorization failed: {result.get('error', 'state mismatch or no code')}")
        return 1
    tok = gs.http_json("POST", "https://oauth2.googleapis.com/token", headers={"Content-Type": "application/x-www-form-urlencoded"},
                       body={"code": result["code"], "client_id": cid, "client_secret": sec, "redirect_uri": redirect,
                             "grant_type": "authorization_code"})
    if not tok.get("refresh_token"):
        print("Google did not return a refresh token; run again.")
        return 1
    pid = ga4_report.property_id()
    try:  # prove access to the property before saving
        (s, e), _ = ga4_report.last_two_weeks()
        ga4_report.run_report(tok["access_token"], s, e, ["date"], ["sessions"])
    except Exception as ex:  # noqa: BLE001
        print(f"Could not read GA4 property {pid}: {str(ex)[:200]}")
        print("-> Check the Google Analytics Data API is enabled and this account can view the property.")
        return 1
    set_env("GA4_REFRESH_TOKEN", tok["refresh_token"])
    set_env("GA4_PROPERTY_ID", pid)
    print(f"Saved GA4_REFRESH_TOKEN and GA4_PROPERTY_ID ({pid}) to .env. Now run: bash scripts/cutover.sh secrets")
    return 0


if __name__ == "__main__":
    sys.exit(main())
