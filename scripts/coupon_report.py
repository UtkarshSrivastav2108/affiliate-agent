#!/usr/bin/env python3
"""Private coupon & affiliate revenue dashboard -> reports/private/ (git-ignored; never published).

  python3 scripts/coupon_report.py                                  # last 30 days
  python3 scripts/coupon_report.py --range this-month --network admitad --status approved
  python3 scripts/coupon_report.py --from 2026-12-01 --to 2026-12-31 --merchant plum
  python3 scripts/coupon_report.py --ga4-events ga4_coupon_events.csv   # optional GA4 export: event_name,coupon_id,event_count[,users]

Rules: referred sales and commission are separate numbers; commission is only what networks reported (never a
guessed %); each status (pending / approved / reversed / paid) is shown on its own. Website engagement (views,
copies, clicks) comes only from a GA4 export you provide; without it those numbers are 'unavailable'.
Attribution: coupon-level only when the network reported a promo code matching our coupon/tracking code;
otherwise campaign (merchant) or network level, labelled as such.
"""
import argparse
import csv
import datetime as dt
import html
import json
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import coupons_lib as cl  # noqa: E402
import conversions_import as ci  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "reports" / "private"
STATUSES = ("pending", "approved", "reversed", "paid")


def date_range(name=None, start=None, end=None, today=None):
    today = today or dt.date.today()
    if start or end:
        return (dt.date.fromisoformat(start) if start else dt.date(2000, 1, 1)), (dt.date.fromisoformat(end) if end else today)
    if name == "today":
        return today, today
    if name == "7d":
        return today - dt.timedelta(days=6), today
    if name == "this-month":
        return today.replace(day=1), today
    if name == "prev-month":
        last = today.replace(day=1) - dt.timedelta(days=1)
        return last.replace(day=1), last
    return today - dt.timedelta(days=29), today


def attribute(conv, db):
    """(level, coupon_id, merchant_slug). level: coupon | campaign | network."""
    code = (conv.get("coupon_code") or "").strip().upper()
    camps = {(c.get("network"), str(c.get("external_id") or "")): c for c in db["campaigns"]}
    camp = camps.get((conv.get("network"), str(conv.get("campaign_external_id") or "")))
    if code:
        for c in db["coupons"]:
            if c.get("network") == conv.get("network") and (c.get("code") or "").upper() == code:
                return "coupon", c["id"], c.get("brand")
        for t in db["tracking_codes"]:
            if t.get("network") == conv.get("network") and t.get("code", "").upper() == code and t.get("approval") == "approved":
                linked = next((c for c in db["coupons"] if c.get("tracking_code_id") == t["id"]), None)
                return ("coupon", linked["id"], t.get("brand")) if linked else ("campaign", None, t.get("brand"))
    if camp:
        return "campaign", None, camp.get("brand")
    return "network", None, None


