#!/usr/bin/env python3
"""Central coupon distribution coordinator: decides which LIVE coupon goes to which channel, and logs every publication.

Channels (docs/coupons.md "Distribution"):
  telegram   - via the existing bot (scripts/telegram_post.send), only for programs whose approved traffic includes
               messengers; max 1 coupon per run, COUPON_TELEGRAM_DAY_CAP (default 1) per day, inside the channel-wide TELEGRAM_DAILY_CAP; links to OUR coupon page.
               Switch: ENABLE_COUPON_TELEGRAM (on unless "0"). --dry-run previews without sending.
  pinterest  - selected here (max COUPON_PINTEREST_DAY_CAP, default 2 new per day); scripts/build_feed.py adds every
               selected, still-live coupon to feed.xml with our own coupon card image, linking to our coupon page.
  reddit / quora - never posted automatically: community_draft.py may mention a live coupon only when a question names
               the merchant (drafts for manual review).
  youtube    - no per-coupon videos (repetitive, and network/brand images may not be used in videos).

Rules: only coupons that are live (coupons_lib.is_live), one publication per (coupon, platform) unless the offer
materially changed (code, title or expiry), rotate merchants (no brand twice in a row; brands not posted in 3 days first).
Log: data/coupons/publications.json {items: [{coupon_id, platform, signature, content_id, url, published_at,
tracking_source, status, error}], daily: {date: {duplicates_prevented}}}.
Usage: python3 scripts/coupon_distribute.py telegram [--dry-run] | pinterest [--dry-run] | status
"""
import argparse
import datetime as dt
import hashlib
import html
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import coupons_lib as cl  # noqa: E402
import gs_common as gs  # noqa: E402

PUBS = gs.DATA / "coupons" / "publications.json"
SITE_DIR = gs.ROOT / "deals-site"
ROTATE_DAYS = 3


def load(path=None):
    p = path or PUBS
    d = gs.load_json(p, None) or {}
    d.setdefault("_about", "Coupon publications log (scripts/coupon_distribute.py). One row per coupon x platform x offer version.")
    d.setdefault("items", [])
    d.setdefault("daily", {})
    return d


def save(d, path=None):
    gs.save_json(path or PUBS, d)


def signature(c):
    """Changes only when the offer materially changes (code, title or expiry)."""
    return hashlib.sha1(f"{c.get('code') or ''}|{c.get('title') or ''}|{c.get('expiry_date') or ''}".encode()).hexdigest()[:10]


def coupon_url(c, site_dir=None, source=""):
    """Our own coupon page for this coupon (brand page when it exists, else the hub), with the card anchor."""
    site_dir = Path(site_dir or SITE_DIR)
    page = f"coupons/{c['brand']}.html"
    if not (site_dir / page).exists():
        page = "coupons.html"
    utm = f"?utm_source={source}&utm_medium=coupon&utm_campaign={c['id']}" if source else ""
    return f"{gs.SITE_URL}/{page}{utm}#c-{c['id']}"


def published(d, platform, day=None):
    return [p for p in d["items"] if p["platform"] == platform and p["status"] == "published"
            and (day is None or p.get("published_at", "")[:10] == day)]


def channel_ok(c, db, platform):
    camp = cl.by_id(db, "campaigns").get(c.get("campaign"), {})
    if camp.get("coupon_policy") not in ("allowed", "only_supplied"):
        return False
    if platform == "telegram":  # Telegram counts as messenger traffic at the networks: only where the program allows it
        return "messengers" in (camp.get("approved_traffic") or [])
    return True


