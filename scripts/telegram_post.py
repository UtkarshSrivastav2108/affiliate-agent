#!/usr/bin/env python3
"""Post the next unposted products from data/products.json to the Telegram channel.

Keeps track of what was already posted in data/posted.json, so each run posts
only new items. Spaced out on purpose: posting 70 items at once would annoy
subscribers and look like spam.

Products are picked round-robin across categories (Shiva art, home decor,
electronics, kitchen, ...) continuing from the category of the last post, so
consecutive posts vary. Use --order file to post in products.json order.
Credentials come from .env, or from environment variables (GitHub Actions).

Run:  python3 scripts/telegram_post.py --count 3
"""
import argparse
import datetime
import json
import os
import time
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data" / "products.json"
POSTED = ROOT / "data" / "posted.json"
SITE = "https://goingsocial-deals.netlify.app"
ICONS = {
    "Shiva Paintings": "🔱", "Deity Paintings": "🖼️", "Car Dashboard Idols": "🚗",
    "Keychains": "🔑", "Devotional": "📿", "Electronics": "🎧", "Home & Kitchen": "🍳",
    "Personal Care": "🪒", "Car Accessories": "🛞", "Gifts & Decor": "🎁",
    "Fashion": "👜", "Beauty": "💄", "Home Decor": "🪴",
}
# Category rotation for --order mix. Categories not listed rotate in after these.
ROTATION = [
    "Shiva Paintings", "Home Decor", "Electronics", "Home & Kitchen", "Car Dashboard Idols",
    "Personal Care", "Deity Paintings", "Gifts & Decor", "Keychains", "Devotional",
    "Car Accessories", "Fashion", "Beauty",
]


def env(key):
    """Value from the project .env if present, else from the environment."""
    path = ROOT / ".env"
    if path.exists():
        for line in path.read_text().splitlines():
            if line.startswith(key + "="):
                return line.split("=", 1)[1].strip()
    if os.environ.get(key):
        return os.environ[key]
    raise SystemExit(f"{key} missing in .env and environment")


def env_optional(key_name):
    try:
        return env(key_name)
    except SystemExit:
        return ""


def key(p):
    return p.get("asin") or p.get("url")


def pick_mixed(unposted, products, history, n):
    """Next n products, one category at a time, continuing after the last posted category."""
    by_cat = {}
    for p in unposted:
        by_cat.setdefault(p["category"], []).append(p)
    order = ROTATION + [c for c in by_cat if c not in ROTATION]
    cats = [c for c in order if c in by_cat]
    cat_of = {key(p): p["category"] for p in products}
    last = next((cat_of[k] for k in reversed(history) if k in cat_of), None)
    if last in order:
        start = next((i for i, c in enumerate(cats) if order.index(c) > order.index(last)), 0)
        cats = cats[start:] + cats[:start]
    picked = []
    while len(picked) < n and any(by_cat.values()):
        for c in cats:
            if by_cat[c] and len(picked) < n:
                picked.append(by_cat[c].pop(0))
    return picked


def link(p, tag):
    if p.get("store", "amazon") == "amazon":
        return f"https://www.amazon.in/dp/{p['asin']}?tag={urllib.parse.quote(tag)}"
    return p["url"]


def esc(s):
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


BUTTON_PRODUCT = "उत्पाद देखें"
CTA_HI = "उत्पाद देखने के लिए नीचे दिए गए बटन पर क्लिक करें"
SHARE_HI = "किसी के काम आए तो यह पोस्ट उन्हें भेज दीजिए।"
DISCLOSURE_HI = "#ad"  # owner (30 Nov 2026): no commission sentence; the short ad label stays (Amazon/ASCI rules)


def lead_hi(p):
    """Hindi lead line from the product's type only (deterministic, no invented facts)."""
    try:
        import video_script
        f = video_script.facts(p)
    except Exception:  # noqa: BLE001
        f = None
    store = p.get("store", "amazon")
    store_hi = {"amazon": "अमेज़न", "wishlink": "अमेज़न", "flipkart": "फ्लिपकार्ट", "meesho": "मीशो"}.get(store, "स्टोर")
    if f:
        return f"{f['noun_hi']} — आज की कीमत और पूरी जानकारी {store_hi} पर देखें।"
    return f"आज की कीमत और पूरी जानकारी {store_hi} पर देखें।"


def message(p, tag):
    """Hindi-first post: product name as-is, Hindi lead + CTA + disclosure. The tracked link sits in the
    inline button "उत्पाद देखें" (send(..., button=...)) and stays in the text as a fallback for old clients."""
    s = p.get("store", "amazon")
    store = p.get("store_name") or {"amazon": "Amazon", "wishlink": "Amazon", "flipkart": "Flipkart", "meesho": "Meesho"}.get(s) or s.title()
    return (
        f"{ICONS.get(p['category'], '🏷️')} <b>{esc(p['title'])}</b>\n\n"
        f"{esc(lead_hi(p))}\n\n"
        f"👇 {CTA_HI}\n"
        f"🛒 <a href=\"{link(p, tag)}\">{store} पर देखें</a>\n\n"
        f"{SHARE_HI}\n\n"
        f"<i>{DISCLOSURE_HI} · affiliate link</i>"
    )


def product_button(p, tag):
    """("उत्पाद देखें", url) only for a validated affiliate URL that keeps our tracking tag; else None."""
    import gs_common as gs
    url = link(p, tag)
    if not url or not gs.is_our_link(url, "telegram"):
        return None
    if p.get("store", "amazon") == "amazon" and f"tag={urllib.parse.quote(tag)}" not in url:
        return None
    return (BUTTON_PRODUCT, url)


