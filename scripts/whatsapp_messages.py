#!/usr/bin/env python3
"""WhatsApp Channel updates, ready to post by hand.

Meta's WhatsApp Business Platform (Cloud API) sends messages to individual users who opted in; we found no
official API for publishing to a WhatsApp *Channel* (only read access for researchers via Meta Content
Library) — see docs/growth/platforms.md. So this script never sends anything: it writes
data/whatsapp/<date>.md with 1–3 Channel updates (text + our product page link with UTM + disclosure) and a
wa.me share link, from the day's content bundles (scripts/content_engine.py). The owner pastes them into the
Channel from the WhatsApp app. No messages to individuals or groups, no adding people anywhere.

Usage: python3 scripts/whatsapp_messages.py [--date YYYY-MM-DD] [--count 3]
"""
import argparse
import datetime as dt
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gs_common as gs  # noqa: E402

NAME = "whatsapp"


def build(day, count=3):
    folder = gs.DATA / "content" / str(day)
    bundles = [gs.load_json(f, {}) for f in sorted(folder.glob("*.json")) if f.stem not in ("collections", "index")]
    bundles = [b for b in bundles if isinstance(b, dict)]
    bundles = [b for b in bundles if b.get("key") and b.get("whatsapp") and (b.get("checks") or {}).get("ok", True)]
    order = gs.load_json(folder / "index.json", {}).get("bundles", [])
    bundles.sort(key=lambda b: order.index(b["key"]) if b["key"] in order else 999)
    seen_cats, picked = set(), []
    for b in bundles:  # vary categories
        if b["category"] not in seen_cats:
            picked.append(b)
            seen_cats.add(b["category"])
        if len(picked) >= count:
            break
    lines = [f"# WhatsApp Channel updates — {day}", "",
             "Post these from the WhatsApp app (Channel → paste). Nothing is sent automatically:",
             "WhatsApp has no official API for posting to Channels.", ""]
    if not picked:
        lines.append("No content bundles for this date yet (run scripts/content_engine.py).")
    for i, b in enumerate(picked, 1):
        lines += [f"## Update {i}: {b['title'][:70]}", "", "```", b["whatsapp"]["text"],
                  "🛍️ पूरी शॉप: https://wishlink.com/formless.realm", "```", "",
                  f"Share link (forward to your own chats only): {b['whatsapp']['share_link']}", ""]
    out = gs.DATA / "whatsapp" / f"{day}.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(lines) + "\n")
    return out, len(picked)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--date")
    ap.add_argument("--count", type=int, default=3)
    a = ap.parse_args(argv)
    day = dt.date.fromisoformat(a.date) if a.date else dt.date.today()
    out, n = build(day, max(1, min(a.count, 3)))
    gs.log(NAME, f"{n} ready-to-post Channel updates -> {out.relative_to(gs.ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
