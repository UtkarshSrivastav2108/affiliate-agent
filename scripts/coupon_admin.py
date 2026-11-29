#!/usr/bin/env python3
"""Coupon admin (CLI). The site is static and the repo is public, so admin = this tool + git (only people with
write access to the repo can change coupons). Every write goes through coupons_lib validation.

  python3 scripts/coupon_admin.py list [--all]
  python3 scripts/coupon_admin.py validate
  python3 scripts/coupon_admin.py add-brand --slug plum --name "Plum" --website https://plumgoodness.com \
        --hosts plumgoodness.com --categories beauty-grooming
  python3 scripts/coupon_admin.py add-campaign --id admitad-plum --network admitad --brand plum --external-id 12345 \
        --name "Plum IN" --coupon-policy allowed --tracking-hosts ad.admitad.com --traffic coupons,messengers
  python3 scripts/coupon_admin.py add-coupon --id plum-15-off --brand plum --campaign admitad-plum --type code \
        --code PLUM15 --title "15% off sitewide" --category beauty-grooming --discount percent:15 \
        --min-order 499 --expiry 2026-12-31 --tracking-url "https://ad.admitad.com/g/..." --terms "..."
  python3 scripts/coupon_admin.py add-tracking-code --id plum-gsd --code GOINGSOCIAL --brand plum --network admitad \
        --campaign admitad-plum --approval approved
  python3 scripts/coupon_admin.py verify plum-15-off --by "owner" --note "Checked on Admitad coupon list 1 Dec"
  python3 scripts/coupon_admin.py publish|unpublish|expire|archive|feature|unfeature <id>
  python3 scripts/coupon_admin.py edit <id> --set title="..." --set expiry_date=2027-01-15
  python3 scripts/coupon_admin.py export-csv coupons.csv | import-csv coupons.csv [--dry-run]
"""
import argparse
import csv
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import coupons_lib as cl  # noqa: E402

CSV_FIELDS = ["id", "brand", "campaign", "network", "type", "code", "tracking_code_id", "title", "description",
              "category", "discount_type", "discount_value", "min_order_paise", "terms", "start_date", "expiry_date",
              "tracking_url", "destination_url", "status", "published", "featured", "exclusive", "exclusive_grant_note",
              "verified_at", "verified_by", "verification_note"]
INT_FIELDS = {"discount_value", "min_order_paise"}
BOOL_FIELDS = {"published", "featured", "exclusive"}


def find(db, cid):
    c = next((x for x in db["coupons"] if x.get("id") == cid), None)
    if not c:
        raise SystemExit(f"no coupon {cid!r}")
    return c


def parse_discount(s):
    """'percent:15' | 'flat:200' (rupees) | 'none' | 'other'"""
    if not s or s in ("none", "other"):
        return (s or "none"), None
    kind, _, val = s.partition(":")
    if kind == "percent":
        return "percent", int(val)
    if kind == "flat":
        return "flat", cl.to_paise(val)
    raise SystemExit("discount must be percent:N, flat:RUPEES, none or other")


def coerce(field, value):
    if field in INT_FIELDS:
        return None if value in ("", None) else int(value)
    if field in BOOL_FIELDS:
        return str(value).strip().lower() in ("1", "true", "yes", "y")
    return value if value != "" else None


def check_or_die(c, db, publish=False):
    errs = cl.validate_coupon(c, db, for_publish=publish)
    if errs:
        raise SystemExit("invalid coupon: " + "; ".join(errs))


def cmd_list(db, args):
    live = {c["id"] for c in cl.live_coupons(db)}
    rows = db["coupons"] if args.all else [c for c in db["coupons"] if c.get("status") != "archived"]
    if not rows:
        print("no coupons yet (add one from an approved campaign: see docs/coupons.md)")
    for c in rows:
        flag = "LIVE" if c["id"] in live else cl.effective_status(c)
        print(f"{flag:<10} {c['id']:<32} {c.get('brand', ''):<16} {c.get('type', ''):<13} {c.get('title', '')[:50]}")
    return 0


def cmd_validate(db, args):
    bad = 0
    for kind, fn in (("brands", lambda x: cl.validate_brand(x)), ("campaigns", lambda x: cl.validate_campaign(x, db)),
                     ("tracking_codes", lambda x: cl.validate_tracking_code(x, db)),
                     ("coupons", lambda x: cl.validate_coupon(x, db, for_publish=bool(x.get("published"))))):
        for x in db[kind]:
            errs = fn(x)
            if errs:
                bad += 1
                print(f"{kind}/{x.get('id') or x.get('slug')}: " + "; ".join(errs))
    print(f"validate: {bad} problem record(s)")
    return 1 if bad else 0


