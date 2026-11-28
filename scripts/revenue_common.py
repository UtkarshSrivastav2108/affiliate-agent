"""Shared revenue helpers: fee schedule lookup, per-product economics, actual Associates data, value labels.

Every number leaving this module is labelled:
  actual      - from imported Amazon Associates reports (data/revenue/associates.json) or earnings-log.csv
  estimate    - computed from internal verification data (e.g. _price_inr scraped during verification; never published)
  assumption  - a stated scenario input (conversion rate, CTR, basket size)
  missing     - not available; never filled in with a guess
"""
import datetime as dt
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gs_common as gs  # noqa: E402

TARGET_INR = 300_000
TARGET_DATE = dt.date(2027, 2, 28)          # owner's deadline (Feb 2027)
TARGET_DATE_ALT = dt.date(2027, 2, 1)       # secondary column
MIN_CLICKS_FOR_CPC = 30                     # below this, commission/click is "missing" (too little data)
MIN_ORDERS_FOR_CR = 3


def V(value, kind, note=""):
    """A labelled value."""
    out = {"value": value, "kind": kind}
    if note:
        out["note"] = note
    return out


def fee_schedule():
    return gs.load_json(gs.DATA / "revenue" / "fee-schedule.json", {})


def product_type(p):
    try:
        import product_images
        return product_images.product_type(p)
    except Exception:
        return ""


def fee_for(p, fs=None):
    """(fee_category, rate %, confidence, note) for a product, from the official schedule + our mapping."""
    fs = fs or fee_schedule()
    rates = fs.get("rates", {})
    kind = product_type(p)
    price = p.get("_price_inr")
    ov = fs.get("type_overrides", {}).get(kind)
    if ov:
        if "rate_if_price_below_3000" in ov:
            if isinstance(price, (int, float)) and price < 3000:
                return ov["fee_category"], ov["rate_if_price_below_3000"], ov.get("confidence", "likely"), \
                    "audio under Rs 3000 MRP earns 0% (price here is the selling price, MRP may be higher)"
            if price is None:
                return ov["fee_category"], 0.0, "uncertain", "audio product with unknown price: treated as 0% to be safe"
            cat = ov.get("else", "Electronics")
            return cat, rates.get(cat, {}).get("rate"), ov.get("confidence", "likely"), "audio at or above Rs 3000"
        cat = ov["fee_category"]
        return cat, rates.get(cat, {}).get("rate"), ov.get("confidence", "uncertain"), ov.get("why", "type override")
    m = fs.get("catalog_mapping", {}).get(p.get("category"))
    if m:
        cat = m["fee_category"]
        return cat, rates.get(cat, {}).get("rate"), m.get("confidence", "uncertain"), m.get("why", "")
    return "All Other Categories", rates.get("All Other Categories", {}).get("rate", 5.0), "uncertain", "category not mapped"


_MEDIANS = {}


