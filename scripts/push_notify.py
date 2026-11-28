#!/usr/bin/env python3
"""Opt-in browser push for genuinely useful updates only (OneSignal web push, free plan).

Subscribers opt in on the website with a soft prompt (never on page load; docs/growth/snippets/push-optin.*)
and choose topics, which the page stores as OneSignal tags (alerts_price_drops, cat_<category-slug>).

What can trigger a push (first eligible wins, one per run):
  1. price_drop  - a drop in data/price-drops.json for a product whose price_source is "pa-api"
                   (verified prices only; never invented)            -> users tagged alerts_price_drops=1
  2. campaign    - an ACTIVE campaign (scripts/campaigns.py) whose landing page exists -> all subscribers
  3. new_products- >= 2 products newly verified in one category in the last 2 days  -> users tagged cat_<slug>=1
Frequency caps: PUSH_MAX_PER_DAY (default 1) and PUSH_MIN_HOURS between pushes (default 20). Each trigger is
sent at most once (data/push/history.json). Links carry utm_source=push.

Sends only when ENABLE_PUSH=1 AND PUSH_SEND=1 (both default 0) and ONESIGNAL_APP_ID + ONESIGNAL_REST_API_KEY
are set; otherwise it reports what it would send.
Usage: python3 scripts/push_notify.py [--dry-run]
"""
import argparse
import datetime as dt
import re
import sys
import urllib.parse
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gs_common as gs  # noqa: E402

NAME = "push"
HISTORY = gs.DATA / "push" / "history.json"
API = "https://api.onesignal.com/notifications?c=push"


def slug(s):
    return re.sub(r"[^a-z0-9]+", "_", str(s).lower()).strip("_")


def utm(url, kind, day, content):
    base, _, frag = url.partition("#")
    sep = "&" if "?" in base else "?"
    q = urllib.parse.urlencode({"utm_source": "push", "utm_medium": "web_push",
                                "utm_campaign": f"{kind}-{day}", "utm_content": content})
    return f"{base}{sep}{q}" + (f"#{frag}" if frag else "")


def product_url(p, site=None):
    site = site or (gs.ROOT / "deals-site")
    if p.get("asin") and (Path(site) / "p" / f"{p['asin']}.html").exists():
        return f"{gs.SITE_URL}/p/{p['asin']}.html"
    return f"{gs.SITE_URL}/picks.html#{urllib.parse.quote(str(gs.product_key(p)))}"


def _when(p):
    for f in ("verified_at", "discovered_at", "added_at"):
        v = p.get(f)
        if v:
            try:
                return dt.datetime.fromisoformat(str(v)[:19])
            except ValueError:
                continue
    return None


def candidates(products, day, drops=None, camps=None, site=None):
    """Eligible triggers in priority order: [{id, kind, title, body, url, target}]"""
    ok, _ = gs.eligible_products(products)
    by_key = {gs.product_key(p): p for p in ok}
    out = []
    for asin, d in (drops or {}).items():
        p = by_key.get(asin)
        if not p or p.get("price_source") != "pa-api":
            continue  # verified prices only
        old, new = d.get("old"), d.get("new")
        if not (isinstance(old, (int, float)) and isinstance(new, (int, float)) and 0 < new < old):
            continue
        pct = round((old - new) * 100 / old)
        out.append({"id": f"drop:{asin}:{new}", "kind": "price_drop", "title": "Price drop on a pick you follow",
                    "body": f"{p['title'][:70]}: now ₹{new:,} (was ₹{old:,}, {pct}% lower when we checked).",
                    "url": utm(product_url(p, site), "price_drop", day, asin),
                    "target": {"filters": [{"field": "tag", "key": "alerts_price_drops", "relation": "=", "value": "1"}]}})
    for c in camps or []:
        if c.get("status") != "active" or not c.get("page"):
            continue
        if not gs.page_exists(c["page"], site):
            continue
        out.append({"id": f"campaign:{c['id']}", "kind": "campaign", "title": c["name"][:60],
                    "body": "Our handpicked, well-rated picks for it. Prices are on the store page.",
                    "url": utm(f"{gs.SITE_URL}/{c['page']}", "campaign", day, c["id"]),
                    "target": {"included_segments": ["Subscribed Users"]}})
    cutoff = dt.datetime.combine(day, dt.time()) - dt.timedelta(days=2)
    fresh = {}
    for p in ok:
        w = _when(p)
        if w and w >= cutoff:
            fresh.setdefault(p["category"], []).append(p)
    for cat, items in sorted(fresh.items(), key=lambda kv: -len(kv[1])):
        if len(items) < 2:
            continue
        page = gs.CATEGORY_PAGE.get(cat, "picks.html")
        page = page if gs.page_exists(page, site) else "picks.html"
        out.append({"id": f"new:{slug(cat)}:{day}", "kind": "new_products", "title": f"New in {cat}",
                    "body": f"{len(items)} new well-rated picks added, e.g. {items[0]['title'][:60]}.",
                    "url": utm(f"{gs.SITE_URL}/{page}", "new_products", day, slug(cat)),
                    "target": {"filters": [{"field": "tag", "key": f"cat_{slug(cat)}", "relation": "=", "value": "1"}]}})
    return out


