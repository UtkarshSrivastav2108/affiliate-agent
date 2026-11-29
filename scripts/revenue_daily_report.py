#!/usr/bin/env python3
"""Daily revenue sprint report -> reports/revenue/<date>.md (+ data/revenue/daily-<date>.json).

Sections: Revenue (actual only) · Products · Channels · Next-day top 3 actions (rule-based) · Products to promote ·
Content to publish · Technical problems · Experiments. Estimates are never shown as actual: every figure is labelled.
Target: ₹3,00,000 commission by 2027-02-28 (secondary 2027-02-01); payout ~60 days after month end.
"""
import datetime as dt
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gs_common as gs  # noqa: E402
import revenue_common as rc  # noqa: E402

NAME = "revenue-report"
CHANNEL_LABEL = {"web": "Website", "telegram": "Telegram", "facebook": "Facebook", "instagram": "Instagram",
                 "pinterest": "Pinterest", "youtube": "YouTube", "reddit": "Reddit", "quora": "Quora",
                 "newsletter": "Newsletter", "whatsapp": "WhatsApp"}


def latest(pattern):
    files = sorted(gs.DATA.glob(pattern))
    return gs.load_json(files[-1], {}) if files else {}


def actions(ctx):
    """Rule-based next-day actions, highest impact first (max 3)."""
    out = []
    if not ctx["imports"]:
        out.append(("Download today's Associates **Orders** report (Reports → Orders → Download CSV) into "
                    "`data/revenue/imports/` — without it no product-level sales data exists.", 100))
    if ctx["link_errors"]:
        out.append((f"Fix {ctx['link_errors']} affiliate link error(s) — see the latest `reports/link-audit-*.md`.", 95))
    if ctx["health_issues"]:
        out.append((f"Fix scheduler problems: {', '.join(ctx['health_issues'][:3])} (reports/health-*.md).", 90))
    if not ctx["channel_tags"]:
        out.append(("Create channel tracking IDs in Associates (Account → Manage Tracking IDs) and set "
                    "AMAZON_TAG_TELEGRAM / _WEB / _FACEBOOK / _INSTAGRAM in .env so orders can be attributed.", 85))
    if ctx["clicks"] >= 50 and ctx["orders"] == 0:
        out.append(("Clicks without orders: rotate the focus list toward everyday products with strong reviews; "
                    "drop items with clicks but no orders after 14 days.", 80))
    if ctx["focus"]:
        f = ctx["focus"][0]
        out.append((f"Push focus #1 everywhere today: {f['title'][:60]} (score {f['score']}).", 70))
    out.append(("Post the ready Quora answers from `data/community/reports/` (manual, ~5 min).", 50))
    return [a for a, _ in sorted(out, key=lambda x: -x[1])][:3]


def build(today=None):
    today = today or dt.date.today()
    data = rc.associates()
    by_asin = rc.actuals_by_asin(data)
    by_tag = rc.actuals_by_tag(data)
    base = rc.earnings_log_totals()
    focus = gs.load_json(gs.DATA / "revenue" / "focus-latest.json", {}).get("focus", [])
    audit = gs.load_json(gs.DATA / "revenue" / "link-audit-latest.json", {})
    health = gs.load_json(gs.DATA / "health.json", {})
    jobs = health.get("jobs") or []
    jobs = jobs.items() if isinstance(jobs, dict) else [(j.get("job"), j) for j in jobs if isinstance(j, dict)]
    issues = [f"{j}: {v.get('status')}" for j, v in jobs if v.get("status") in ("failed", "missed", "not_loaded")]
    products = {gs.product_key(p): p for p in gs.load_json(gs.DATA / "products.json", [])}
    channel_tags = {ch: gs.env(k) for ch, k in gs.CHANNEL_TAG_ENV.items() if gs.env(k)}
    clicks = sum(v["clicks"] for v in by_tag.values()) or base["clicks"]
    orders = sum(v["ordered"] for v in by_tag.values()) or base["orders"]
    commission = round(sum(v["commission"] for v in by_tag.values()) or base["commission"], 2)
    shipped = sum(v["shipped"] for v in by_tag.values())
    ctx = {"imports": data.get("imports", []), "link_errors": audit.get("errors", 0), "health_issues": issues,
           "channel_tags": channel_tags, "clicks": clicks, "orders": orders, "focus": focus}
    days = rc.days_left(today)
    days2 = rc.days_left(today, rc.TARGET_DATE_ALT)
    remaining = int(max(0, rc.TARGET_INR - commission))
    top = lambda key: sorted(((a, v) for a, v in by_asin.items() if v.get(key)), key=lambda x: -x[1][key])[:5]
    stop = [(a, "ordered/clicked but returned everything") for a, v in by_asin.items() if v["ordered"] and v["shipped"] <= 0
            and v.get("commission", 0) == 0][:5]
    stop += [(f["key"], f["reason"]) for f in gs.load_json(gs.DATA / "revenue" / "focus-latest.json", {}).get("excluded", [])][:5]
    stop += [(k, p["_commission_note"]) for k, p in products.items() if p.get("_commission_note")][:10]  # kept out of all channels
    stop = list(dict.fromkeys(stop))
    bundles = sorted((gs.DATA / "content").glob("20*"))
    cal = latest("regional/calendar-*.json")
    exps = gs.load_json(gs.DATA / "revenue" / "experiments.json", {}).get("experiments", [])
    return {
        "date": str(today),
        "revenue": {"commission": rc.V(commission, "actual"), "ordered": rc.V(orders, "actual"),
                    "shipped": rc.V(shipped, "actual") if data.get("earnings") else rc.V(None, "missing", "no earnings report imported"),
                    "clicks": rc.V(clicks, "actual"),
                    "commission_per_click": rc.V(round(commission / clicks, 2), "actual") if clicks >= rc.MIN_CLICKS_FOR_CPC
                    else rc.V(None, "missing", f"needs ≥{rc.MIN_CLICKS_FOR_CPC} clicks"),
                    "conversion": rc.V(round(orders / clicks, 4), "actual") if clicks and orders >= rc.MIN_ORDERS_FOR_CR
                    else rc.V(None, "missing", f"needs ≥{rc.MIN_ORDERS_FOR_CR} orders")},
        "target": {"remaining": remaining, "days_left": days, "per_day": round(remaining / days),
                   "days_left_alt": days2, "per_day_alt": round(remaining / days2)},
        "products": {"top_orders": [(a, v["ordered"], (products.get(a) or {}).get("title", "")[:60]) for a, v in top("ordered")],
                     "top_commission": [(a, round(v["commission"], 2), (products.get(a) or {}).get("title", "")[:60]) for a, v in top("commission")],
                     "stop": stop},
        "channels": [{"channel": CHANNEL_LABEL[ch], "tracking_id": gs.env(k) or None,
                      **({"clicks": rc.V(by_tag[gs.env(k)]["clicks"], "actual"), "ordered": rc.V(by_tag[gs.env(k)]["ordered"], "actual"),
                          "commission": rc.V(round(by_tag[gs.env(k)]["commission"], 2), "actual")}
                         if gs.env(k) and gs.env(k) in by_tag else
                         {"clicks": rc.V(None, "missing"), "ordered": rc.V(None, "missing"), "commission": rc.V(None, "missing")})}
                     for ch, k in gs.CHANNEL_TAG_ENV.items()],
        "actions": actions(ctx),
        "focus": [{"key": f["key"], "title": f["title"][:70], "score": f["score"]} for f in focus],
        "content": {"bundles": len(list(bundles[-1].glob("*.json"))) if bundles else 0, "bundle_dir": str(bundles[-1].relative_to(gs.ROOT)) if bundles else None,
                    "calendar": [{"slot": e.get("slot"), "format": e.get("format"), "category": e.get("category"),
                                  "products": e.get("products")} for e in cal.get("entries", [])]},
        "technical": {"link_errors": audit.get("errors"), "link_warnings": audit.get("warnings"), "health_issues": issues},
        "experiments": [{"id": e["id"], "status": e.get("status"), "end": e.get("end")} for e in exps],
    }


