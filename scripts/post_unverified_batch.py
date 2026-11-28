#!/usr/bin/env python3
"""One-off: post owner's Wishlink picks + all queued (not yet verified) products to Telegram.

Owner asked (29 Nov) to post these without the 3.5-star check. Website stays verified-only.
Safety:
  - every link must carry our Amazon tag, or be the owner's own Wishlink share link;
    anything else is skipped, never posted
  - known-bad ASINs (404 / rated below 3.5 when checked) are skipped
  - already-posted ASINs are skipped; each post is recorded in data/posted.json at once
  - categories rotate; ~4 s between posts (Telegram allows ~20/min per channel)
Usage: python3 scripts/post_unverified_batch.py [--dry-run]
"""
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import telegram_post as tp  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
KNOWN_BAD = {"B0HF1MZGRG", "B0BRKYLG24", "B01LS61WQK", "B08JTYSVB1", "B0H83R7J46",
             "B0D4D1NNGC", "B0C72T4Q3Q", "B09N3ZNHTY"}


def main():
    dry = "--dry-run" in sys.argv
    token, chat, tag = tp.env("TELEGRAM_BOT_TOKEN"), tp.env("TELEGRAM_CHANNEL"), tp.env("AMAZON_TRACKING_ID")
    posted_path = ROOT / "data" / "posted.json"
    posted = json.loads(posted_path.read_text()) if posted_path.exists() else []
    seeds = json.loads((ROOT / "data" / "pending-seeds.json").read_text())
    queue = json.loads((ROOT / "data" / "candidates" / "to-verify.json").read_text())

    items, seen = [], set(posted)
    for p in seeds + queue:
        p.setdefault("store", "amazon")
        a = p.get("asin")
        if a in seen or a in KNOWN_BAD:
            continue
        seen.add(a)
        items.append(p)

    # rotate categories so the channel doesn't get 12 paintings in a row
    by_cat = {}
    for p in items:
        by_cat.setdefault(p["category"], []).append(p)
    ordered = []
    while any(by_cat.values()):
        for c in list(by_cat):
            if by_cat[c]:
                ordered.append(by_cat[c].pop(0))

    sent = skipped = 0
    for p in ordered:
        url = tp.link(p, tag)
        mine = (f"tag={tag}" in url) or (p["store"] == "wishlink" and url.startswith("https://www.wishlink.com/share/"))
        if not mine:
            print(f"SKIP (not our link): {p['asin']} {url}")
            skipped += 1
            continue
        if dry:
            print(f"would post: [{p['category']}] {p['title'][:60]}  -> {url}")
            sent += 1
            continue
        res = tp.send(token, chat, tp.message(p, tag))
        if not res.get("ok"):
            print(f"ERROR {p['asin']}: {res.get('description')}")
            if "Too Many Requests" in str(res.get("description")):
                time.sleep(int(res.get("parameters", {}).get("retry_after", 30)) + 1)
            continue
        posted.append(p["asin"])
        posted_path.write_text(json.dumps(posted, indent=1))
        sent += 1
        print(f"posted {sent}: [{p['category']}] {p['title'][:60]}")
        time.sleep(4)
    print(f"\ndone: {'would post' if dry else 'posted'} {sent}, skipped {skipped}")


if __name__ == "__main__":
    main()