def main(argv=None, dir_=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("list"); p.add_argument("--all", action="store_true")
    sub.add_parser("validate")
    p = sub.add_parser("add-brand")
    for a in ("--slug", "--name", "--website"):
        p.add_argument(a, required=True)
    p.add_argument("--hosts", required=True, help="comma-separated domains the merchant uses")
    p.add_argument("--categories", default="")
    p.add_argument("--logo", default="")
    p.add_argument("--description", default="")
    p = sub.add_parser("add-campaign")
    for a in ("--id", "--network", "--brand", "--name"):
        p.add_argument(a, required=True)
    p.add_argument("--external-id", default="")
    p.add_argument("--coupon-policy", default="unknown", choices=cl.COUPON_POLICIES)
    p.add_argument("--tracking-hosts", required=True, help="comma-separated domains of the network's tracking links")
    p.add_argument("--tracking-url", default="")
    p.add_argument("--traffic", default="", help="approved traffic types, comma-separated")
    p.add_argument("--commission", default="", help="commission model as stated by the network")
    p.add_argument("--terms", default="")
    p = sub.add_parser("add-coupon")
    for a in ("--id", "--brand", "--title", "--category"):
        p.add_argument(a, required=True)
    p.add_argument("--campaign", default="")
    p.add_argument("--type", required=True, choices=cl.TYPES)
    p.add_argument("--code", default="")
    p.add_argument("--tracking-code-id", default="")
    p.add_argument("--discount", default="none")
    p.add_argument("--min-order", default="", help="rupees")
    p.add_argument("--start", default="")
    p.add_argument("--expiry", default="")
    p.add_argument("--tracking-url", default="")
    p.add_argument("--destination-url", default="")
    p.add_argument("--terms", default="")
    p.add_argument("--description", default="")
    p.add_argument("--exclusive-grant", default="", help="only if the advertiser granted exclusivity (who/when)")
    p = sub.add_parser("add-tracking-code")
    for a in ("--id", "--code", "--brand", "--network"):
        p.add_argument(a, required=True)
    p.add_argument("--campaign", default="")
    p.add_argument("--approval", required=True, choices=cl.TRACKING_APPROVALS)
    p.add_argument("--valid-from", default="")
    p.add_argument("--valid-to", default="")
    p = sub.add_parser("verify"); p.add_argument("id"); p.add_argument("--by", required=True); p.add_argument("--note", required=True)
    for name in ("publish", "unpublish", "expire", "archive", "feature", "unfeature"):
        sub.add_parser(name).add_argument("id")
    p = sub.add_parser("edit"); p.add_argument("id"); p.add_argument("--set", action="append", default=[], metavar="FIELD=VALUE")
    p = sub.add_parser("export-csv"); p.add_argument("path")
    p = sub.add_parser("import-csv"); p.add_argument("path"); p.add_argument("--dry-run", action="store_true")
    a = ap.parse_args(argv)
    db = cl.load(dir_)

    if a.cmd == "list":
        return cmd_list(db, a)
    if a.cmd == "validate":
        return cmd_validate(db, a)
    if a.cmd == "add-brand":
        if a.slug in cl.by_id(db, "brands", "slug"):
            raise SystemExit(f"brand {a.slug} exists")
        b = {"slug": a.slug, "name": a.name, "website_url": a.website, "logo_url": a.logo or None,
             "description": a.description, "categories": [x for x in a.categories.split(",") if x],
             "allowed_hosts": [x.strip().lower() for x in a.hosts.split(",") if x.strip()], "active": True}
        errs = cl.validate_brand(b)
        if errs:
            raise SystemExit("invalid brand: " + "; ".join(errs))
        db["brands"].append(b)
    elif a.cmd == "add-campaign":
        c = {"id": a.id, "network": a.network, "brand": a.brand, "external_id": a.external_id, "name": a.name,
             "commission_model": a.commission, "terms": a.terms, "coupon_policy": a.coupon_policy,
             "traffic_types": [x for x in a.traffic.split(",") if x], "tracking_url": a.tracking_url or None,
             "tracking_hosts": [x.strip().lower() for x in a.tracking_hosts.split(",") if x.strip()], "status": "active"}
        errs = cl.validate_campaign(c, db)
        if errs:
            raise SystemExit("invalid campaign: " + "; ".join(errs))
        db["campaigns"].append(c)
    elif a.cmd == "add-tracking-code":
        t = {"id": a.id, "code": a.code, "brand": a.brand, "network": a.network, "campaign": a.campaign or None,
             "attribution": "promo_code", "valid_from": a.valid_from or None, "valid_to": a.valid_to or None,
             "approval": a.approval}
        errs = cl.validate_tracking_code(t, db)
        if errs:
            raise SystemExit("invalid tracking code: " + "; ".join(errs))
        db["tracking_codes"].append(t)
    elif a.cmd == "add-coupon":
        if a.id in {c["id"] for c in db["coupons"]}:
            raise SystemExit(f"coupon {a.id} exists")
        dtype, dval = parse_discount(a.discount)
        camp = cl.by_id(db, "campaigns").get(a.campaign) if a.campaign else None
        c = {"id": a.id, "brand": a.brand, "campaign": a.campaign or None, "network": (camp or {}).get("network"),
             "type": a.type, "code": a.code or None, "tracking_code_id": a.tracking_code_id or None,
             "title": a.title, "description": a.description, "category": a.category, "discount_type": dtype,
             "discount_value": dval, "currency": "INR", "min_order_paise": cl.to_paise(a.min_order) if a.min_order else None,
             "terms": a.terms, "start_date": a.start or None, "expiry_date": a.expiry or None,
             "tracking_url": a.tracking_url or None, "destination_url": a.destination_url or None,
             "status": "unverified", "published": False, "featured": False, "exclusive": bool(a.exclusive_grant),
             "exclusive_grant_note": a.exclusive_grant or None, "verified_at": None, "verified_by": None,
             "verification_note": None, "created_at": cl.now_iso(), "updated_at": cl.now_iso(), "created_by": "admin-cli",
             "source": "manual"}
        if c["type"] == "tracking_code" and not c["code"]:
            t = cl.by_id(db, "tracking_codes").get(c["tracking_code_id"])
            c["code"] = (t or {}).get("code")
        check_or_die(c, db)
        db["coupons"].append(c)
        print("added as 'unverified' (not on the site): verify, then publish")
    elif a.cmd == "verify":
        cl.verify(find(db, a.id), a.by, a.note)
    elif a.cmd == "publish":
        try:
            cl.publish(find(db, a.id), db)
        except ValueError as e:
            raise SystemExit(str(e))
    elif a.cmd in ("unpublish", "expire", "archive", "feature", "unfeature"):
        c = find(db, a.id)
        if a.cmd == "unpublish":
            c["published"] = False
        elif a.cmd in ("expire", "archive"):
            c["status"], c["published"] = ("expired" if a.cmd == "expire" else "archived"), False
        else:
            c["featured"] = a.cmd == "feature"
        c["updated_at"] = cl.now_iso()
    elif a.cmd == "edit":
        c = dict(find(db, a.id))
        for kv in a.set:
            k, _, v = kv.partition("=")
            if k in ("id", "verified_at", "verified_by", "published", "created_at"):
                raise SystemExit(f"{k} can't be edited directly (use verify/publish)")
            if k not in CSV_FIELDS:
                raise SystemExit(f"unknown field {k}")
            c[k] = coerce(k, v)
        check_or_die(c, db, publish=bool(c.get("published")))
        c["updated_at"] = cl.now_iso()
        db["coupons"][[x["id"] for x in db["coupons"]].index(a.id)] = c
    elif a.cmd == "export-csv":
        with open(a.path, "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=CSV_FIELDS, extrasaction="ignore")
            w.writeheader()
            for c in db["coupons"]:
                w.writerow({k: c.get(k) for k in CSV_FIELDS})
        print(f"exported {len(db['coupons'])} coupons -> {a.path}")
        return 0
    elif a.cmd == "import-csv":
        ok, bad = 0, []
        have = {c["id"]: i for i, c in enumerate(db["coupons"])}
        with open(a.path, newline="") as f:
            for n, row in enumerate(csv.DictReader(f), start=2):
                try:
                    c = {k: coerce(k, row.get(k, "")) for k in CSV_FIELDS if k in row}
                    c.setdefault("currency", "INR")
                    if c.get("id") in have:
                        merged = {**db["coupons"][have[c["id"]]], **{k: v for k, v in c.items()
                                                                      if k not in ("verified_at", "verified_by", "published")}}
                    else:  # new rows never arrive published or verified
                        merged = {**c, "status": "unverified", "published": False, "verified_at": None,
                                  "verified_by": None, "created_at": cl.now_iso(), "created_by": "csv-import", "source": "csv"}
                    errs = cl.validate_coupon(merged, db, for_publish=bool(merged.get("published")))
                    if errs:
                        raise ValueError("; ".join(errs))
                    merged["updated_at"] = cl.now_iso()
                    if c.get("id") in have:
                        db["coupons"][have[c["id"]]] = merged
                    else:
                        db["coupons"].append(merged)
                        have[merged["id"]] = len(db["coupons"]) - 1
                    ok += 1
                except Exception as e:  # noqa: BLE001 - every bad row is reported, none silently dropped
                    bad.append(f"row {n}: {e}")
        print(f"import: {ok} ok, {len(bad)} failed" + (" (dry run, nothing saved)" if a.dry_run else ""))
        for b in bad:
            print("  " + b)
        if a.dry_run:
            return 1 if bad else 0
        cl.save(db, dir_)
        return 1 if bad else 0
    cl.save(db, dir_)
    print(f"{a.cmd}: done")
    return 0


if __name__ == "__main__":
    sys.exit(main())