def render(r):
    t = r["target"]
    L = [f"# Revenue sprint — {r['date']}", "",
         f"Target ₹3,00,000 commission by 28 Feb 2027 · remaining ₹{t['remaining']:,} · {t['days_left']} days → "
         f"**₹{t['per_day']:,}/day** (by 1 Feb 2027: {t['days_left_alt']} days → ₹{t['per_day_alt']:,}/day). "
         "Commission is paid ~60 days after month end.", "",
         "## Revenue (actual only)"]
    for k, v in r["revenue"].items():
        L.append(f"- {k.replace('_', ' ')}: {rc.fmt(v)}")
    L += ["", "## Products"]
    L.append("- Top by orders: " + (", ".join(f"{t} ({n})" for _, n, t in r["products"]["top_orders"]) or "unavailable (no orders yet)"))
    L.append("- Top by commission: " + (", ".join(f"{t} (₹{n})" for _, n, t in r["products"]["top_commission"]) or "unavailable"))
    L.append("- Top by clicks: unavailable (Amazon reports clicks per tracking ID/day, not per product)")
    L.append("- Stop promoting: " + ("; ".join(f"{a} — {why}" for a, why in r["products"]["stop"]) or "none flagged"))
    L += ["", "## Channels", "", "| Channel | Tracking ID | Clicks | Ordered | Commission |", "|---|---|---|---|---|"]
    for c in r["channels"]:
        L.append(f"| {c['channel']} | {c['tracking_id'] or 'main Store ID'} | {rc.fmt(c['clicks'])} | {rc.fmt(c['ordered'])} | {rc.fmt(c['commission'])} |")
    L += ["", "## Top 3 actions for tomorrow"] + [f"{i}. {a}" for i, a in enumerate(r["actions"], 1)]
    L += ["", "## Products to promote (focus list)"] + [f"- {f['title']} (score {f['score']})" for f in r["focus"]]
    L += ["", "## Content to publish",
          f"- {r['content']['bundles']} ready bundles in `{r['content']['bundle_dir']}` (Telegram/IG/FB/WhatsApp/newsletter)"]
    L += [f"- {e['slot']}: {e['format']} · {e['category']} · {', '.join(e['products'] or [])}" for e in r["content"]["calendar"]]
    tech = r["technical"]
    L += ["", "## Technical problems",
          f"- Link audit: {tech['link_errors'] if tech['link_errors'] is not None else 'not run'} errors, "
          f"{tech['link_warnings'] if tech['link_warnings'] is not None else '-'} warnings",
          "- Scheduler: " + (", ".join(tech["health_issues"]) or "no failed/missed jobs")]
    L += ["", "## Experiments"] + [f"- {e['id']}: {e['status']}" + (f" (ends {e['end']})" if e.get("end") else "") for e in r["experiments"]]
    return "\n".join(L) + "\n"


def main():
    r = build()
    gs.save_json(gs.private_path(f"revenue/daily-{r['date']}.json"), r)  # revenue stays private (public repo)
    out = gs.ROOT / "reports" / "private" / "revenue" / f"{r['date']}.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(render(r))
    gs.log(NAME, f"revenue report -> {out.relative_to(gs.ROOT)} (₹{r['target']['per_day']:,}/day needed)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