def category_medians():
    """Median internal price per catalog category (for outlier detection); cached per process."""
    if not _MEDIANS:
        by = {}
        for q in gs.load_json(gs.DATA / "products.json", []):
            if isinstance(q.get("_price_inr"), (int, float)) and q["_price_inr"] > 0:
                by.setdefault(q.get("category"), []).append(q["_price_inr"])
        for c, xs in by.items():
            xs.sort()
            _MEDIANS[c] = xs[len(xs) // 2]
    return _MEDIANS


def suspicious_price(p, medians=None):
    """True when the scraped price is implausible (> 3x the category median and above Rs 3000): likely a parse error."""
    price = p.get("_price_inr")
    med = (medians if medians is not None else category_medians()).get(p.get("category"))
    return bool(isinstance(price, (int, float)) and med and price > 3000 and price > 3 * med)


def economics(p, fs=None, medians=None):
    """Per-product price / rate / estimated commission per order, all labelled."""
    cat, rate, conf, note = fee_for(p, fs)
    price = p.get("_price_inr")
    price_v = V(price, "estimate", "selling price seen during verification; internal, not published") \
        if isinstance(price, (int, float)) and price > 0 else V(None, "missing")
    if price_v["value"] and suspicious_price(p, medians):
        price_v = V(None, "missing", f"scraped price ₹{price} looks wrong (over 3x the category median); re-verify")
    if p.get("price_source") in ("pa-api", "network-feed") and isinstance(p.get("price_inr"), (int, float)):
        price_v = V(p["price_inr"], "actual", f"authorized price ({p['price_source']})")
    rate_v = V(rate, "actual" if conf == "likely" else "estimate", f"{cat} ({conf}). {note}".strip())
    comm = round(price_v["value"] * rate / 100, 2) if price_v["value"] and rate is not None else None
    comm_v = V(comm, "estimate", "price x rate for this item alone; Amazon pays on the whole basket") if comm is not None \
        else V(None, "missing", "price unknown")
    return {"fee_category": cat, "fee_confidence": conf, "price_inr": price_v, "rate_pct": rate_v,
            "est_commission_per_order": comm_v}


def associates():
    return gs.load_json(gs.DATA / "revenue" / "associates.json", {"imports": [], "orders": [], "earnings": [], "clicks": []})


def actuals_by_asin(data=None):
    """{asin: {ordered, shipped, revenue, commission, clicks}} from imported Associates reports (actual)."""
    data = data or associates()
    out = {}
    for r in data.get("orders", []):
        a = out.setdefault(r.get("asin"), {"ordered": 0, "shipped": 0, "revenue": 0.0, "commission": 0.0, "clicks": 0})
        a["ordered"] += int(r.get("qty") or 0)
    for r in data.get("earnings", []):
        a = out.setdefault(r.get("asin"), {"ordered": 0, "shipped": 0, "revenue": 0.0, "commission": 0.0, "clicks": 0})
        a["shipped"] += int(r.get("items_shipped") or 0) - int(r.get("returns") or 0)
        a["revenue"] += float(r.get("revenue") or 0)
        a["commission"] += float(r.get("ad_fees") or 0)
    out.pop(None, None)
    return out


def actuals_by_tag(data=None):
    """{tracking_id: {clicks, ordered, shipped, commission}} (actual) from imported reports."""
    data = data or associates()
    out = {}
    def row(t):
        return out.setdefault(t or "unknown", {"clicks": 0, "ordered": 0, "shipped": 0, "commission": 0.0})
    for r in data.get("clicks", []):
        row(r.get("tracking_id"))["clicks"] += int(r.get("clicks") or 0)
        row(r.get("tracking_id"))["ordered"] += int(r.get("qty") or 0) if not data.get("orders") else 0
    for r in data.get("orders", []):
        row(r.get("tracking_id"))["ordered"] += int(r.get("qty") or 0)
    for r in data.get("earnings", []):
        x = row(r.get("tracking_id"))
        x["shipped"] += int(r.get("items_shipped") or 0) - int(r.get("returns") or 0)
        x["commission"] += float(r.get("ad_fees") or 0)
    return out


def earnings_log_totals(month=None):
    """Latest Amazon totals from data/earnings-log.csv (actual, as copied from the dashboard or imports)."""
    import csv
    path = gs.DATA / "earnings-log.csv"
    rows = []
    if path.exists():
        with path.open(newline="") as f:
            rows = [r for r in csv.DictReader(f) if r.get("network") == "amazon" and r.get("month") != "month"]
    if month:
        rows = [r for r in rows if r.get("month") == month]
    clicks = sum(int(float(r.get("clicks") or 0)) for r in rows)
    orders = sum(int(float(r.get("orders") or 0)) for r in rows)
    comm = sum(float(r.get("commission_pending_inr") or 0) + float(r.get("commission_approved_inr") or 0) for r in rows)
    return {"rows": len(rows), "clicks": clicks, "orders": orders, "commission": round(comm, 2)}


def days_left(today=None, target=TARGET_DATE):
    today = today or dt.date.today()
    return max(1, (target - today).days)


def fmt(v):
    """Human text for a labelled value; never prints a missing value as a number."""
    if not isinstance(v, dict):
        return str(v)
    if v.get("value") is None:
        return "unavailable"
    val = v["value"]
    s = f"₹{val:,.2f}" if isinstance(val, float) else (f"{val:,}" if isinstance(val, int) else str(val))
    return f"{s} ({v['kind']})"
