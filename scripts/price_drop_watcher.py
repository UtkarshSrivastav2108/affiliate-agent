#!/usr/bin/env python3
"""Price-drop watcher (twice daily). Prices come ONLY from Amazon's Product Advertising API 5.0
(the authorized source; it unlocks after 3 qualifying sales). Without PA-API credentials the
watcher reports NOT_CONFIGURED and does nothing: no page scraping.

Per run:
  1. GetItems (≤10 ASINs per request) -> current price + primary image for each Amazon product
  2. append to data/price-history.json; update products.json price_inr/price_source/image_url (pa-api)
  3. genuine drop = current ≤ last verified price × (1 − PRICE_DROP_PCT/100), where the previous price
     is ≤ 3 days old; reject ≤0, >70% drops (suspicious) and stale data
  4. data/price-drops.json drives the homepage "🔥 Price Drop" badge (build_site.py); a drop is removed
     as soon as the price is no longer below the threshold
  5. Telegram alert to @goingsocial once per drop event (old price, new price, % off, affiliate link,
     "price as of" time — Amazon requires the timestamp when showing prices)

Env: PAAPI_ACCESS_KEY, PAAPI_SECRET_KEY, PAAPI_PARTNER_TAG (defaults to AMAZON_TRACKING_ID),
     PRICE_DROP_PCT (default 10), PRICE_ALERTS=1 to send Telegram alerts.
Usage: python3 scripts/price_drop_watcher.py [--dry-run] [--product-id ASIN]
"""
import argparse
import datetime as dt
import hashlib
import hmac
import json
import sys
import urllib.parse
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gs_common as gs  # noqa: E402

NAME = "price-watcher"
HOST, REGION, SERVICE = "webservices.amazon.in", "eu-west-1", "ProductAdvertisingAPI"
PATH = "/paapi5/getitems"
TARGET = "com.amazon.paapi5.v1.ProductAdvertisingAPIv1.GetItems"
HISTORY = gs.DATA / "price-history.json"
DROPS = gs.DATA / "price-drops.json"
MAX_DROP = 0.70
STALE_DAYS = 3


# ---------------------------------------------------------------- PA-API (SigV4)

def _sign(key, msg):
    return hmac.new(key, msg.encode(), hashlib.sha256).digest()


def sigv4_headers(payload, access_key, secret_key, now=None):
    now = now or dt.datetime.now(dt.timezone.utc)
    amz_date, date = now.strftime("%Y%m%dT%H%M%SZ"), now.strftime("%Y%m%d")
    headers = {"content-encoding": "amz-1.0", "content-type": "application/json; charset=utf-8",
               "host": HOST, "x-amz-date": amz_date, "x-amz-target": TARGET}
    signed = ";".join(sorted(headers))
    canonical = "\n".join(["POST", PATH, "", "".join(f"{k}:{headers[k]}\n" for k in sorted(headers)), signed,
                           hashlib.sha256(payload.encode()).hexdigest()])
    scope = f"{date}/{REGION}/{SERVICE}/aws4_request"
    to_sign = "\n".join(["AWS4-HMAC-SHA256", amz_date, scope, hashlib.sha256(canonical.encode()).hexdigest()])
    k = _sign(_sign(_sign(_sign(("AWS4" + secret_key).encode(), date), REGION), SERVICE), "aws4_request")
    sig = hmac.new(k, to_sign.encode(), hashlib.sha256).hexdigest()
    headers["Authorization"] = f"AWS4-HMAC-SHA256 Credential={access_key}/{scope}, SignedHeaders={signed}, Signature={sig}"
    return headers


def paapi_get_items(asins, opener=None):
    status, missing = gs.integration_status("PAAPI_ACCESS_KEY", "PAAPI_SECRET_KEY")
    if status != gs.CONFIGURED:
        raise RuntimeError(f"PA-API {status}: missing {', '.join(missing)}")
    out = {}
    for i in range(0, len(asins), 10):
        payload = json.dumps({"ItemIds": asins[i:i + 10], "PartnerTag": gs.env("PAAPI_PARTNER_TAG") or gs.env("AMAZON_TRACKING_ID"),
                              "PartnerType": "Associates", "Marketplace": "www.amazon.in",
                              "Resources": ["ItemInfo.Title", "Offers.Listings.Price", "Images.Primary.Large"]})
        res = gs.http_json("POST", f"https://{HOST}{PATH}",
                           headers=sigv4_headers(payload, gs.env("PAAPI_ACCESS_KEY"), gs.env("PAAPI_SECRET_KEY")),
                           body=payload.encode(), opener=opener)
        for item in res.get("ItemsResult", {}).get("Items", []):
            listing = (item.get("Offers", {}).get("Listings") or [{}])[0]
            amount = listing.get("Price", {}).get("Amount")
            out[item["ASIN"]] = {"price": amount, "image": item.get("Images", {}).get("Primary", {}).get("Large", {}).get("URL")}
    return out


