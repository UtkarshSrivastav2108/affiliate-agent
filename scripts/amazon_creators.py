#!/usr/bin/env python3
"""Amazon Creators API (successor of PA-API 5): official product image URLs for our Amazon products.

Rules this module follows (Associates Operating Agreement / Creators API):
  - Images come ONLY from the API response (images.primary.large) and are shown from Amazon's own URL.
    Nothing is downloaded, screenshotted, proxied or stored as a file.
  - The URL itself is cached for at most 24 hours (CACHE_HOURS) in data/amazon-image-cache.json and refreshed
    through the API; expired entries are dropped on every run and are never served.
  - Not usable until the Associates account qualifies (Amazon: ~10 qualifying sales in the last 30 days) and the
    owner adds the credentials from Associates Central -> Tools -> Creators API:
        python3 scripts/set_key.py AMAZON_CREATORS_CLIENT_ID
        python3 scripts/set_key.py AMAZON_CREATORS_CLIENT_SECRET
    Until then every call reports NOT_CONFIGURED and the site keeps its other image sources; publishing never blocks.

Documented endpoints (affiliate-program.amazon.in/creatorsapi/docs, "Using cURL"; India uses the EU region):
  token     POST https://api.amazon.co.uk/auth/o2/token  {"grant_type":"client_credentials","client_id","client_secret",
            "scope":"creatorsapi::default"}
  GetItems  POST https://creatorsapi.amazon/catalog/v1/getItems  headers Authorization: Bearer <token>,
            x-marketplace: www.amazon.in; body itemIds (<=10), itemIdType "ASIN", marketplace, partnerTag, resources.
Override with AMAZON_CREATORS_TOKEN_URL / AMAZON_CREATORS_MARKETPLACE if Amazon's credential page says otherwise.

Run:  python3 scripts/amazon_creators.py refresh      # morning run (images step); no-op until configured
"""
import datetime as dt
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gs_common as gs  # noqa: E402

CACHE = gs.DATA / "amazon-image-cache.json"
CACHE_HOURS = 24
TOKEN_URL = "https://api.amazon.co.uk/auth/o2/token"
GETITEMS_URL = "https://creatorsapi.amazon/catalog/v1/getItems"
MARKETPLACE = "www.amazon.in"
BATCH = 10
RESOURCES = ["images.primary.large"]
AMAZON_IMAGE_HOSTS = ("m.media-amazon.com", "images-na.ssl-images-amazon.com", "images-eu.ssl-images-amazon.com")


def status():
    return gs.integration_status("AMAZON_CREATORS_CLIENT_ID", "AMAZON_CREATORS_CLIENT_SECRET")


def utcnow():
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0)


def load(now=None):
    """Cache without expired entries (expired URLs are never served)."""
    now = now or utcnow()
    d = gs.load_json(CACHE, {})
    items = d.get("items", {}) if isinstance(d, dict) else {}
    return {k: v for k, v in items.items() if isinstance(v, dict) and str(v.get("expires_at", "")) > now.isoformat()}


def save(items):
    gs.save_json(CACHE, {"_about": f"Amazon Creators API image URLs, cached at most {CACHE_HOURS} h then refreshed "
                                   "(scripts/amazon_creators.py). URLs only; no image files are stored.",
                         "items": items})


def cached_image(asin, now=None):
    """{"url","width","height","expires_at"} if a fresh API image URL exists for this ASIN, else None."""
    return load(now).get(asin)


def token(http=gs.http_json):
    r = http("POST", gs.env("AMAZON_CREATORS_TOKEN_URL") or TOKEN_URL, headers={"Content-Type": "application/json"},
             body=json.dumps({"grant_type": "client_credentials", "client_id": gs.env("AMAZON_CREATORS_CLIENT_ID"),
                              "client_secret": gs.env("AMAZON_CREATORS_CLIENT_SECRET"),
                              "scope": "creatorsapi::default"}).encode(), timeout=30)
    return r["access_token"]


def _items(obj):
    """Find every {asin, images} object in a response (robust to the exact envelope)."""
    if isinstance(obj, dict):
        if obj.get("asin") and isinstance(obj.get("images"), dict):
            yield obj
        for v in obj.values():
            yield from _items(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from _items(v)


def get_items(asins, tok, http=gs.http_json, tag=None):
    market = gs.env("AMAZON_CREATORS_MARKETPLACE") or MARKETPLACE
    body = {"itemIds": list(asins)[:BATCH], "itemIdType": "ASIN", "marketplace": market,
            "partnerTag": tag or gs.amazon_tag("web") or gs.env("AMAZON_TRACKING_ID"), "resources": RESOURCES}
    r = http("POST", GETITEMS_URL, headers={"Authorization": f"Bearer {tok}", "Content-Type": "application/json",
                                            "x-marketplace": market}, body=json.dumps(body).encode(), timeout=30)
    out = {}
    for it in _items(r):
        large = ((it.get("images") or {}).get("primary") or {}).get("large") or {}
        url = large.get("url") or ""
        if url.startswith("https://") and any(h in url for h in AMAZON_IMAGE_HOSTS):
            out[it["asin"]] = {"url": url, "width": large.get("width"), "height": large.get("height")}
    return out


def refresh(products, http=gs.http_json, now=None, sleep=time.sleep):
    """Refresh image URLs for Amazon products whose cache entry is missing or older than 24 h. Never raises."""
    st, missing = status()
    if st != gs.CONFIGURED:
        save(load(now))  # still purge expired entries
        return {"status": "NOT_CONFIGURED", "missing": missing, "fresh": 0, "fetched": 0}
    now = now or utcnow()
    items = load(now)
    want = [gs.product_key(p) for p in products if p.get("store", "amazon") == "amazon"
            and gs.product_key(p) not in items and len(str(gs.product_key(p))) == 10]
    fetched, errors = 0, []
    try:
        tok = token(http)
    except Exception as e:  # noqa: BLE001
        save(items)
        return {"status": "ERROR", "error": f"token: {str(e)[:160]}", "fresh": len(items), "fetched": 0}
    for i in range(0, len(want), BATCH):
        batch = want[i:i + BATCH]
        for attempt in range(3):  # bounded retry with backoff for temporary errors
            try:
                got = get_items(batch, tok, http)
                break
            except Exception as e:  # noqa: BLE001
                got = None
                if attempt == 2:
                    errors.append(f"{batch[0]}..: {str(e)[:120]}")
                else:
                    sleep(2 ** attempt)
        for asin, img in (got or {}).items():
            items[asin] = {**img, "fetched_at": now.isoformat(),
                           "expires_at": (now + dt.timedelta(hours=CACHE_HOURS)).isoformat()}
            fetched += 1
        sleep(1)
    save(items)
    return {"status": "ok" if not errors else "PARTIAL", "fresh": len(items), "fetched": fetched, "errors": errors}


def main(argv=None):
    argv = argv if argv is not None else sys.argv[1:]
    products, _ = gs.eligible_products(gs.load_json(gs.DATA / "products.json", []))
    r = refresh(products)
    if r["status"] == "NOT_CONFIGURED":
        print("Creators API: NOT_CONFIGURED (needs the Associates account to qualify, then "
              f"{', '.join(r['missing'])} via scripts/set_key.py). Other image sources stay in use.")
    else:
        print(f"Creators API: {r['status']} - {r['fetched']} image URLs fetched, {r['fresh']} fresh (<24 h)"
              + (f"; errors: {r['errors'][:3]}" if r.get("errors") else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
