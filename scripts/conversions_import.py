#!/usr/bin/env python3
"""Import affiliate conversion reports (CSV) into data/private/conversions.json (git-ignored: revenue data is
never published in the public repo).

  python3 scripts/conversions_import.py report.csv --network admitad --dry-run     # preview + validation only
  python3 scripts/conversions_import.py report.csv --network cuelinks
  python3 scripts/conversions_import.py report.csv --network vcommission --preset generic \
        --map transaction_id="Conversion ID" --map commission="Payout"

Every row is validated (required fields, money -> integer paise, currency, status). Duplicates are detected on
(network, transaction_id): an existing record is updated (status changes over time), never doubled. Skipped and
failed rows are listed; nothing is silently dropped. Presets are header-name aliases (case-insensitive); use --map
when a network's export uses other headers.
"""
import argparse
import csv
import datetime as dt
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import coupons_lib as cl  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
STORE = ROOT / "data" / "private" / "conversions.json"
FIELDS = ("transaction_id", "order_id", "campaign", "campaign_name", "coupon_code", "sub_id", "order_value",
          "commission", "currency", "status", "transaction_date", "validation_date")
REQUIRED = ("transaction_id", "commission", "status", "transaction_date")
PRESETS = {
    "generic": {"transaction_id": ["transaction id", "transaction_id", "conversion id", "action id", "id"],
                "order_id": ["order id", "order_id", "order"], "campaign": ["campaign id", "campaign_id", "advertiser id"],
                "campaign_name": ["campaign", "campaign name", "advertiser", "merchant", "store"],
                "coupon_code": ["promocode", "promo code", "coupon", "coupon code"], "sub_id": ["sub id", "sub_id", "subid"],
                "order_value": ["order value", "order amount", "sale amount", "sale_amount", "cart", "amount"],
                "commission": ["commission", "payout", "payment", "earnings", "user commission", "user_commission"],
                "currency": ["currency"], "status": ["status", "conversion status"],
                "transaction_date": ["transaction date", "transaction_date", "action date", "date", "conversion date"],
                "validation_date": ["validation date", "closing date", "approved date", "status updated"]},
}
PRESETS["admitad"] = {**PRESETS["generic"], "transaction_id": ["action id", "action_id", "id"],
                      "order_value": ["cart", "order amount", "order value"], "commission": ["payment", "commission", "payout"],
                      "validation_date": ["closing date", "closing_date", "status updated"]}
PRESETS["cuelinks"] = {**PRESETS["generic"], "order_value": ["sale amount", "sale_amount"],
                       "commission": ["user commission", "user_commission", "commission"]}
STATUS_MAP = {"pending": "pending", "open": "pending", "on hold": "pending", "hold": "pending", "processing": "pending",
              "approved": "approved", "confirmed": "approved", "validated": "approved", "payable": "approved",
              "invoice_raised": "approved", "approved_but_stalled": "approved",
              "declined": "reversed", "rejected": "reversed", "cancelled": "reversed", "canceled": "reversed",
              "reversed": "reversed", "paid": "paid"}
DATE_FORMATS = ("%Y-%m-%d", "%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S", "%d.%m.%Y", "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y %H:%M:%S")


def parse_date(s):
    s = (s or "").strip()
    if not s:
        return None
    for f in DATE_FORMATS:
        try:
            return dt.datetime.strptime(s[:19], f).date().isoformat()
        except ValueError:
            continue
    raise ValueError(f"unrecognised date {s!r}")


def header_map(headers, preset, overrides):
    low = {h.strip().lower(): h for h in headers}
    out = {}
    for field in FIELDS:
        if field in overrides:
            if overrides[field] not in headers:
                raise ValueError(f"--map {field}: column {overrides[field]!r} not in the CSV")
            out[field] = overrides[field]
            continue
        for alias in PRESETS[preset].get(field, []):
            if alias in low:
                out[field] = low[alias]
                break
    missing = [f for f in REQUIRED if f not in out]
    if missing:
        raise ValueError(f"CSV is missing required column(s) {missing}; columns found: {headers}. Use --map field=Column")
    return out