# ---------------------------------------------------------------- drop logic

def evaluate(key, history, current, now, pct):
    """Return (drop_dict | None, reason). history: list of {"at", "price"} oldest first."""
    if not isinstance(current, (int, float)) or current <= 0:
        return None, "invalid current price"
    if not history:
        return None, "no previous verified price"
    prev = history[-1]
    age = now - dt.datetime.fromisoformat(prev["at"])
    if age.days > STALE_DAYS:
        return None, "previous price is stale"
    old = prev["price"]
    if not old or old <= 0:
        return None, "invalid previous price"
    drop = (old - current) / old
    if drop > MAX_DROP:
        return None, f"suspicious drop {drop:.0%}"
    if drop >= pct / 100:
        return {"key": key, "old": old, "new": current, "pct": round(drop * 100), "at": now.isoformat(timespec="minutes")}, "drop"
    return None, "no qualifying drop"


def alert_text(p, d, link):
    return (f"🔥 <b>Price drop</b>\n\n<b>{p['title']}</b>\n\n"
            f"Was ₹{d['old']:,.0f} → now ₹{d['new']:,.0f} ({d['pct']}% lower)\n"
            f"<i>Price as of {d['at'].replace('T', ' ')} IST; it may change.</i>\n\n"
            f"🛒 <a href=\"{link}\">Check it on Amazon</a>\n\n<i>#ad · affiliate link</i>")


def main(argv=None, fetch=paapi_get_items, send=None, now=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--product-id")
    a = ap.parse_args(argv)
    status, missing = gs.integration_status("PAAPI_ACCESS_KEY", "PAAPI_SECRET_KEY")
    if fetch is paapi_get_items and status != gs.CONFIGURED:
        gs.log(NAME, f"{gs.NOT_CONFIGURED}: PA-API credentials missing ({', '.join(missing)}). "
                     "PA-API unlocks after 3 qualifying sales. No prices fetched, no scraping.")
        return 0
    now = now or dt.datetime.now()
    pct = float(gs.env("PRICE_DROP_PCT", "10"))
    products = gs.load_json(gs.DATA / "products.json", [])
    targets = [p for p in products if p.get("store", "amazon") == "amazon" and p.get("asin")
               and (not a.product_id or p["asin"] == a.product_id)]
    with gs.FileLock("price-watcher"):
        data = fetch([p["asin"] for p in targets])
        hist, drops = gs.load_json(HISTORY, {}), gs.load_json(DROPS, {})
        alerts = gs.History("price-alerts")
        for p in targets:
            k, cur = p["asin"], (data.get(p["asin"]) or {}).get("price")
            d, why = evaluate(k, hist.get(k, []), cur, now, pct)
            if isinstance(cur, (int, float)) and cur > 0:
                hist.setdefault(k, []).append({"at": now.isoformat(timespec="minutes"), "price": cur})
                hist[k] = hist[k][-120:]
                p["price_inr"], p["price_source"], p["price_at"] = cur, "pa-api", now.isoformat(timespec="minutes")
                if (data.get(k) or {}).get("image"):
                    p["image_url"], p["image_source"] = data[k]["image"], "pa-api"
            if d:
                drops[k] = d
                event = f"{k}:{d['new']}"
                link = gs.affiliate_link(p, "telegram")
                if alerts.done(event):
                    gs.log(NAME, f"{k}: drop already alerted")
                elif a.dry_run or not gs.production_enabled("PRICE_ALERTS"):
                    gs.log(NAME, f"DRY RUN alert: {p['title'][:50]} ₹{d['old']}→₹{d['new']} ({d['pct']}%)")
                else:
                    try:
                        res = (send or telegram_send)(alert_text(p, d, link))
                        alerts.record(event, status="published", message_id=res.get("result", {}).get("message_id"))
                    except Exception as e:
                        alerts.record(event, status="failed", error=str(e)[:200])
                        gs.log(NAME, f"{k}: alert failed: {e}")
            elif k in drops and (not isinstance(cur, (int, float)) or cur > drops[k]["old"] * (1 - pct / 100)):
                drops.pop(k)  # drop no longer valid -> badge removed on next build
                gs.log(NAME, f"{k}: drop expired ({why})")
        if not a.dry_run:
            gs.save_json(HISTORY, hist)
            gs.save_json(DROPS, drops)
            gs.save_json(gs.DATA / "products.json", products)
    gs.log(NAME, f"done: checked {len(targets)}, active drops {len(drops)}")
    return 0


def telegram_send(text):
    return gs.http_json("POST", f"https://api.telegram.org/bot{gs.env('TELEGRAM_BOT_TOKEN')}/sendMessage",
                        headers={"Content-Type": "application/x-www-form-urlencoded"},
                        body={"chat_id": gs.env("TELEGRAM_CHANNEL"), "text": text, "parse_mode": "HTML"})


if __name__ == "__main__":
    sys.exit(main())