def load_ga4(path):
    """{coupon_id: {event_name: count}} from a GA4 exploration export (event_name, coupon_id, event_count)."""
    out = defaultdict(lambda: defaultdict(int))
    if not path:
        return None
    with open(path, newline="", encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            low = {k.strip().lower(): v for k, v in r.items()}
            ev, cid = low.get("event_name") or low.get("event name"), low.get("coupon_id") or low.get("coupon id")
            n = low.get("event_count") or low.get("event count") or "0"
            if ev and cid:
                out[cid][ev] += int(float(str(n).replace(",", "") or 0))
    return out


def build(db, convs, start, end, network=None, status=None, merchant=None, coupon=None, ga4=None):
    rows = []
    for c in convs:
        d = c.get("transaction_date")
        if not d or not (start.isoformat() <= d <= end.isoformat()):
            continue
        if network and c.get("network") != network:
            continue
        if status and c.get("status") != status:
            continue
        level, cid, brand = attribute(c, db)
        if merchant and brand != merchant:
            continue
        if coupon and cid != coupon:
            continue
        rows.append({**c, "level": level, "coupon_id": cid, "merchant": brand})
    summ = {"orders": sum(1 for r in rows if r["status"] != "reversed"),
            "referred_sales_paise": sum(r.get("order_value_paise") or 0 for r in rows if r["status"] != "reversed"),
            "orders_without_value": sum(1 for r in rows if r.get("order_value_paise") is None)}
    for s in STATUSES:
        summ[f"commission_{s}_paise"] = sum(r.get("commission_paise") or 0 for r in rows if r["status"] == s)
    summ["currencies"] = sorted({r.get("currency", "INR") for r in rows})
    clicks_total = None
    if ga4 is not None:
        clicks_total = sum(v.get("coupon_get_deal", 0) for v in ga4.values())
    summ["affiliate_clicks"] = clicks_total

    def group(key):
        g = defaultdict(lambda: {"orders": 0, "sales": 0, "commission": 0, "reversed": 0})
        for r in rows:
            k = r.get(key) or ("(not attributed to a coupon)" if key == "coupon_id" else "(unknown)")
            if r["status"] == "reversed":
                g[k]["reversed"] += r.get("commission_paise") or 0
                continue
            g[k]["orders"] += 1
            g[k]["sales"] += r.get("order_value_paise") or 0
            g[k]["commission"] += r.get("commission_paise") or 0
        return dict(g)
    return {"rows": rows, "summary": summ, "by_coupon": group("coupon_id"), "by_merchant": group("merchant"),
            "by_network": group("network"), "ga4": ga4}


def rate(num, den):
    return f"{100 * num / den:.1f}%" if den else "unavailable"


def render_md(rep, db, start, end, filters):
    s = rep["summary"]
    nets = {n["id"]: n for n in db["networks"]}
    L = [f"# Coupon & affiliate revenue ({start} to {end})", "", f"Filters: {filters or 'none'}  ",
         "Sources: commission and orders = network-reported (API or imported CSV); engagement = GA4 export "
         + ("provided" if rep["ga4"] is not None else "not provided (unavailable)") + ".", "",
         "| Metric | Value | Source |", "|---|---|---|",
         f"| Affiliate clicks (Get deal) | {s['affiliate_clicks'] if s['affiliate_clicks'] is not None else 'unavailable'} | GA4 export (events) |",
         f"| Attributed orders (excl. reversed) | {s['orders']} | network-reported |",
         f"| Referred sales | {cl.fmt_inr(s['referred_sales_paise'])} | network-reported" + (f"; {s['orders_without_value']} order(s) had no value" if s['orders_without_value'] else "") + " |"]
    for st in STATUSES:
        L.append(f"| {st.capitalize()} commission | {cl.fmt_inr(s[f'commission_{st}_paise'])} | network-reported |")
    L.append(f"| Conversion rate (orders / clicks) | {rate(s['orders'], s['affiliate_clicks']) if s['affiliate_clicks'] is not None else 'unavailable'} | total events |")
    if len(s["currencies"]) > 1:
        L.append(f"\n**Warning:** mixed currencies {s['currencies']}; totals add raw amounts.")
    L += ["", "## By coupon (coupon-level only when the network reported our code)", "",
          "| Coupon | Views | Copies | Clicks | Orders | Referred sales | Commission | Conv. rate |", "|---|---|---|---|---|---|---|---|"]
    ga = rep["ga4"] or {}
    ids = sorted(set(rep["by_coupon"]) | set(ga), key=lambda k: -rep["by_coupon"].get(k, {}).get("commission", 0))
    for k in ids:
        g = rep["by_coupon"].get(k, {"orders": 0, "sales": 0, "commission": 0})
        ev = ga.get(k, {})
        clicks = ev.get("coupon_get_deal") if ga else None
        L.append(f"| {html.escape(k)} | {ev.get('coupon_view', '—') if ga else 'unavailable'} | {ev.get('coupon_copy', '—') if ga else 'unavailable'} | "
                 f"{clicks if clicks is not None else 'unavailable'} | {g['orders']} | {cl.fmt_inr(g['sales'])} | {cl.fmt_inr(g['commission'])} | "
                 f"{rate(g['orders'], clicks) if clicks else 'unavailable'} |")
    for title, key in (("By merchant", "by_merchant"), ("By network", "by_network")):
        L += ["", f"## {title}", "", "| Name | Orders | Referred sales | Commission (excl. reversed) | Reversed |"
              + (" Last sync |" if key == "by_network" else ""), "|---|---|---|---|---|" + ("---|" if key == "by_network" else "")]
        for k, g in sorted(rep[key].items(), key=lambda kv: -kv[1]["commission"]):
            extra = ""
            if key == "by_network":
                n = nets.get(k, {})
                extra = f" {n.get('last_sync') or 'never'}{' (error: ' + n['last_error'][:60] + ')' if n.get('last_error') else ''} |"
            L.append(f"| {html.escape(str(k))} | {g['orders']} | {cl.fmt_inr(g['sales'])} | {cl.fmt_inr(g['commission'])} | {cl.fmt_inr(g['reversed'])} |{extra}")
    if not rep["rows"]:
        L += ["", "_No conversions in this period yet. Import a network report: scripts/conversions_import.py._"]
    return "\n".join(L) + "\n"


def render_html(md_text):
    body = []
    for line in md_text.splitlines():
        if line.startswith("# "):
            body.append(f"<h1>{html.escape(line[2:])}</h1>")
        elif line.startswith("## "):
            body.append(f"<h2>{html.escape(line[3:])}</h2>")
        elif line.startswith("|") and set(line.replace("|", "").strip()) <= set("-"):
            continue
        elif line.startswith("|"):
            cells = [c.strip() for c in line.strip("|").split("|")]
            body.append("<tr>" + "".join(f"<td>{c}</td>" for c in cells) + "</tr>")
        elif line.strip():
            body.append(f"<p>{html.escape(line)}</p>")
    out, in_table = [], False
    for b in body:
        if b.startswith("<tr>") and not in_table:
            out.append("<table>"); in_table = True
        if not b.startswith("<tr>") and in_table:
            out.append("</table>"); in_table = False
        out.append(b)
    if in_table:
        out.append("</table>")
    return ("<!doctype html><meta charset='utf-8'><title>Coupon revenue (private)</title><meta name='robots' content='noindex'>"
            "<style>body{font:15px system-ui;margin:24px;max-width:1100px}table{border-collapse:collapse;margin:8px 0 20px}"
            "td{border:1px solid #ddd;padding:6px 10px}tr:first-child td{font-weight:700;background:#f6f6f6}</style>"
            + "\n".join(out))


def export_csv(rep, out_dir):
    out_dir.mkdir(parents=True, exist_ok=True)
    with open(out_dir / "conversions.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["network", "transaction_id", "status", "transaction_date", "order_value_inr", "commission_inr", "currency",
                    "attribution_level", "coupon_id", "merchant", "source"])
        for r in rep["rows"]:
            w.writerow([r["network"], r["transaction_id"], r["status"], r.get("transaction_date"),
                        f"{(r.get('order_value_paise') or 0) / 100:.2f}" if r.get("order_value_paise") is not None else "",
                        f"{(r.get('commission_paise') or 0) / 100:.2f}", r.get("currency"), r["level"], r.get("coupon_id") or "",
                        r.get("merchant") or "", r.get("source")])
    for key in ("by_coupon", "by_merchant", "by_network"):
        with open(out_dir / f"{key}.csv", "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["name", "orders", "referred_sales_inr", "commission_inr_excl_reversed", "reversed_commission_inr"])
            for k, g in rep[key].items():
                w.writerow([k, g["orders"], f"{g['sales'] / 100:.2f}", f"{g['commission'] / 100:.2f}", f"{g['reversed'] / 100:.2f}"])


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--range", choices=["today", "7d", "30d", "this-month", "prev-month"], default="30d")
    ap.add_argument("--from", dest="start")
    ap.add_argument("--to", dest="end")
    ap.add_argument("--network")
    ap.add_argument("--status", choices=STATUSES)
    ap.add_argument("--merchant")
    ap.add_argument("--coupon")
    ap.add_argument("--ga4-events")
    a = ap.parse_args(argv)
    start, end = date_range(a.range, a.start, a.end)
    db = cl.load()
    convs = ci.load_store().get("items", [])
    rep = build(db, convs, start, end, a.network, a.status, a.merchant, a.coupon, load_ga4(a.ga4_events))
    filters = ", ".join(f"{k}={v}" for k, v in (("network", a.network), ("status", a.status), ("merchant", a.merchant), ("coupon", a.coupon)) if v)
    md = render_md(rep, db, start, end, filters)
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "coupon-dashboard.md").write_text(md)
    (OUT / "coupon-dashboard.html").write_text(render_html(md))
    export_csv(rep, OUT / "exports")
    print(f"dashboard -> {(OUT / 'coupon-dashboard.html').relative_to(ROOT)} ({len(rep['rows'])} conversion(s); private, git-ignored)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