def normalize_row(row, hmap, network):
    get = lambda f: (row.get(hmap[f]) or "").strip() if f in hmap else ""
    tid = get("transaction_id")
    if not tid:
        raise ValueError("empty transaction_id")
    status_raw = get("status").lower()
    if status_raw not in STATUS_MAP:
        raise ValueError(f"unknown status {get('status')!r}")
    currency = (get("currency") or "INR").upper()
    if not re.fullmatch(r"[A-Z]{3}", currency):
        raise ValueError(f"bad currency {currency!r}")
    commission = cl.to_paise(get("commission"))
    if commission is None:
        raise ValueError("empty commission")
    return {"network": network, "transaction_id": tid, "order_id": get("order_id") or None,
            "campaign_external_id": get("campaign") or None, "campaign_name": get("campaign_name") or None,
            "coupon_code": get("coupon_code") or None, "sub_id": get("sub_id") or None,
            "order_value_paise": cl.to_paise(get("order_value")) if get("order_value") else None,
            "commission_paise": commission, "currency": currency, "status": STATUS_MAP[status_raw],
            "transaction_date": parse_date(get("transaction_date")), "validation_date": parse_date(get("validation_date")),
            "source": "csv"}


def load_store(path=None):
    p = Path(path or STORE)
    return json.loads(p.read_text()) if p.exists() else {"_about": "Private affiliate conversions (git-ignored).", "items": []}


def upsert(rows, path=None, now=None):
    """Idempotent: key (network, transaction_id). Returns (added, updated, unchanged)."""
    p = Path(path or STORE)
    store = load_store(p)
    idx = {(r["network"], r["transaction_id"]): i for i, r in enumerate(store["items"])}
    added = updated = same = 0
    stamp = now or dt.datetime.now().isoformat(timespec="seconds")
    for r in rows:
        k = (r["network"], r["transaction_id"])
        if k in idx:
            old = store["items"][idx[k]]
            core = {x: v for x, v in r.items() if x != "imported_at"}
            if {x: old.get(x) for x in core} == core:
                same += 1
                continue
            if r["status"] == "reversed" and old.get("status") != "reversed":
                r["reversal_date"] = r.get("validation_date") or stamp[:10]
            store["items"][idx[k]] = {**old, **r, "updated_at": stamp}
            updated += 1
        else:
            store["items"].append({**r, "imported_at": stamp})
            idx[k] = len(store["items"]) - 1
            added += 1
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(store, indent=1, ensure_ascii=False) + "\n")
    return added, updated, same


def import_csv(path, network, preset=None, overrides=None, dry_run=False, store_path=None):
    with open(path, newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        hmap = header_map(reader.fieldnames or [], preset or (network if network in PRESETS else "generic"), overrides or {})
        good, failed, seen = [], [], set()
        for n, row in enumerate(reader, start=2):
            try:
                r = normalize_row(row, hmap, network)
                if r["transaction_id"] in seen:
                    failed.append(f"row {n}: duplicate transaction_id {r['transaction_id']} within this file (kept first)")
                    continue
                seen.add(r["transaction_id"])
                good.append(r)
            except ValueError as e:
                failed.append(f"row {n}: {e}")
    result = {"valid": len(good), "failed": failed, "preview": good[:5]}
    if not dry_run:
        result["added"], result["updated"], result["unchanged"] = upsert(good, store_path)
    return result


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("csv")
    ap.add_argument("--network", required=True)
    ap.add_argument("--preset", choices=sorted(PRESETS))
    ap.add_argument("--map", action="append", default=[], metavar="FIELD=COLUMN")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args(argv)
    overrides = dict(m.split("=", 1) for m in a.map)
    try:
        r = import_csv(a.csv, a.network, a.preset, overrides, a.dry_run)
    except ValueError as e:
        print(f"import failed: {e}")
        return 2
    print(f"{r['valid']} valid row(s), {len(r['failed'])} failed" + (" (dry run: nothing saved)" if a.dry_run else
          f"; added {r['added']}, updated {r['updated']}, unchanged {r['unchanged']} -> {STORE.relative_to(ROOT)}"))
    for p in r["preview"]:
        print(f"  {p['transaction_id']}  {p['status']:<9} order {cl.fmt_inr(p['order_value_paise'])}  commission {cl.fmt_inr(p['commission_paise'])}  {p['transaction_date']}")
    for f in r["failed"]:
        print("  FAILED " + f)
    return 1 if r["failed"] else 0


if __name__ == "__main__":
    sys.exit(main())
