#!/usr/bin/env python3
"""Manual review of AI-discovered product candidates. Since 1 Dec 2026 scripts/candidate_auto_review.py does this
automatically twice a day (owner: no manual work); these commands remain only for corrections.

Nothing here fetches Amazon. The owner opens the product in a normal browser, checks it, and records the decision:

  python3 scripts/candidate_review.py list [--limit 20]
  python3 scripts/candidate_review.py approve B0XXXXXXXX --stars 4.2      # rating as shown on Amazon, by a person
  python3 scripts/candidate_review.py reject  B0XXXXXXXX --reason "low rating"

approve -> data/candidates/verified-manual-<date>.json (merged into products.json by the next daily run, which
           still enforces: valid ASIN/title/category, not a duplicate, not known-bad, stars >= MIN_STARS)
reject  -> data/candidates/verified-manual-<date>-rejected.json (never suggested again)
Audio products (earphones, speakers...) are refused: Amazon pays 0% under Rs 3,000 MRP and we can't verify price.
"""
import argparse
import datetime as dt
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gs_common as gs  # noqa: E402

ASIN_RE = re.compile(r"^[A-Z0-9]{10}$")
AUDIO = re.compile(r"earbud|earphone|neckband|headphone|airdopes|\btws\b|speaker|soundbar|audio", re.I)
MIN_STARS = 3.5


def queue_path():
    return gs.DATA / "candidates" / "to-verify.json"


def take(asin):
    q = gs.load_json(queue_path(), [])
    hit = next((p for p in q if p.get("asin") == asin), None)
    if hit:
        gs.save_json(queue_path(), [p for p in q if p.get("asin") != asin])
    return hit


def append(name, item):
    f = gs.DATA / "candidates" / name
    rows = gs.load_json(f, [])
    rows.append(item)
    gs.save_json(f, rows)
    return f


def cmd_list(limit):
    q = gs.load_json(queue_path(), [])
    print(f"{len(q)} candidates waiting for review (newest first). Open each link in your browser:")
    for p in q[:limit]:
        t = p.get("trend") or {}
        print(f"- {p.get('asin')}  {p.get('category', '?')}: {str(p.get('title', ''))[:70]}")
        print(f"    https://www.amazon.in/dp/{p.get('asin')}   trend: {t.get('source', '-')} {str(t.get('detail', ''))[:60]}")
    return 0


def cmd_approve(asin, stars, today=None):
    if not ASIN_RE.match(asin):
        print("invalid ASIN")
        return 2
    if stars < MIN_STARS:
        print(f"rating {stars} is below {MIN_STARS}: use reject instead")
        return 2
    p = take(asin)
    if not p:
        print(f"{asin} is not in the candidate queue")
        return 1
    if p.get("category") == "Electronics" and AUDIO.search(str(p.get("title", ""))):
        append(f"verified-manual-{today or dt.date.today()}-rejected.json", {**p, "reason": "audio: 0% commission risk"})
        print("refused: audio product (0% commission under Rs 3,000 MRP; price can't be verified) -> rejected")
        return 2
    item = {**p, "_stars": stars, "_available": True, "_verified_by": "owner (manual check)",
            "verified_at": dt.datetime.now().isoformat(timespec="minutes"), "store": "amazon"}
    f = append(f"verified-manual-{today or dt.date.today()}.json", item)
    print(f"approved {asin} -> {f.relative_to(gs.ROOT)} (added to the site by the next daily run)")
    return 0


def cmd_reject(asin, reason, today=None):
    p = take(asin)
    if not p:
        print(f"{asin} is not in the candidate queue")
        return 1
    append(f"verified-manual-{today or dt.date.today()}-rejected.json", {**p, "reason": reason or "rejected by owner"})
    print(f"rejected {asin}")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    ls = sub.add_parser("list")
    ls.add_argument("--limit", type=int, default=20)
    ap_ = sub.add_parser("approve")
    ap_.add_argument("asin")
    ap_.add_argument("--stars", type=float, required=True, help="rating shown on Amazon, read by you")
    rj = sub.add_parser("reject")
    rj.add_argument("asin")
    rj.add_argument("--reason", default="")
    a = ap.parse_args(argv)
    if a.cmd == "list":
        return cmd_list(a.limit)
    if a.cmd == "approve":
        return cmd_approve(a.asin.strip().upper(), a.stars)
    return cmd_reject(a.asin.strip().upper(), a.reason)


if __name__ == "__main__":
    sys.exit(main())
