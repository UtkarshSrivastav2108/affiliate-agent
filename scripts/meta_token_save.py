#!/usr/bin/env python3
"""Save the Going Social Page token from a user token kept in a private file (no prompt, nothing printed).

Used by the browser-assisted setup (~/GoingSocial/meta-tools): the owner logs into Facebook; the Graph API
Explorer token is extended to a long-lived user token in Meta's Access Token Debugger and written to a chmod-600
temp file. This script reads it, finds the Page by name in /me/accounts, checks the Page token can read the
Page, saves META_PAGE_ID + META_LONG_LIVED_TOKEN (a Page token from a long-lived user token does not expire)
to .env, and deletes the temp file.

Usage: python3 scripts/meta_token_save.py <token-file> [--page "Going Social Deals"]
"""
import argparse
import os
import sys
import urllib.parse
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gs_common as gs  # noqa: E402
import meta_oauth_setup as mos  # noqa: E402


def find_page(pages, name):
    want = name.strip().lower()
    exact = [p for p in pages if p.get("name", "").strip().lower() == want]
    return (exact or [p for p in pages if want in p.get("name", "").lower()] or [None])[0]


def main(argv=None, get=None, set_env=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("token_file")
    ap.add_argument("--page", default="Going Social Deals")
    a = ap.parse_args(argv)
    get = get or mos.get
    set_env = set_env or mos.set_env
    f = Path(a.token_file)
    try:
        user = f.read_text().strip()
    finally:
        try:
            f.unlink()
        except OSError:
            pass
    if not user:
        print("No token in the file.")
        return 1
    try:
        pages = get("me/accounts", access_token=user, fields="id,name,access_token,tasks").get("data", [])
    except gs.HttpError as e:
        print(f"Meta refused /me/accounts (HTTP {e.status}).")
        return 1
    page = find_page(pages, a.page)
    if not page:
        print(f"Page {a.page!r} not found. Pages on this login: {', '.join(p.get('name', '?') for p in pages) or 'none'}")
        return 1
    tasks = set(page.get("tasks") or [])
    try:
        check = get(page["id"], access_token=page["access_token"], fields="id,name,followers_count")
    except gs.HttpError as e:
        print(f"Page token could not read the Page (HTTP {e.status}).")
        return 1
    set_env("META_PAGE_ID", page["id"])
    set_env("META_LONG_LIVED_TOKEN", page["access_token"])
    print(f"Saved META_PAGE_ID ({page['id']}) and META_LONG_LIVED_TOKEN for {check.get('name')}; "
          f"followers {check.get('followers_count', '?')}; can post: {'CREATE_CONTENT' in tasks or not tasks}")
    return 0


if __name__ == "__main__":
    os.umask(0o077)
    sys.exit(main())
