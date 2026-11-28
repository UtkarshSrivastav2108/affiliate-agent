#!/usr/bin/env python3
"""Prepare-only Telegram queue: drafts of the next posts, nothing is sent.

Uses the same selection (category rotation over verified, unposted products in products.json)
and the same message format as scripts/telegram_post.py, so the draft equals what the approved
launchd poster (com.goingsocial.telegram-post, 2 posts at 08/11/14/17/20/23 IST) will send next.
Writes data/queues/telegram-YYYY-MM-DD.json (overwritten on rerun: idempotent).
Usage: python3 scripts/telegram_queue.py [--count 12]
"""
import argparse
import datetime as dt
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gs_common as gs  # noqa: E402
import telegram_post as tp  # noqa: E402
from verify_asins import ZERO_COMMISSION  # noqa: E402

SLOTS = ["08:00", "11:00", "14:00", "17:00", "20:00", "23:00"]


def build(count=12, today=None):
    products = gs.load_json(gs.DATA / "products.json", [])
    history = gs.load_json(gs.DATA / "posted.json", [])
    ok, rejected = gs.eligible_products(products)
    eligible_keys = {gs.product_key(p) for p in ok}
    unposted = [p for p in products if tp.key(p) not in set(history) and tp.key(p) in eligible_keys]
    picks = tp.pick_mixed(unposted, products, history, count)
    tag = gs.amazon_tag("telegram")
    drafts = []
    for i, p in enumerate(picks):
        link = tp.link(p, tag)
        warn = None
        if p["category"] == "Electronics" and ZERO_COMMISSION.search(p["title"]) and not p.get("_price_inr"):
            warn = "possible 0% commission (Amazon pays 0% on earphones under ₹3,000; price unknown)"
        drafts.append({"slot": SLOTS[(i // 2) % len(SLOTS)], "product": tp.key(p), "category": p["category"],
                       "title": p["title"], "link_is_ours": gs.is_our_link(link, "telegram"),
                       "warning": warn, "text": tp.message(p, tag)})
    out = {"date": (today or dt.date.today()).isoformat(), "status": "prepared (not sent)",
           "remaining_verified_unposted": len(unposted), "excluded_ineligible": len(rejected), "drafts": drafts}
    gs.save_json(gs.DATA / "queues" / f"telegram-{out['date']}.json", out)
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--count", type=int, default=12)
    q = build(ap.parse_args().count)
    print(f"prepared {len(q['drafts'])} drafts; {q['remaining_verified_unposted']} verified products not yet posted")
    for d in q["drafts"][:6]:
        print(f"  {d['slot']}  [{d['category']}] {d['title'][:60]}" + (f"  ⚠ {d['warning']}" if d["warning"] else ""))
