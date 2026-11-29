#!/usr/bin/env python3
"""Copy selected .env values into the Netlify site's FUNCTION environment (Netlify API; value never printed/logged).

Used by the deploy step (scripts/daily_run.py step_deploy) right before `netlify deploy`, so the backup scheduler
(netlify/functions/dispatch.mjs) gets GH_DISPATCH_TOKEN. Failures never block a deploy.
Run by hand:  python3 scripts/netlify_env.py sync
"""
import json
import sys
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gs_common as gs  # noqa: E402

API = "https://api.netlify.com/api/v1"
KEYS = ("GH_DISPATCH_TOKEN",)


def _req(method, path, token, body=None, opener=urllib.request.urlopen):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(API + path, data=data, method=method,
                                 headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"})
    try:
        with opener(req, timeout=30) as r:
            raw = r.read().decode() or "null"
            return r.status, json.loads(raw)
    except urllib.error.HTTPError as e:
        return e.code, None


def sync(keys=KEYS, opener=urllib.request.urlopen, env=gs.env):
    """{key: "set" | "not in .env" | "error <code>"} — values are never returned or printed."""
    token, site = env("NETLIFY_AUTH_TOKEN"), env("NETLIFY_SITE_ID")
    if not (token and site):
        return {k: "skipped (NETLIFY_AUTH_TOKEN/NETLIFY_SITE_ID missing)" for k in keys}
    code, info = _req("GET", f"/sites/{site}", token, opener=opener)
    account = (info or {}).get("account_id") if code == 200 else None
    if not account:
        return {k: f"error {code} reading site" for k in keys}
    out = {}
    for k in keys:
        value = env(k)
        if not value:
            out[k] = "not in .env"
            continue
        # no "scopes": scoped variables need a paid Netlify plan (403 on the free plan); default = all scopes
        body = {"key": k, "values": [{"context": "all", "value": value}]}
        code, _ = _req("PUT", f"/accounts/{account}/env/{k}?site_id={site}", token, body, opener)
        if code == 404:
            code, _ = _req("POST", f"/accounts/{account}/env?site_id={site}", token, [body], opener)
        out[k] = "set" if code in (200, 201) else f"error {code}"
    return out


def fingerprint(keys=KEYS, env=gs.env):
    """Short, non-reversible marker of the synced values (so a new token forces one redeploy)."""
    import hashlib
    return hashlib.sha256("|".join(env(k) or "" for k in keys).encode()).hexdigest()[:12]


if __name__ == "__main__":
    if sys.argv[1:2] == ["sync"]:
        for k, v in sync().items():
            print(f"{k}: {v}")
        sys.exit(0)
    print(__doc__)
    sys.exit(2)
