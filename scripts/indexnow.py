#!/usr/bin/env python3
"""IndexNow: tell Bing (and other IndexNow engines) which of our URLs changed after a deploy.

Protocol (indexnow.org / bing.com/indexnow): host a key file <key>.txt at the site root containing the key,
then POST {"host", "key", "keyLocation", "urlList"} to https://api.indexnow.org/indexnow. 200/202 = accepted,
429 = slow down. Google does not use IndexNow (it reads our sitemap via Search Console).

Flow: `key` creates the key once (data/indexnow/state.json) and writes data/indexnow/<key>.txt — the owner's
pipeline copies that file to deals-site/<key>.txt so it is deployed. `submit` (run after a deploy) checks the
key file is live at https://goingsocial-deals.netlify.app/<key>.txt (else NOT_CONFIGURED), diffs
deals-site/sitemap.xml <loc>/<lastmod> against what was submitted before, and submits only new/changed URLs.
Switch: ENABLE_INDEXNOW=1 (default 0).

Usage: python3 scripts/indexnow.py key | submit [--dry-run]
"""
import argparse
import re
import secrets
import sys
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gs_common as gs  # noqa: E402

NAME = "indexnow"
def state_path():
    return gs.DATA / "indexnow" / "state.json"


ENDPOINT = "https://api.indexnow.org/indexnow"


def ensure_key():
    st = gs.load_json(state_path(), {})
    if not st.get("key"):
        st["key"] = secrets.token_hex(16)  # 32 hex chars (protocol allows 8–128 of a-z, A-Z, 0-9, -)
        gs.save_json(state_path(), st)
    f = gs.DATA / "indexnow" / f"{st['key']}.txt"
    if not f.exists():
        f.write_text(st["key"])
    return st["key"], f


def key_live(key, opener=None):
    try:
        req = urllib.request.Request(f"{gs.SITE_URL}/{key}.txt", headers={"User-Agent": "Mozilla/5.0"})
        with (opener or urllib.request.urlopen)(req, timeout=20) as r:
            return r.read().decode("utf-8", "replace").strip() == key
    except Exception:
        return False


def sitemap_urls(path=None):
    text = Path(path or gs.ROOT / "deals-site" / "sitemap.xml").read_text() if Path(path or gs.ROOT / "deals-site" / "sitemap.xml").exists() else ""
    out = {}
    for block in re.findall(r"<url>(.*?)</url>", text, re.S):
        loc = re.search(r"<loc>\s*(.*?)\s*</loc>", block)
        lm = re.search(r"<lastmod>\s*(.*?)\s*</lastmod>", block)
        if loc:
            out[loc.group(1)] = lm.group(1) if lm else ""
    return out


def changed(urls, submitted):
    return [u for u, lm in urls.items() if submitted.get(u) != lm and u.startswith(gs.SITE_URL)]


def payload(key, url_list):
    host = gs.SITE_URL.split("://", 1)[1].split("/")[0]
    return {"host": host, "key": key, "keyLocation": f"{gs.SITE_URL}/{key}.txt", "urlList": url_list[:10000]}


def submit(dry_run=False, opener=None, sitemap=None):
    st = gs.load_json(state_path(), {})
    key = st.get("key")
    if not key:
        return "NOT_CONFIGURED (no key yet: run `indexnow.py key` and deploy the key file)"
    if not gs.production_enabled("ENABLE_INDEXNOW") and not dry_run:
        return "skipped (ENABLE_INDEXNOW is off)"
    if not dry_run and not key_live(key, opener):
        return f"NOT_CONFIGURED (key file {gs.SITE_URL}/{key}.txt is not live yet)"
    urls = sitemap_urls(sitemap)
    todo = changed(urls, st.get("submitted", {}))
    if not todo:
        return "nothing changed since the last submission"
    if dry_run:
        return f"DRY RUN: would submit {len(todo)} URLs"
    try:
        gs.http_json("POST", ENDPOINT, headers={"Content-Type": "application/json; charset=utf-8"},
                     body=payload(key, todo), opener=opener, retries=2)
    except gs.HttpError as e:
        return f"failed: HTTP {e.status} (429 = rate limited, retry tomorrow)"
    st.setdefault("submitted", {}).update({u: urls[u] for u in todo})
    gs.save_json(state_path(), st)
    return f"submitted {len(todo)} URLs"


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["key", "submit"])
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args(argv)
    if a.cmd == "key":
        key, f = ensure_key()
        gs.log(NAME, f"key ready: copy {f.relative_to(gs.ROOT)} to deals-site/{f.name} (served at {gs.SITE_URL}/{f.name})")
        return 0
    gs.log(NAME, submit(a.dry_run))
    return 0


if __name__ == "__main__":
    sys.exit(main())
