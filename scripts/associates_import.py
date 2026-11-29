#!/usr/bin/env python3
"""Import Amazon Associates report downloads into normalized, deduplicated data.

Owner, once a day or week (2 minutes):
  Associates Central -> Reports -> pick a date range -> Download (CSV)  [Orders report, Earnings report,
  and/or the Tracking ID summary]. Save the file(s) into  data/revenue/imports/  (any name, .csv/.tsv/.txt).
  XLSX: open it and "Save as CSV" first.
Then (or let the daily job do it):  python3 scripts/associates_import.py

Reports are detected by their columns (header names vary between downloads, so matching is tolerant):
  orders    : ASIN + Qty/Items Ordered (+ Date, Tag/Tracking ID, Price, Category, Name)
  earnings  : ASIN + Items Shipped and/or Ad Fees (+ Returns, Revenue, Tracking ID, Date Shipped)
  clicks    : Clicks (+ Tracking ID, Date, Items Ordered, Ad Fees) - tracking-ID / daily-trends summaries
Output: data/revenue/associates.json (rows tagged with their source file; a re-imported file is skipped by hash)
and monthly Amazon totals appended to data/earnings-log.csv (one row per month x tracking ID, replaced on re-import).
Everything imported here is ACTUAL data from Amazon. Nothing is estimated.
"""
import csv
import datetime as dt
import hashlib
import io
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gs_common as gs  # noqa: E402

NAME = "associates-import"
SYNONYMS = {
    "asin": ["asin"],
    "title": ["name", "productname", "title", "itemname", "product"],
    "category": ["category", "productgroup", "productline"],
    "date": ["date", "dateshipped", "shippeddate", "orderdate", "ordereddate", "day", "datehour"],
    "qty": ["qty", "quantity", "itemsordered", "ordereditems", "orderedqty", "ordered"],
    "items_shipped": ["itemsshipped", "shippeditems", "shipped", "qtyshipped"],
    "returns": ["returns", "itemsreturned", "returneditems", "returned"],
    "revenue": ["revenue", "shippedrevenue", "orderedrevenue", "revenueinr", "totalrevenue"],
    "price": ["price", "priceinr", "itemprice"],
    "ad_fees": ["adfees", "advertisingfees", "fees", "earnings", "commission", "adfeesinr", "totalearnings", "totalfees"],
    "tracking_id": ["trackingid", "tag", "tracking", "trackingids", "storeid"],
    "clicks": ["clicks", "totalclicks"],
}


def norm(h):
    return re.sub(r"[^a-z0-9]", "", (h or "").lower())


def num(x):
    s = re.sub(r"[^0-9.\-]", "", str(x or "").replace(",", ""))
    try:
        return float(s) if s not in ("", "-", ".") else 0.0
    except ValueError:
        return 0.0


def parse_date(s):
    s = (s or "").strip()
    for fmt in ("%Y-%m-%d %H:%M:%S", "%m/%d/%Y %H:%M", "%Y-%m-%d", "%d-%m-%Y", "%m/%d/%Y", "%d/%m/%Y",
                "%b %d, %Y", "%d %b %Y", "%b %d %Y"):
        for cand in (s, s[:19], s[:10]):
            try:
                return dt.datetime.strptime(cand, fmt).date().isoformat()
            except ValueError:
                continue
    m = re.search(r"(\d{4})-(\d{2})-(\d{2})", s)
    return f"{m.group(1)}-{m.group(2)}-{m.group(3)}" if m else ""


def map_header(row):
    cols = {}
    for i, h in enumerate(row):
        n = norm(h)
        bare = re.sub(r"(rs|inr|in)$", "", n)  # "Ad Fees(Rs.)", "Revenue (INR)" -> adfees, revenue
        for field, names in SYNONYMS.items():
            if field not in cols and (n in names or bare in names):
                cols[field] = i
    return cols


def read_table(text):
    """Find the header row (Amazon files often start with a title line) and return (cols, data rows)."""
    sample = text[:4096]
    delim = "\t" if sample.count("\t") > sample.count(",") else ","
    rows = list(csv.reader(io.StringIO(text), delimiter=delim))
    for i, r in enumerate(rows[:15]):
        cols = map_header(r)
        if ("asin" in cols and len(cols) >= 2) or ("clicks" in cols and len(cols) >= 2):
            return cols, [x for x in rows[i + 1:] if any(c.strip() for c in x)]
    return {}, []


def detect(cols):
    if "asin" in cols and ("items_shipped" in cols or ("ad_fees" in cols and "qty" not in cols)):
        return "earnings"
    if "asin" in cols and "qty" in cols:
        return "orders"
    if "clicks" in cols:
        return "clicks"
    return None