def preview_options(preview_url=None):
    """Telegram builds the link preview (title + product photo) itself from the store page; we never
    download or host the store's images. Large media, shown above the text, for the product's own link."""
    opts = {"is_disabled": False, "prefer_large_media": True, "show_above_text": True}
    if preview_url:
        opts["url"] = preview_url
    return opts


def reply_markup(button):
    """Inline URL button {"inline_keyboard": [[{"text", "url"}]]} for (label, https url), else None."""
    if not button:
        return None
    label, url = button
    if not (label and str(url).startswith("https://")):
        raise ValueError("inline button needs a label and an https URL")
    return {"inline_keyboard": [[{"text": label, "url": url}]]}


def send(token, chat, text, preview_url=None, button=None):
    fields = {"chat_id": chat, "text": text, "parse_mode": "HTML",
              "link_preview_options": json.dumps(preview_options(preview_url))}
    markup = reply_markup(button)
    if markup:
        fields["reply_markup"] = json.dumps(markup, ensure_ascii=False)
    data = urllib.parse.urlencode(fields).encode()
    with urllib.request.urlopen(f"https://api.telegram.org/bot{token}/sendMessage", data, timeout=30) as r:
        return json.load(r)


def guarded_send(token, chat, text, preview_url=None, kind="product", key_="", today=None, button=None):
    """send() behind the shared daily cap for our channel (scripts/telegram_cap.py): claim first, release if the
    API call fails. Raises telegram_cap.CapReached when today's posts are used up."""
    import telegram_cap
    telegram_cap.claim(kind, key_ or text[:40], today=today)
    try:
        res = send(token, chat, text, preview_url=preview_url, button=button)
    except Exception:
        telegram_cap.release(kind, key_ or text[:40], today=today)
        raise
    if not res.get("ok"):
        telegram_cap.release(kind, key_ or text[:40], today=today)
    return res


REPOST_DAYS = 14
TIMES = ROOT / "data" / "history" / "telegram-times.json"  # key -> {"at": last post, "message_ids": [...]}


def pool_queue(products, history, times, n, today=None):
    """Up to n products from today's data/pool/<date>.json, in pool order: never-posted first, then
    products whose last post is at least REPOST_DAYS old. Pool items are verified already; we re-check
    that each is still in products.json (eligible) before posting."""
    today = today or datetime.date.today()
    pool = json.loads((ROOT / "data" / "pool" / f"{today}.json").read_text()) if \
        (ROOT / "data" / "pool" / f"{today}.json").exists() else {}
    by_key = {key(p): p for p in products}
    posted = set(history)
    fresh, repost = [], []
    for item in pool.get("items", []):
        p = by_key.get(item.get("key"))
        if not p:
            continue
        if key(p) not in posted:
            fresh.append(p)
            continue
        last = (times.get(key(p)) or {}).get("at") or "2026-11-29"  # posts before timestamps existed
        if (today - datetime.date.fromisoformat(last[:10])).days >= REPOST_DAYS:
            repost.append(p)
    return (fresh + repost)[:n]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--count", type=int, default=1)
    ap.add_argument("--gap", type=float, default=3.0, help="seconds between posts in one run")
    ap.add_argument("--order", choices=["mix", "file"], default="mix",
                    help="mix: round-robin by category (default); file: products.json order")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()

    # Channel-specific Amazon tracking ID (e.g. a "-21" ID made just for Telegram) if configured,
    # so the Associates report shows Telegram clicks/orders separately. Falls back to the main tag.
    token, chat = env("TELEGRAM_BOT_TOKEN"), env("TELEGRAM_CHANNEL")
    tag = env_optional("AMAZON_TAG_TELEGRAM") or env("AMAZON_TRACKING_ID")
    products = json.loads(DATA.read_text())
    history = json.loads(POSTED.read_text()) if POSTED.exists() else []  # oldest first, one entry per message
    times = json.loads(TIMES.read_text()) if TIMES.exists() else {}
    unposted = [p for p in products if key(p) not in set(history)]
    queue = pool_queue(products, history, times, a.count)  # today's daily pool first (new, then 14-day reposts)
    if len(queue) < a.count:
        rest = [p for p in unposted if p not in queue]
        if a.order == "mix":
            queue += pick_mixed(rest, products, history, a.count - len(queue))
        else:
            queue += rest[: a.count - len(queue)]
    if not queue:
        print("Nothing new to post.")
        return
    for i, p in enumerate(queue):
        text = message(p, tag)
        if a.dry_run:
            print(text, "\n---")
            continue
        import telegram_cap
        button = product_button(p, tag)
        if not button:
            print(f"skipped (affiliate link failed validation): {p['title'][:60]}")
            continue
        try:
            res = guarded_send(token, chat, text, preview_url=link(p, tag), kind="product", key_=key(p), button=button)
        except telegram_cap.CapReached as e:
            print(f"{e}; {len(queue) - i} product(s) left for another day")
            break
        if not res.get("ok"):
            raise SystemExit(f"Telegram error: {res.get('description')}")
        history.append(key(p))
        POSTED.write_text(json.dumps(history, indent=1) + "\n")
        t = times.setdefault(key(p), {"message_ids": []})
        t["at"] = datetime.datetime.now().isoformat(timespec="minutes")
        t["message_ids"].append(res.get("result", {}).get("message_id"))
        TIMES.write_text(json.dumps(times, indent=1) + "\n")
        print(f"posted: {p['title'][:60]}")
        if i < len(queue) - 1:
            time.sleep(a.gap)


if __name__ == "__main__":
    main()
