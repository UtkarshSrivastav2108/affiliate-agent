#!/usr/bin/env python3
"""One-time Meta setup: turn a short-lived user token into a non-expiring Page token and find the IG user id.

Before running (details in docs/growth/meta-setup.md):
  1. Instagram is a Professional account (Business for Stories), linked to the Going Social Facebook Page.
  2. Create a Meta app (type Business) at developers.facebook.com; you are its admin (app role) -> works in
     Development mode for your own Page/IG without App Review.
  3. Put META_APP_ID and META_APP_SECRET in .env yourself (never in chat).
  4. In Graph API Explorer pick the app, add permissions: pages_show_list, pages_read_engagement,
     pages_manage_posts, instagram_basic, instagram_content_publish, instagram_manage_insights
     (business_management if the Page is owned by a Business portfolio), click "Generate Access Token".
Then run:  python3 scripts/meta_oauth_setup.py   and paste that token at the hidden prompt.
It exchanges it for a long-lived token, lists your Pages, and after you confirm the Page + Instagram
account saves META_PAGE_ID, META_IG_USER_ID and META_LONG_LIVED_TOKEN (the Page token) to .env.
Nothing secret is printed.
"""
import getpass
import sys
import urllib.parse
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gs_common as gs  # noqa: E402

API = "https://graph.facebook.com/" + gs.env("META_GRAPH_VERSION", "v26.0")


def set_env(key, value):
    p = gs.ROOT / ".env"
    lines = p.read_text().splitlines() if p.exists() else []
    lines = [l for l in lines if not l.startswith(key + "=")] + [f"{key}={value}"]
    p.write_text("\n".join(lines) + "\n")


def get(path, **params):
    return gs.http_json("GET", f"{API}/{path}?" + urllib.parse.urlencode(params), retries=1)


def main():
    status, missing = gs.integration_status("META_APP_ID", "META_APP_SECRET")
    if status != gs.CONFIGURED:
        print(f"Add {', '.join(missing)} to .env first (see the top of this file).")
        return 1
    short = getpass.getpass("Paste the short-lived user token from Graph API Explorer (hidden): ").strip()
    if not short:
        print("No token entered.")
        return 1
    try:
        long_user = get("oauth/access_token", grant_type="fb_exchange_token", client_id=gs.env("META_APP_ID"),
                        client_secret=gs.env("META_APP_SECRET"), fb_exchange_token=short)["access_token"]
        pages = get("me/accounts", access_token=long_user, fields="id,name,access_token").get("data", [])
    except gs.HttpError as e:
        print(f"Meta refused the request (HTTP {e.status}). Check the app id/secret and token permissions.")
        return 1
    if not pages:
        print("No Facebook Pages found for this login (pages_show_list permission granted?).")
        return 1
    for i, pg in enumerate(pages, 1):
        print(f"  {i}. {pg['name']} ({pg['id']})")
    choice = input("Which Page is Going Social? number: ").strip()
    try:
        page = pages[int(choice) - 1]
    except (ValueError, IndexError):
        print("Nothing saved.")
        return 1
    try:
        ig = get(page["id"], fields="instagram_business_account{id,username}", access_token=page["access_token"])
    except gs.HttpError:
        ig = {}
    iga = ig.get("instagram_business_account") or {}
    print(f"\nPage: {page['name']} ({page['id']})\nInstagram: "
          + (f"@{iga.get('username')} ({iga.get('id')})" if iga else "NOT linked (link it in Accounts Center first)"))
    if input("Save these to .env? [y/N] ").strip().lower() != "y":
        print("Nothing saved.")
        return 1
    set_env("META_PAGE_ID", page["id"])
    set_env("META_LONG_LIVED_TOKEN", page["access_token"])  # Page token from a long-lived user token: no expiry
    if iga.get("id"):
        set_env("META_IG_USER_ID", iga["id"])
    print("Saved META_PAGE_ID, META_LONG_LIVED_TOKEN" + (", META_IG_USER_ID" if iga else "")
          + ". Publishing stays off until ENABLE_META=1 and META_PUBLISH=1.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