def rows_from(text, source):
    cols, data = read_table(text)
    kind = detect(cols)
    if not kind:
        return None, []
    out = []
    for r in data:
        g = lambda f: r[cols[f]].strip() if f in cols and cols[f] < len(r) else ""
        if (g("asin") or g("tracking_id") or g("date")).lower().startswith(("total", "summary")):
            continue
        rec = {"source": source, "date": parse_date(g("date")), "tracking_id": g("tracking_id") or None}
        if kind in ("orders", "earnings"):
            asin = g("asin").upper()
            if not re.fullmatch(r"[A-Z0-9]{10}", asin):
                continue
            rec.update(asin=asin, title=g("title")[:160], category=g("category"))
        if kind == "orders":
            rec.update(qty=int(num(g("qty"))), price=num(g("price")))
        elif kind == "earnings":
            rec.update(items_shipped=int(num(g("items_shipped"))), returns=int(num(g("returns"))),
                       revenue=num(g("revenue")), ad_fees=num(g("ad_fees")))
        else:
            rec.update(clicks=int(num(g("clicks"))), qty=int(num(g("qty"))), ad_fees=num(g("ad_fees")))
        out.append(rec)
    return kind, out


def month_totals(data):
    """{(month, tracking_id): {clicks, orders, revenue, ad_fees}} from all imported rows."""
    tot = {}
    def t(r):
        m = (r.get("date") or "")[:7] or "unknown"
        return tot.setdefault((m, r.get("tracking_id") or gs.env("AMAZON_TRACKING_ID") or "unknown"),
                              {"clicks": 0, "orders": 0, "revenue": 0.0, "ad_fees": 0.0})
    for r in data.get("clicks", []):
        t(r)["clicks"] += r.get("clicks", 0)
    for r in data.get("orders", []):
        t(r)["orders"] += r.get("qty", 0)
    for r in data.get("earnings", []):
        x = t(r)
        x["revenue"] += r.get("revenue", 0.0)
        x["ad_fees"] += r.get("ad_fees", 0.0)
    if not data.get("orders"):  # summaries may carry ordered items instead of an orders report
        for r in data.get("clicks", []):
            t(r)["orders"] += r.get("qty", 0)
    return tot


def update_earnings_log(data, path=None):
    """Replace previously imported rows (notes start with 'import:') with fresh monthly totals; keep everything else."""
    path = path or gs.earnings_log_path(write=True)
    legacy = gs.DATA / "earnings-log.csv"
    if not Path(path).exists() and legacy.exists() and Path(path) != legacy:  # one-time move of manual rows
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        Path(path).write_text(legacy.read_text())
    header = ["month", "network", "channel_tag", "clicks", "orders", "gross_sales_inr", "commission_pending_inr",
              "commission_approved_inr", "commission_paid_inr", "notes", "campaign"]
    rows = []
    if path.exists():
        with path.open(newline="") as f:
            rd = csv.DictReader(f)
            header = rd.fieldnames or header
            rows = [r for r in rd if r.get("month") != "month" and not (r.get("notes") or "").startswith("import:")]
    for (month, tag), v in sorted(month_totals(data).items()):
        rows.append({"month": month, "network": "amazon", "channel_tag": tag, "clicks": v["clicks"], "orders": v["orders"],
                     "gross_sales_inr": round(v["revenue"], 2), "commission_pending_inr": round(v["ad_fees"], 2),
                     "commission_approved_inr": 0, "commission_paid_inr": 0,
                     "notes": f"import: Associates report download ({gs.channel_of_tag(tag) or 'unknown channel'})",
                     "campaign": ""})
    with path.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=header, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
    return len(rows)


def run(import_dir=None, out=None):
    import_dir = Path(import_dir or gs.private_path("amazon-imports"))
    out = Path(out or gs.private_path("associates.json"))
    import_dir.mkdir(parents=True, exist_ok=True)
    legacy = gs.DATA / "revenue" / "imports"  # old drop folder (now git-ignored) is still read
    data = gs.load_json(out, {"imports": [], "orders": [], "earnings": [], "clicks": []})
    seen = {i["sha256"] for i in data["imports"]}
    added, skipped = 0, []
    for f in sorted(list(import_dir.glob("*")) + (sorted(legacy.glob("*")) if legacy.exists() else [])):
        if f.suffix.lower() not in (".csv", ".tsv", ".txt"):
            if f.suffix.lower() in (".xlsx", ".xls"):
                skipped.append(f"{f.name}: open it and save as CSV")
            continue
        raw = f.read_bytes()
        h = hashlib.sha256(raw).hexdigest()
        if h in seen:
            continue
        text = raw.decode("utf-8-sig", errors="replace")
        kind, recs = rows_from(text, f.name)
        if not kind:
            skipped.append(f"{f.name}: columns not recognised")
            continue
        # a later download of the same period replaces earlier rows of the same report type + dates
        dates = {r["date"] for r in recs}
        data[kind] = [r for r in data[kind] if not (r.get("date") in dates and r.get("source") != f.name
                                                     and r.get("_kind_period") == kind)]
        for r in recs:
            r["_kind_period"] = kind
        data[kind].extend(recs)
        data["imports"].append({"file": f.name, "sha256": h, "type": kind, "rows": len(recs),
                                "imported_at": dt.datetime.now().isoformat(timespec="seconds")})
        seen.add(h)
        added += 1
    gs.save_json(out, data)
    if added:
        update_earnings_log(data)
    for s in skipped:
        gs.log(NAME, f"skipped {s}")
    gs.log(NAME, f"imported {added} new file(s); totals: {len(data['orders'])} order rows, "
                 f"{len(data['earnings'])} earnings rows, {len(data['clicks'])} click rows")
    return added, skipped


if __name__ == "__main__":
    run()
