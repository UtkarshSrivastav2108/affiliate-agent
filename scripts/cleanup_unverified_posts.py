#!/usr/bin/env python3
"""Delete Telegram posts of products that FAILED verification (owner-approved 29 Nov 2026).

Message ids: posts were sent in data/posted.json order starting at message 5
(3 = welcome, 4 = pin notice), so posted[i] -> message 5 + i. Verified once by probing that
messages 5..141 exist and 142 does not. The map is saved to data/telegram-message-map.json.

Deleted only when there is clear evidence:
  - verification rejected it: HTTP 404 / not found / currently unavailable / rating below 3.5 or no rating
  - or it is archived as a 0%-commission item (data/archived-products.json)
Never deleted: owner's Wishlink picks (data/pending-seeds.json), items still pending (captcha),
items that passed. Default is a dry run; --apply deletes. Log in data/history/telegram-deletions.json.
"""
import argparse
import json
import sys
import urllib.parse
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gs_common as gs  # noqa: E402

FIRST_ID = 5


def failure_reasons():
    reasons = {}
    for f in (gs.DATA / "candidates").glob("verified-*-rejected.json"):
        for r in gs.load_json(f, []):
            why = str(r.get("reason", ""))
            if any(s in why for s in ("404", "not found", "unavailable", "rating")):
                reasons[r["asin"]] = why
    for p in gs.load_json(gs.DATA / "archived-products.json", []):
        if p.get("_commission_note"):
            reasons[p["asin"]] = p["_commission_note"]
    return reasons


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    a = ap.parse_args(argv)
    posted = gs.load_json(gs.DATA / "posted.json", [])
    msg_map = {k: FIRST_ID + i for i, k in enumerate(posted)}
    gs.save_json(gs.DATA / "telegram-message-map.json", msg_map)
    protected = {p.get("asin") for p in gs.load_json(gs.DATA / "pending-seeds.json", [])}
    reasons = failure_reasons()
    hist = gs.History("telegram-deletions")
    targets = [(k, msg_map[k], reasons[k]) for k in posted if k in reasons and k not in protected]
    token, chat = gs.env("TELEGRAM_BOT_TOKEN"), gs.env("TELEGRAM_CHANNEL")
    deleted = 0
    for asin, mid, why in targets:
        if hist.done(asin):
            continue
        if not a.apply:
            gs.log("tg-cleanup", f"DRY RUN would delete message {mid} ({asin}): {why}")
            continue
        data = urllib.parse.urlencode({"chat_id": chat, "message_id": mid}).encode()
        try:
            with urllib.request.urlopen(f"https://api.telegram.org/bot{token}/deleteMessage", data, timeout=20) as r:
                ok = json.load(r).get("ok")
        except Exception as e:
            ok, why = False, f"{why} | error {e}"
        hist.record(asin, status="published" if ok else "failed", message_id=mid, reason=why)
        deleted += int(bool(ok))
        gs.log("tg-cleanup", f"{'deleted' if ok else 'FAILED'} message {mid} ({asin}): {why}")
    gs.log("tg-cleanup", f"done: candidates {len(targets)}, deleted {deleted}, protected {len(protected)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