def choose(db, d, platform, today, day_cap, run_cap):
    """Coupons to publish now on `platform`. Updates the duplicates_prevented counter for today."""
    day = today.isoformat()
    left = max(0, min(run_cap, day_cap - len(published(d, platform, day))))
    done = {(p["coupon_id"], p.get("signature")) for p in published(d, platform)}
    live = [c for c in cl.live_coupons(db, today) if channel_ok(c, db, platform)]
    dupes = sum(1 for c in live if (c["id"], signature(c)) in done)
    if dupes:
        stats = d["daily"].setdefault(day, {})
        stats["duplicates_prevented"] = max(stats.get("duplicates_prevented", 0), dupes)
    todo = [c for c in live if (c["id"], signature(c)) not in done]
    recent_cut = (today - dt.timedelta(days=ROTATE_DAYS)).isoformat()
    recent = {cl.by_id(db, "coupons").get(p["coupon_id"], {}).get("brand") for p in published(d, platform)
              if p.get("published_at", "") >= recent_cut}
    last = published(d, platform)
    last_brand = cl.by_id(db, "coupons").get(last[-1]["coupon_id"], {}).get("brand") if last else None
    todo.sort(key=lambda c: (c["brand"] in recent, c["brand"] == last_brand, not c.get("featured"), c.get("expiry_date") or "9999"))
    out, brands = [], set()
    for c in todo:
        if len(out) >= left:
            break
        if c["brand"] in brands:
            continue  # one coupon per merchant per run
        out.append(c)
        brands.add(c["brand"])
    return out


BUTTON_DEAL = "डील देखें"


def coupon_button(url):
    """Inline button for a coupon post: only our own site's coupon page (it redirects through /go/<id>)."""
    return (BUTTON_DEAL, url) if str(url).startswith(gs.SITE_URL + "/") else None


def telegram_text(c, db, url):
    e = html.escape
    brand = cl.by_id(db, "brands", "slug").get(c["brand"], {}).get("name", c["brand"])
    lines = [f"🏷️ <b>{e(brand)} coupon</b>", e(c["title"])]
    disc = ""
    if c.get("discount_type") == "percent" and c.get("discount_value"):
        disc = f"{c['discount_value']}% off"
    elif c.get("discount_type") == "flat" and c.get("discount_value"):
        disc = f"{cl.fmt_inr(c['discount_value'])} off"
    if disc:
        lines.append(f"💸 {e(disc)}")
    if c.get("code") and c.get("type") in ("code", "tracking_code"):
        lines.append(f"🔑 Code: <code>{e(c['code'])}</code>")
    else:
        lines.append("✅ No code needed")
    if c.get("expiry_date"):
        lines.append(f"⏳ Valid till {dt.date.fromisoformat(c['expiry_date']):%d %b %Y}")
    lines += ["", "👇 डील देखने के लिए नीचे दिए गए बटन पर क्लिक करें", f"👉 <a href=\"{e(url)}\">See the offer and terms</a>", "",
              f"<i>इस लिंक से खरीदने पर हमें कमीशन मिल सकता है। #ad · affiliate link · terms set by {e(brand)}</i>"]
    return "\n".join(lines)


def stamp(today=None):
    """Publication time on the run's date (daily caps count by date)."""
    if today is None or today == dt.date.today():
        return cl.now_iso()
    return f"{today.isoformat()}T12:00:00"


def log(d, c, platform, *, status, content_id=None, url=None, error=None, source=None, today=None):
    d["items"].append({"coupon_id": c["id"], "platform": platform, "signature": signature(c), "content_id": content_id,
                       "url": url, "published_at": stamp(today), "tracking_source": source or platform,
                       "status": status, "error": error})


