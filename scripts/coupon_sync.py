#!/usr/bin/env python3
"""Sync affiliate networks (needs credentials; otherwise reports 'awaiting credentials' and does nothing).

  python3 scripts/coupon_sync.py offers [--network cuelinks]       # import offers as UNVERIFIED, unpublished coupons
  python3 scripts/coupon_sync.py conversions --network admitad --start 2026-12-01 --end 2026-12-31   # private store

Offers are only imported for campaigns registered in data/coupons/campaigns.json (network + external_id), because
each campaign carries the merchant, coupon policy and allowed tracking hosts. If an imported offer's code or
tracking URL changes, the coupon loses its verification and is unpublished until re-verified.
"""
import argparse
import datetime as dt
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import coupons_lib as cl  # noqa: E402
import affiliate_networks as nets  # noqa: E402
import conversions_import  # noqa: E402

CHANGE_FIELDS = ("code", "tracking_url")


# Admitad category names are Russian; map to our coupon categories (program-id overrides where the network is vague).
CAT_KEYWORDS = (("Косметик", "beauty-grooming"), ("Парфюм", "beauty-grooming"), ("Мебель", "home-kitchen"),
                ("товары для дома", "home-kitchen"), ("Одежда", "fashion"), ("Ювелир", "fashion"),
                ("Электроника", "electronics"))
CAT_OVERRIDE = {"141228": "home-kitchen", "121884": "home-kitchen", "193908": "home-kitchen", "148423": "beauty-grooming"}


MARKET = "IN"  # our visitors are in India: only programs/coupons valid in India are imported


def program_category(p):
    if p.get("external_id") in CAT_OVERRIDE:
        return CAT_OVERRIDE[p["external_id"]]
    joined = " ".join(p.get("categories") or [])
    for kw, cat in CAT_KEYWORDS:
        if kw in joined:
            return cat
    return "other"


def brand_name(name):
    """'Milton [CPS] IN' -> 'Milton'."""
    n = re.sub(r"\[[^\]]*\]", "", name or "")
    n = re.sub(r"\b(IN|WW|India)\b\s*$", "", n.strip()).strip(" -")
    return n.strip() or (name or "").strip()


def sync_campaigns(db, network_id, adapter=None):
    """Register every program joined on our ad space as brand + campaign (coupon policy from the program's own
    traffic rules). Approval status follows the network: pending programs stay pending (their coupons not shown)."""
    adapter = adapter or nets.get(network_id)
    if not hasattr(adapter, "get_campaigns"):
        return {"programs": 0}
    brands = cl.by_id(db, "brands", "slug")
    camps = {(c.get("network"), str(c.get("external_id"))): c for c in db["campaigns"]}
    n = 0
    for p in adapter.get_campaigns():
        n += 1
        name = brand_name(p["name"])
        slug = cl.slugify(name)
        sch, host = cl.host_of(p.get("site_url"))
        site = p.get("site_url") if sch == "https" else (f"https://{host}" if host else None)
        b = brands.get(slug)
        if not b:
            b = {"slug": slug, "name": name, "website_url": site, "logo_url": p.get("logo_url"),
                 "description": "", "categories": [program_category(p)], "allowed_hosts": [host] if host else [],
                 "active": True, "created_at": cl.now_iso()}
            if cl.validate_brand(b):
                continue
            db["brands"].append(b)
            brands[slug] = b
        cid = cl.slugify(f"{network_id}-{p['external_id']}")
        india = (not p.get("regions")) or MARKET in p["regions"]
        fields = {"id": cid, "network": network_id, "external_id": p["external_id"], "brand": slug, "name": p["name"],
                  "status": ("active" if p.get("connected") else "pending") if india else "excluded",
                  "coupon_policy": "allowed" if (p.get("coupon_traffic") and india) else "not_allowed",
                  "market_note": None if india else f"program does not target {MARKET}",
                  "approved_traffic": [t for t, ok in (("coupons", p.get("coupon_traffic")), ("messengers", p.get("messenger_traffic"))) if ok]}
        cur = camps.get((network_id, p["external_id"]))
        if cur:
            cur.update(fields)
        else:
            row = {**fields, "commission_model": "CPS", "terms": "", "tracking_hosts": [], "created_at": cl.now_iso()}
            if cl.validate_campaign(row, db):
                continue
            db["campaigns"].append(row)
            camps[(network_id, p["external_id"])] = row
    return {"programs": n}


def trusted(db, network_id):
    return any(x.get("id") == network_id and x.get("trust_api_coupons") for x in db["networks"])


