#!/usr/bin/env python3
"""Revenue model from the real catalog: per-product economics + what it takes to reach ₹3,00,000.

Output: data/revenue/model-<date>.json and reports/revenue-model-<date>.md.
Every value carries a label (actual | estimate | assumption | missing) - see scripts/revenue_common.py.
Primary target date 2027-02-28 (secondary 2027-02-01). Commission earned in a month is paid ~60 days after
month end (official help page), so commission EARNED by February is PAID around April.
"""
import datetime as dt
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gs_common as gs  # noqa: E402
import revenue_common as rc  # noqa: E402

NAME = "revenue-model"
# Scenario inputs: ASSUMPTIONS, not measurements (replace with real data once Associates reports are imported).
SCENARIOS = {
    "conservative": {"click_to_order": 0.03, "visit_to_click": 0.15, "basket_multiplier": 1.0},
    "base": {"click_to_order": 0.05, "visit_to_click": 0.25, "basket_multiplier": 1.3},
    "optimistic": {"click_to_order": 0.08, "visit_to_click": 0.35, "basket_multiplier": 1.6},
}
CHANNELS = ["web", "telegram", "facebook", "instagram", "pinterest", "youtube", "reddit", "quora", "newsletter", "whatsapp"]


def product_rows(products):
    fs, med = rc.fee_schedule(), rc.category_medians()
    act = rc.actuals_by_asin()
    rows = []
    for p in products:
        k = gs.product_key(p)
        eco = rc.economics(p, fs, med)
        a = act.get(p.get("asin"))
        clicks = a["clicks"] if a and a.get("clicks") else None  # per-ASIN clicks are not in Amazon's order/earnings reports
        row = {"key": k, "title": p["title"][:90], "category": p["category"], **eco,
               "rating": rc.V(p.get("_stars"), "actual" if p.get("_stars") else "missing", "seen on the store at verification"),
               "reviews": rc.V(p.get("_reviews"), "actual" if p.get("_reviews") is not None else "missing"),
               "available": rc.V(p.get("_available", True), "actual", "at verification"),
               "ordered": rc.V(a["ordered"], "actual") if a else rc.V(None, "missing", "no Associates report imported"),
               "shipped": rc.V(a["shipped"], "actual") if a else rc.V(None, "missing"),
               "commission": rc.V(round(a["commission"], 2), "actual") if a else rc.V(None, "missing"),
               "clicks": rc.V(clicks, "actual") if clicks else rc.V(None, "missing", "Amazon reports clicks per tracking ID/day, not per product")}
        if a and clicks and clicks >= rc.MIN_CLICKS_FOR_CPC:
            row["commission_per_click"] = rc.V(round(a["commission"] / clicks, 2), "actual")
        else:
            row["commission_per_click"] = rc.V(None, "missing", f"needs ≥{rc.MIN_CLICKS_FOR_CPC} clicks")
        if a and clicks and a["ordered"] >= rc.MIN_ORDERS_FOR_CR:
            row["conversion"] = rc.V(round(a["ordered"] / clicks, 4), "actual")
        else:
            row["conversion"] = rc.V(None, "missing", f"needs ≥{rc.MIN_ORDERS_FOR_CR} orders")
        rows.append(row)
    return rows


def requirements(avg_comm, today, target_date):
    days = rc.days_left(today, target_date)
    per_day = rc.TARGET_INR / days
    out = {"target_date": str(target_date), "days_left": days,
           "required_commission_per_day": rc.V(round(per_day), "assumption", "target / days left")}
    for name, s in SCENARIOS.items():
        per_order = avg_comm * s["basket_multiplier"]
        orders = per_day / per_order
        clicks = orders / s["click_to_order"]
        visits = clicks / s["visit_to_click"]
        out[name] = {"inputs": {k: rc.V(v, "assumption") for k, v in s.items()},
                     "commission_per_order": rc.V(round(per_order, 2), "estimate"),
                     "orders_per_day": rc.V(round(orders), "estimate"),
                     "outbound_clicks_per_day": rc.V(round(clicks), "estimate"),
                     "visitors_per_day": rc.V(round(visits), "estimate")}
    return out


def channel_table():
    by_tag = rc.actuals_by_tag()
    rows = []
    for ch in CHANNELS:
        tag = gs.env(gs.CHANNEL_TAG_ENV[ch])
        a = by_tag.get(tag) if tag else None
        rows.append({"channel": ch, "tracking_id": tag or None,
                     "status": "own tracking ID" if tag else "shares the main Store ID (create a tracking ID to measure it)",
                     "clicks": rc.V(a["clicks"], "actual") if a else rc.V(None, "missing"),
                     "ordered": rc.V(a["ordered"], "actual") if a else rc.V(None, "missing"),
                     "commission": rc.V(round(a["commission"], 2), "actual") if a else rc.V(None, "missing")})
    main = gs.env("AMAZON_TRACKING_ID")
    a = by_tag.get(main)
    rows.append({"channel": "main Store ID (all untagged channels)", "tracking_id": main,
                 "clicks": rc.V(a["clicks"], "actual") if a else rc.V(None, "missing"),
                 "ordered": rc.V(a["ordered"], "actual") if a else rc.V(None, "missing"),
                 "commission": rc.V(round(a["commission"], 2), "actual") if a else rc.V(None, "missing")})
    return rows


