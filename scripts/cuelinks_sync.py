#!/usr/bin/env python3
"""Cuelinks adapter: import product-specific affiliate links/deals for Flipkart, Myntra, Ajio.

Status: NOT_CONFIGURED until all of these are true:
  1. CUELINKS_API_KEY is in .env (from the Cuelinks dashboard, account currently not accessible), and
  2. the endpoint paths are copied from Cuelinks' own API documentation (shown in the dashboard) into
     .env as CUELINKS_API_BASE and CUELINKS_DEALS_PATH. We deliberately do not hardcode endpoints we
     have not verified.
Even when configured, a record is imported only if it has a product-specific URL (not a homepage),
a store we support, a title, and an affiliate URL on a Cuelinks redirect domain. Existing valid links
are never overwritten with empty/invalid ones. Products land in data/candidates/cuelinks-<date>.json
for verification; nothing is published directly.

Usage: python3 scripts/cuelinks_sync.py [--dry-run] [--store flipkart|myntra|ajio]
"""
import argparse
import datetime as dt
import sys
import urllib.parse
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gs_common as gs  # noqa: E402

NAME = "cuelinks"
STORES = {"flipkart": "flipkart.com", "myntra": "myntra.com", "ajio": "ajio.com"}
AFFILIATE_HOSTS = ("linksredirect.com", "linkredirect.in", "cuelinks.com")


def is_product_url(url, store):
    u = urllib.parse.urlparse(url or "")
    if not u.netloc.endswith(STORES[store]):
        return False
    path = u.path.strip("/")
    return bool(path) and ("/p/" in u.path or path.count("/") >= 1 or "pid=" in u.query)


def normalize(record, store):
    """Map a feed record to our schema. Field names are configurable because we have not seen the
    real feed yet: CUELINKS_FIELD_URL / _TITLE / _AFFILIATE (defaults: url, title, affiliate_url)."""
    f = lambda k, d: record.get(gs.env(f"CUELINKS_FIELD_{k}", d))
    url, title, aff = f("URL", "url"), f("TITLE", "title"), f("AFFILIATE", "affiliate_url")
    if not (url and title and aff):
        return None, "missing url/title/affiliate link"
    if not is_product_url(url, store):
        return None, "not a product-specific URL"
    if not any(urllib.parse.urlparse(aff).netloc.endswith(h) for h in AFFILIATE_HOSTS):
        return None, "affiliate link is not a Cuelinks redirect"
    return {"store": store, "url": aff, "product_url": url, "title": str(title)[:120],
            "category": record.get("category", "Fashion" if store in ("myntra", "ajio") else "Home Decor"),
            "source": "cuelinks", "synced": dt.datetime.now().isoformat(timespec="minutes")}, None


def main(argv=None, fetch=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--store", choices=sorted(STORES), action="append")
    a = ap.parse_args(argv)
    status, missing = gs.integration_status("CUELINKS_API_KEY", "CUELINKS_API_BASE", "CUELINKS_DEALS_PATH")
    if status != gs.CONFIGURED and fetch is None:
        gs.log(NAME, f"{gs.NOT_CONFIGURED}: missing {', '.join(missing)}. Needs dashboard access to the "
                     "Cuelinks API key and the documented endpoint; nothing was called.")
        return 0
    existing = {p.get("url") for p in gs.load_json(gs.DATA / "products.json", [])}
    out, rejected = [], 0
    for store in a.store or sorted(STORES):
        records = fetch(store) if fetch else gs.http_json(
            "GET", gs.env("CUELINKS_API_BASE").rstrip("/") + gs.env("CUELINKS_DEALS_PATH") + "?" + urllib.parse.urlencode({"store": store}),
            headers={"Authorization": f"Token token={gs.env('CUELINKS_API_KEY')}"}).get("data", [])
        for r in records:
            item, why = normalize(r, store)
            if not item or item["url"] in existing:
                rejected += 1
                continue
            existing.add(item["url"])
            out.append(item)
    if not a.dry_run and out:
        gs.save_json(gs.DATA / "candidates" / f"cuelinks-{dt.date.today().isoformat()}.json", out)
    gs.log(NAME, f"{'DRY RUN ' if a.dry_run else ''}candidates {len(out)}, rejected {rejected}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
