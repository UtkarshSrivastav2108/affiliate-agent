#!/usr/bin/env python3
"""Product lifecycle layer: data/catalog.json.

One record per product key (ASIN or URL) with a state, timestamp, source and history:
  discovered → pending_verification → verified → approved → published
                                   ↘ rejected            ↘ expired
`products.json` stays the source for the site/feed/Telegram (verified products); this file adds
state tracking on top and never removes data from products.json.

sync() is idempotent: it reads the existing files and only records a transition when the state
actually changes, so running it twice adds nothing.
  products.json            -> verified, or published (channels: site; telegram if posted)
  data/posted.json          -> channel "telegram" on the record; items posted without verification
                               are flagged published_unverified (owner-requested batch, 29 Nov)
  candidates/to-verify.json -> pending_verification
  candidates/*-rejected.json, KNOWN_BAD -> rejected (with reason)
  verified outputs with _available False -> expired
  candidates/earnkaro-to-convert.json -> discovered (awaiting_conversion)
Usage: python3 scripts/catalog.py sync | report
"""
import datetime as dt
import json
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gs_common as gs  # noqa: E402

STATES = ["discovered", "pending_verification", "verified", "approved", "published", "expired", "rejected"]
RANK = {s: i for i, s in enumerate(STATES)}
KNOWN_BAD = {"B0HF1MZGRG": "rating 3.1", "B0BRKYLG24": "404 listing gone", "B01LS61WQK": "404 listing gone",
             "B08JTYSVB1": "404 listing gone", "B0H83R7J46": "rating 3.3", "B0D4D1NNGC": "rating 3.4",
             "B0C72T4Q3Q": "rating 1.0", "B09N3ZNHTY": "rating 2.8"}


def path():
    return gs.DATA / "catalog.json"


def now():
    return dt.datetime.now().isoformat(timespec="seconds")


def load():
    return gs.load_json(path(), {})


def save(cat):
    gs.save_json(path(), cat)


def set_state(cat, key, status, source, note="", force=False, **fields):
    """Record a state change (no-op if unchanged). Without force, never moves a record backwards
    except to rejected/expired (e.g. a published item can expire, a verified one can't become discovered)."""
    assert status in RANK, status
    rec = cat.get(key)
    if rec is None:
        rec = cat[key] = {"key": key, "status": None, "history": [], "channels": {}}
    for k, v in fields.items():
        if v is not None:
            rec[k] = v
    cur = rec.get("status")
    if cur == status:
        return False
    if cur and not force and status not in ("rejected", "expired") and RANK[status] < RANK[cur]:
        return False
    rec["status"], rec["status_at"], rec["source"] = status, now(), source
    rec["history"].append({"status": status, "at": rec["status_at"], "source": source, "note": note})
    return True


def mark_channel(cat, key, channel):
    rec = cat.get(key)
    if rec is not None and channel not in rec["channels"]:
        rec["channels"][channel] = now()
        return True
    return False


def sync():
    cat = load()
    changes = 0
    products = gs.load_json(gs.DATA / "products.json", [])
    posted = gs.load_json(gs.DATA / "posted.json", [])
    posted_set = set(posted)
    on_site = set()
    for p in products:
        k = gs.product_key(p)
        on_site.add(k)
        meta = dict(title=p.get("title"), category=p.get("category"), store=p.get("store", "amazon"),
                    stars=p.get("_stars"), verified_at=p.get("added"))
        changes += set_state(cat, k, "verified", "verify_asins", "3.5★+ and live", **meta)
        changes += mark_channel(cat, k, "site")
        if k in posted_set:
            changes += mark_channel(cat, k, "telegram")
        changes += set_state(cat, k, "published", "build_site", "on site (and Telegram if posted)")
    for p in gs.load_json(gs.DATA / "candidates" / "to-verify.json", []):
        k = gs.product_key(p)
        if k in on_site:
            continue
        changes += set_state(cat, k, "pending_verification", "research-agent", "queued for verify_asins",
                             title=p.get("title"), category=p.get("category"), store=p.get("store", "amazon"))
    for f in sorted((gs.DATA / "candidates").glob("*-rejected.json")):
        for r in gs.load_json(f, []):
            if r.get("asin") and r["asin"] not in on_site:
                st = "expired" if "unavailable" in r.get("reason", "") else "rejected"
                changes += set_state(cat, r["asin"], st, f.name, r.get("reason", ""), title=r.get("title"))
    for a, why in KNOWN_BAD.items():
        changes += set_state(cat, a, "rejected", "verify_asins (29 Nov)", why)
    for p in gs.load_json(gs.DATA / "candidates" / "earnkaro-to-convert.json", []):
        k = p["url"]
        changes += set_state(cat, k, "discovered", "research-agent (Meesho/Flipkart)", "awaiting EarnKaro conversion",
                             title=p.get("title"), category=p.get("category"), store=p.get("store"))
        cat[k]["awaiting_conversion"] = not p.get("affiliate_url")
    for k in posted:  # Telegram posts of items that never passed verification
        rec = cat.get(k)
        if rec is None:
            changes += set_state(cat, k, "pending_verification", "posted.json", "posted before verification")
            rec = cat[k]
        changes += mark_channel(cat, k, "telegram")
        unverified = rec["status"] not in ("verified", "approved", "published")
        if rec.get("published_unverified") != unverified:
            rec["published_unverified"] = unverified
            changes += 1
    save(cat)
    return changes


def summary(cat=None):
    cat = cat if cat is not None else load()
    by = Counter(r["status"] for r in cat.values())
    return {"total": len(cat), **{s: by.get(s, 0) for s in STATES},
            "telegram_published_unverified": sum(1 for r in cat.values() if r.get("published_unverified")),
            "awaiting_conversion": sum(1 for r in cat.values() if r.get("awaiting_conversion"))}


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "report"
    if cmd == "sync":
        print(f"catalog sync: {sync()} change(s)")
    print(json.dumps(summary(), indent=1))