def allowed_now(history, now, max_per_day, min_hours):
    sent = [dt.datetime.fromisoformat(v["at"]) for v in history.values() if v.get("status") == "sent"]
    if sum(1 for t in sent if now - t < dt.timedelta(hours=24)) >= max_per_day:
        return False, f"daily cap {max_per_day} reached"
    if sent and now - max(sent) < dt.timedelta(hours=min_hours):
        return False, f"last push under {min_hours}h ago"
    return True, ""


def send(n, app_id, key, opener=None, sleep=None):
    body = {"app_id": app_id, "target_channel": "push", "headings": {"en": n["title"]}, "contents": {"en": n["body"]},
            "web_url": n["url"], **n["target"]}
    kw = {"opener": opener}
    if sleep:
        kw["sleep"] = sleep
    res = gs.http_json("POST", API, body=body, headers={"Authorization": f"Key {key}", "Content-Type": "application/json"}, **kw)
    if res.get("errors") and not res.get("id"):
        raise gs.HttpError(400, str(res.get("errors"))[:200])
    return res.get("id")


def main(argv=None, now=None, opener=None, sleep=None, site=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args(argv)
    now = now or dt.datetime.now()
    day = now.date()
    history = gs.load_json(HISTORY, {})
    products = gs.load_json(gs.DATA / "products.json", [])
    drops = gs.load_json(gs.DATA / "price-drops.json", {})
    try:
        import campaigns
        camps = campaigns.campaigns(day)
    except Exception:
        camps = []
    todo = [c for c in candidates(products, day, drops, camps, site)
            if history.get(c["id"], {}).get("status") != "sent"]  # failed sends may retry next run
    if not todo:
        gs.log(NAME, "nothing worth a push today")
        return 0
    n = todo[0]
    ok, why = allowed_now(history, now, int(gs.env("PUSH_MAX_PER_DAY", "1")), float(gs.env("PUSH_MIN_HOURS", "20")))
    if not ok:
        gs.log(NAME, f"held ({why}): {n['id']}")
        return 0
    live = gs.production_enabled("ENABLE_PUSH") and gs.production_enabled("PUSH_SEND") and not a.dry_run
    status, missing = gs.integration_status("ONESIGNAL_APP_ID", "ONESIGNAL_REST_API_KEY")
    if not live or status != gs.CONFIGURED:
        reason = "dry run" if a.dry_run else ("ENABLE_PUSH/PUSH_SEND off" if status == gs.CONFIGURED
                                             else f"{gs.NOT_CONFIGURED}: {', '.join(missing)}")
        gs.log(NAME, f"would send ({reason}): {n['kind']} | {n['title']} | {n['url']}")
        return 0
    try:
        pid = send(n, gs.env("ONESIGNAL_APP_ID"), gs.env("ONESIGNAL_REST_API_KEY"), opener, sleep)
        history[n["id"]] = {"status": "sent", "at": now.isoformat(timespec="minutes"), "kind": n["kind"],
                            "title": n["title"], "url": n["url"], "notification_id": pid}
        gs.log(NAME, f"sent {n['kind']}: {n['title']}")
    except gs.HttpError as e:
        history[n["id"]] = {"status": "failed", "at": now.isoformat(timespec="minutes"), "kind": n["kind"],
                            "error": f"HTTP {e.status}: {e.body[:200]}"}
        gs.log(NAME, f"push failed: HTTP {e.status}")
    gs.save_json(HISTORY, history)
    return 0


if __name__ == "__main__":
    sys.exit(main())