def sync_offers(db, network_id, adapter=None, today=None):
    adapter = adapter or nets.get(network_id)
    camps = {(c.get("network"), str(c.get("external_id"))): c for c in db["campaigns"]}
    by = {c["id"]: c for c in db["coupons"]}
    stats = {"seen": 0, "added": 0, "updated": 0, "skipped_no_campaign": 0, "skipped_policy": 0, "invalid": 0}
    for o in adapter.get_offers():
        stats["seen"] += 1
        camp = camps.get((network_id, o.get("campaign_external_id")))
        if not camp:
            stats["skipped_no_campaign"] += 1
            continue
        if camp.get("coupon_policy") == "not_allowed":
            stats["skipped_policy"] += 1
            continue
        if o.get("regions") and MARKET not in o["regions"]:
            stats["skipped_market"] = stats.get("skipped_market", 0) + 1
            continue
        _, thost = cl.host_of(o.get("tracking_url"))
        if thost and thost not in camp.setdefault("tracking_hosts", []) and not cl.is_amazon_host(thost):
            camp["tracking_hosts"].append(thost)  # the network's own tracking domain, as returned by its API
        cid = cl.slugify(f"{network_id}-{o['external_id']}")
        brand = camp.get("brand")
        cat = by_brand_category(db, brand) or "other"
        fields = {"brand": brand, "campaign": camp["id"], "network": network_id, "type": o["type"],
                  "code": o.get("code"), "title": (o.get("title") or "")[:140], "description": (o.get("description") or "")[:400],
                  "terms": (o.get("terms") or "")[:800], "category": cat, "start_date": o.get("start_date"),
                  "expiry_date": o.get("expiry_date"), "tracking_url": o.get("tracking_url"), "currency": "INR",
                  "external_id": o["external_id"], "source": f"{network_id}-api"}
        if o.get("percent_off"):
            try:
                fields["discount_type"], fields["discount_value"] = "percent", int(float(o["percent_off"]))
            except (TypeError, ValueError):
                pass
        if cid in by:
            c = by[cid]
            changed = any(c.get(k) != fields.get(k) for k in CHANGE_FIELDS)
            c.update(fields)
            if changed:  # a different code/link must be re-verified by a person
                c.update({"verified_at": None, "verified_by": None, "verification_note": None,
                          "published": False, "status": "unverified"})
            c["updated_at"] = cl.now_iso()
            stats["updated"] += 1
        else:
            c = {"id": cid, **fields, "discount_type": fields.get("discount_type", "other"),
                 "discount_value": fields.get("discount_value"), "min_order_paise": None, "status": "unverified",
                 "published": False, "featured": False, "exclusive": False, "exclusive_grant_note": None,
                 "verified_at": None, "verified_by": None, "verification_note": None, "created_at": cl.now_iso(),
                 "updated_at": cl.now_iso(), "created_by": f"{network_id}-sync"}
            if cl.validate_coupon(c, db, today):
                stats["invalid"] += 1
                continue
            db["coupons"].append(c)
            by[cid] = c
            stats["added"] += 1
        # Trusted source (owner decision recorded in networks.json): coupons the network supplies for OUR ad space,
        # from a program that approved us and allows coupon traffic, count as verified. Changed codes/links are
        # re-verified here because they come from the same API.
        if trusted(db, network_id) and camp.get("status") == "active" and camp.get("coupon_policy") == "allowed":
            if not c.get("verified_at") or c.get("status") in ("unverified", "draft"):
                c.update({"verified_at": cl.now_iso(), "verified_by": f"{network_id}-api",
                          "verification_note": f"Supplied by the {network_id} API for our ad space; program approved us and allows coupons.",
                          "status": "active", "published": True})
                if cl.validate_coupon(c, db, today, for_publish=True):
                    c.update({"status": "unverified", "published": False})
                else:
                    stats["published"] = stats.get("published", 0) + 1
        elif c.get("verified_by") == f"{network_id}-api" and camp.get("status") != "active":
            c.update({"published": False, "status": "paused"})  # program no longer approved: stop showing
    return stats


def by_brand_category(db, brand_slug):
    b = cl.by_id(db, "brands", "slug").get(brand_slug, {})
    cats = [c for c in b.get("categories", []) if c in cl.CATEGORIES]
    return cats[0] if cats else None


def record(db, network_id, error=None):
    for n in db["networks"]:
        if n["id"] == network_id:
            if error:
                n["last_error"], n["api_status"] = str(error)[:300], ("awaiting_credentials" if isinstance(error, nets.NotConfigured) else "error")
            else:
                n["last_sync"], n["last_error"], n["api_status"] = cl.now_iso(), None, "configured"


def run_offers(network_ids=None, dir_=None):
    db = cl.load(dir_)
    notes = []
    for nid in network_ids or list(nets.ADAPTERS):
        try:
            sync_campaigns(db, nid)
            s = sync_offers(db, nid)
            record(db, nid)
            notes.append(f"{nid}: {s['added']} new, {s['updated']} updated (unverified until checked), "
                         f"{s['skipped_no_campaign']} without a registered campaign")
        except nets.NotConfigured as e:
            record(db, nid, e)
            notes.append(f"{nid}: awaiting credentials")
        except Exception as e:  # noqa: BLE001 - logged, never fatal; no secrets in messages
            record(db, nid, e)
            notes.append(f"{nid}: error {str(e)[:120]}")
    cl.save(db, dir_)
    return notes


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("what", choices=["offers", "conversions"])
    ap.add_argument("--network", choices=sorted(nets.ADAPTERS))
    ap.add_argument("--start")
    ap.add_argument("--end")
    a = ap.parse_args(argv)
    if a.what == "offers":
        for n in run_offers([a.network] if a.network else None):
            print(n)
        return 0
    if not a.network:
        raise SystemExit("--network required for conversions")
    end = a.end or dt.date.today().isoformat()
    start = a.start or (dt.date.fromisoformat(end) - dt.timedelta(days=30)).isoformat()
    try:
        rows = nets.get(a.network).get_conversions(start, end)
    except nets.NotConfigured as e:
        print(f"{a.network}: {e} -> use scripts/conversions_import.py with the network's CSV export")
        return 2
    added, updated, same = conversions_import.upsert(rows)
    print(f"{a.network}: {len(rows)} conversions ({added} new, {updated} updated, {same} unchanged) -> data/private/conversions.json")
    return 0


if __name__ == "__main__":
    sys.exit(main())