def run_telegram(dry_run=False, today=None, db=None, pubs_path=None, sender=None, env=gs.env):
    today = today or dt.date.today()
    if env("ENABLE_COUPON_TELEGRAM") == "0":
        return "telegram coupons: off (ENABLE_COUPON_TELEGRAM=0)"
    db = db if db is not None else cl.load()
    d = load(pubs_path)
    import telegram_cap
    if sender is None and not dry_run and telegram_cap.remaining(today) <= 0:
        return f"telegram coupons: skipped (channel daily cap {telegram_cap.daily_cap()} reached)"
    picks = choose(db, d, "telegram", today, int(env("COUPON_TELEGRAM_DAY_CAP") or 1), 1)
    if not picks:
        save(d, pubs_path)
        return "telegram coupons: nothing new to post"
    token, chat = env("TELEGRAM_BOT_TOKEN"), env("TELEGRAM_CHANNEL")
    if not dry_run and not (token and chat):
        return "telegram coupons: TELEGRAM_BOT_TOKEN/TELEGRAM_CHANNEL not set"
    capped = sender is None
    if sender is None:
        import telegram_post
        sender = telegram_post.guarded_send
    notes = []
    for c in picks:
        url = coupon_url(c, source="telegram")
        text = telegram_text(c, db, url)
        if dry_run:
            notes.append(f"would post {c['id']}")
            continue
        try:
            kw = {"kind": "coupon", "key_": c["id"], "today": today, "button": coupon_button(url)} if capped else {}
            r = sender(token, chat, text, preview_url=url.split("#")[0], **kw)
            mid = (r.get("result") or {}).get("message_id")
            post_url = f"https://t.me/{chat.lstrip('@')}/{mid}" if mid and str(chat).startswith("@") else None
            log(d, c, "telegram", status="published", content_id=mid, url=post_url, source="telegram", today=today)
            notes.append(f"posted {c['id']}")
        except Exception as ex:  # noqa: BLE001 - logged; never posts twice by retry storms
            log(d, c, "telegram", status="error", error=str(ex)[:200], today=today)
            notes.append(f"failed {c['id']}: {str(ex)[:80]}")
    if not dry_run:
        save(d, pubs_path)
    return "telegram coupons: " + "; ".join(notes)


def select_pinterest(dry_run=False, today=None, db=None, pubs_path=None, env=gs.env):
    """Mark today's new coupons for the Pinterest RSS feed (build_feed.py renders them). Returns selected coupons."""
    today = today or dt.date.today()
    db = db if db is not None else cl.load()
    d = load(pubs_path)
    picks = choose(db, d, "pinterest", today, int(env("COUPON_PINTEREST_DAY_CAP") or 2), 99)
    for c in picks:
        log(d, c, "pinterest", status="published", content_id=f"gs-coupon-{c['id']}",
            url=coupon_url(c, source="pinterest"), source="pinterest", today=today)
    if not dry_run:
        save(d, pubs_path)
    return picks


def pinterest_feed_coupons(today=None, db=None, pubs_path=None):
    """Still-live coupons ever selected for Pinterest (latest version only)."""
    today = today or dt.date.today()
    db = db if db is not None else cl.load()
    d = load(pubs_path)
    live = {c["id"]: c for c in cl.live_coupons(db, today)}
    out, seen = [], set()
    for p in reversed(published(d, "pinterest")):
        c = live.get(p["coupon_id"])
        if c and c["id"] not in seen and p.get("signature") == signature(c):
            out.append(c)
            seen.add(c["id"])
    return out


def day_stats(day, pubs_path=None):
    d = load(pubs_path)
    rows = [p for p in d["items"] if p.get("published_at", "")[:10] == day]
    by = {}
    for p in rows:
        k = (p["platform"], p["status"])
        by[k] = by.get(k, 0) + 1
    return {"by": by, "duplicates_prevented": d["daily"].get(day, {}).get("duplicates_prevented", 0),
            "failures": [p for p in rows if p["status"] == "error"]}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("channel", choices=["telegram", "pinterest", "status"])
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args(argv)
    if a.channel == "telegram":
        print(run_telegram(a.dry_run))
    elif a.channel == "pinterest":
        picks = select_pinterest(a.dry_run)
        print(f"pinterest coupons selected: {len(picks)}")
    else:
        print(json.dumps(day_stats(dt.date.today().isoformat()), default=str, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