def build(today=None):
    today = today or dt.date.today()
    products, _ = gs.eligible_products(gs.load_json(gs.DATA / "products.json", []))
    rows = product_rows(products)
    comms = [r["est_commission_per_order"]["value"] for r in rows if r["est_commission_per_order"]["value"]]
    avg = statistics.mean(comms) if comms else 40.0
    med = statistics.median(comms) if comms else 40.0
    baseline = rc.earnings_log_totals()
    fs = rc.fee_schedule()
    return {
        "date": str(today),
        "baseline": {"clicks": rc.V(baseline["clicks"], "actual", "earnings-log.csv (Associates dashboard)"),
                     "orders": rc.V(baseline["orders"], "actual"), "commission": rc.V(baseline["commission"], "actual")},
        "catalog": {"eligible_products": len(rows),
                    "with_price_estimate": len(comms),
                    "avg_commission_per_order": rc.V(round(avg, 2), "estimate", "mean over products with a price estimate"),
                    "median_commission_per_order": rc.V(round(med, 2), "estimate")},
        "target": {"amount_inr": rc.TARGET_INR,
                   "primary": requirements(avg, today, rc.TARGET_DATE),
                   "secondary": requirements(avg, today, rc.TARGET_DATE_ALT)},
        "payout": fs.get("payout", {}),
        "channels": channel_table(),
        "products": rows,
        "fee_schedule_source": fs.get("source_url"),
    }


def render(m):
    t1, t2 = m["target"]["primary"], m["target"]["secondary"]
    L = [f"# Revenue model ({m['date']})", "",
         "Labels: **actual** = Amazon data · **estimate** = computed from internal verification data · "
         "**assumption** = scenario input · **unavailable** = no data (never guessed).", "",
         "## Baseline (actual)",
         f"- Clicks: {rc.fmt(m['baseline']['clicks'])} · Orders: {rc.fmt(m['baseline']['orders'])} · "
         f"Commission: {rc.fmt(m['baseline']['commission'])}", "",
         "## What ₹3,00,000 takes",
         f"Average commission per order across {m['catalog']['with_price_estimate']} priced products: "
         f"{rc.fmt(m['catalog']['avg_commission_per_order'])} (median {rc.fmt(m['catalog']['median_commission_per_order'])}).", "",
         f"| Scenario | per order | orders/day | clicks/day | visitors/day (by {t1['target_date']}, {t1['days_left']} days) | visitors/day (by {t2['target_date']}) |",
         "|---|---|---|---|---|---|"]
    for name in SCENARIOS:
        a, b = t1[name], t2[name]
        L.append(f"| {name} | {rc.fmt(a['commission_per_order'])} | {a['orders_per_day']['value']:,} | "
                 f"{a['outbound_clicks_per_day']['value']:,} | {a['visitors_per_day']['value']:,} | {b['visitors_per_day']['value']:,} |")
    L += ["", f"Required commission per day: ₹{t1['required_commission_per_day']['value']:,} (by {t1['target_date']}) · "
              f"₹{t2['required_commission_per_day']['value']:,} (by {t2['target_date']}).",
          "Scenario inputs (assumptions): " + "; ".join(
              f"{n}: click→order {s['click_to_order']:.0%}, visit→click {s['visit_to_click']:.0%}, basket ×{s['basket_multiplier']}"
              for n, s in SCENARIOS.items()), "",
          f"**Payout timing:** {m['payout'].get('rule', 'unknown')} {m['payout'].get('implication', '')} "
          "Commission earned by February is paid around April.", "",
          "## Channels (actual only)", "", "| Channel | Tracking ID | Clicks | Ordered | Commission |", "|---|---|---|---|---|"]
    for c in m["channels"]:
        L.append(f"| {c['channel']} | {c['tracking_id'] or '— (uses main)'} | {rc.fmt(c['clicks'])} | {rc.fmt(c['ordered'])} | {rc.fmt(c['commission'])} |")
    top = sorted(m["products"], key=lambda r: -(r["est_commission_per_order"]["value"] or 0))[:15]
    L += ["", "## Highest estimated commission per order (top 15)", "",
          "| Product | Fee category (rate) | Price | Est. commission/order | Rating | Reviews |", "|---|---|---|---|---|---|"]
    for r in top:
        L.append(f"| {r['title'][:55]} | {r['fee_category']} {r['rate_pct']['value']}% ({r['fee_confidence']}) | "
                 f"{rc.fmt(r['price_inr'])} | {rc.fmt(r['est_commission_per_order'])} | {rc.fmt(r['rating'])} | {rc.fmt(r['reviews'])} |")
    missing = [r for r in m["products"] if r["price_inr"]["value"] is None]
    L += ["", f"Products without a usable price estimate: {len(missing)} (re-verification will fill them).",
          f"Fee schedule source: {m['fee_schedule_source']}"]
    return "\n".join(L) + "\n"


def main():
    m = build()
    gs.save_json(gs.private_path(f"revenue/model-{m['date']}.json"), m)
    out = gs.ROOT / "reports" / "private" / f"revenue-model-{m['date']}.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(render(m))
    t = m["target"]["primary"]["base"]
    gs.log(NAME, f"model written; base scenario needs ~{t['visitors_per_day']['value']:,} visitors/day "
                 f"({t['orders_per_day']['value']:,} orders/day) by {m['target']['primary']['target_date']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
