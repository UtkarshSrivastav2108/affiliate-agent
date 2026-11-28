#!/usr/bin/env python3
"""Daily SEO + revenue report. Every metric is tagged actual | estimate | unavailable.

Sources (all optional; missing ones are reported as unavailable, never guessed):
  - Organic search: Search Console API (GSC_REFRESH_TOKEN + GSC_SITE_URL, see scripts/gsc_oauth_setup.py):
    clicks, impressions, CTR, position, top queries/pages for the latest complete day (today - 3).
  - Indexed pages: URL Inspection API for the URLs in deals-site/sitemap.xml (only with --inspect; 2,000/day quota).
  - Outbound clicks: Umami Cloud API (UMAMI_API_KEY + ANALYTICS_UMAMI_WEBSITE_ID): count of the "outbound" event.
  - Commissions: data/earnings-log.csv (owner copies numbers from the Associates / network dashboards).
  - Technical issues: scripts/check_site.py output.
  - Content published/improved: read-only `git log` of deals-site/ since yesterday.
Outputs docs/seo/daily/<date>.md and data/seo/daily/<date>.json.

Run:  python3 scripts/seo_daily_report.py [--date YYYY-MM-DD] [--inspect]
Hook for scripts/daily_run.py (to be added by the coordinator, not here):
    run([PY, "scripts/seo_daily_report.py"])   # after the build/check step, before the summary
"""
import argparse
import csv
import datetime as dt
import json
import re
import subprocess
import sys
import urllib.parse
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gs_common as gs  # noqa: E402
import seo_gsc_report as gscr  # noqa: E402

UMAMI_API = "https://api.umami.is/v1"
INSPECT_API = "https://searchconsole.googleapis.com/v1/urlInspection/index:inspect"


def metric(value, kind, source, note=""):
    return {"value": value, "kind": kind, "source": source, **({"note": note} if note else {})}


def unavailable(source, why):
    return metric(None, "unavailable", source, why)


# ------------------------------------------------------------------ sources

def organic(day, http=gs.http_json):
    status, missing = gs.integration_status("GSC_REFRESH_TOKEN", "GSC_SITE_URL")
    if status != gs.CONFIGURED:
        return {"summary": unavailable("search-console", f"missing {', '.join(missing)}")}
    try:
        token = gscr.access_token(http)
        rows = gscr.api_rows(token, gs.env("GSC_SITE_URL"), day, day, ["page", "query"], http)
    except Exception as e:
        return {"summary": unavailable("search-console", f"API error: {str(e)[:200]}")}
    a = gscr.analyze(rows, [], {})
    return {"summary": metric(a["totals"], "actual", "search-console", f"day {day} (latest complete)"),
            "top_queries": a["top_queries"][:5], "top_pages": a["top_pages"][:5]}


def indexed_pages(http=gs.http_json, limit=50):
    status, missing = gs.integration_status("GSC_REFRESH_TOKEN", "GSC_SITE_URL")
    if status != gs.CONFIGURED:
        return unavailable("url-inspection", f"missing {', '.join(missing)}")
    sm = gs.ROOT / "deals-site" / "sitemap.xml"
    urls = re.findall(r"<loc>([^<]+)</loc>", sm.read_text()) if sm.exists() else []
    if not urls:
        return unavailable("url-inspection", "no sitemap URLs")
    try:
        token = gscr.access_token(http)
        verdicts = {}
        for u in urls[:limit]:
            res = http("POST", INSPECT_API, headers={"Authorization": f"Bearer {token}"},
                       body={"inspectionUrl": u, "siteUrl": gs.env("GSC_SITE_URL")})
            verdicts[u] = res.get("inspectionResult", {}).get("indexStatusResult", {}).get("verdict", "UNKNOWN")
    except Exception as e:
        return unavailable("url-inspection", f"API error: {str(e)[:200]}")
    passed = sum(1 for v in verdicts.values() if v == "PASS")
    return metric({"indexed": passed, "checked": len(verdicts), "sitemap_urls": len(urls),
                   "not_indexed": sorted(u for u, v in verdicts.items() if v != "PASS")}, "actual", "url-inspection")


def outbound_clicks(start, end, http=gs.http_json):
    """Umami Cloud event metrics for [start, end] (dates, inclusive)."""
    status, missing = gs.integration_status("UMAMI_API_KEY", "ANALYTICS_UMAMI_WEBSITE_ID")
    if status != gs.CONFIGURED:
        return unavailable("umami", f"missing {', '.join(missing)}")
    t0 = int(dt.datetime.combine(start, dt.time.min).timestamp() * 1000)
    t1 = int(dt.datetime.combine(end, dt.time.max).timestamp() * 1000)
    url = (f"{UMAMI_API}/websites/{urllib.parse.quote(gs.env('ANALYTICS_UMAMI_WEBSITE_ID'))}/metrics?"
           + urllib.parse.urlencode({"type": "event", "startAt": t0, "endAt": t1}))
    try:
        rows = http("GET", url, headers={"x-umami-api-key": gs.env("UMAMI_API_KEY"), "Accept": "application/json"})
    except Exception as e:
        return unavailable("umami", f"API error: {str(e)[:200]}")
    events = {r.get("x"): r.get("y", 0) for r in (rows if isinstance(rows, list) else [])}
    # track.js sends "outbound"; the redesigned site.js sends "affiliate_outbound_clicked". If one click fires
    # both, summing would double count, so the larger of the two is used.
    out = max(events.get("outbound", 0), events.get("affiliate_outbound_clicked", 0))
    return metric({"outbound": out, "events": events}, "actual", "umami",
                  f"{start} to {end}; outbound = max('outbound', 'affiliate_outbound_clicked')")


def commissions(month, path=None):
    """Month-to-date totals per network from the owner-maintained earnings log."""
    path = Path(path or gs.DATA / "earnings-log.csv")
    if not path.exists():
        return unavailable("earnings-log", "data/earnings-log.csv missing")
    tot, rows = {}, 0
    with path.open(newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            if (r.get("month") or "") != month:
                continue
            rows += 1
            n = tot.setdefault(r.get("network") or "?", {"clicks": 0, "orders": 0, "pending": 0.0, "approved": 0.0, "paid": 0.0})
            num = lambda k: float((r.get(k) or "0").replace(",", "") or 0)
            n["clicks"] += int(num("clicks"))
            n["orders"] += int(num("orders"))
            n["pending"] += num("commission_pending_inr")
            n["approved"] += num("commission_approved_inr")
            n["paid"] += num("commission_paid_inr")
    if not rows:
        return unavailable("earnings-log", f"no rows for {month}")
    return metric(tot, "actual", "earnings-log", "copied from network dashboards by the owner; pending amounts are not cash")


def technical_issues(run=subprocess.run):
    r = run([sys.executable, str(gs.ROOT / "scripts" / "check_site.py")], capture_output=True, text=True, cwd=gs.ROOT)
    out = (r.stdout or "") + (r.stderr or "")
    errors = [l.strip() for l in out.splitlines() if l.startswith(("ERROR", "  ERROR")) or l.strip().startswith("ERROR")]
    warnings = [l.strip() for l in out.splitlines() if l.strip().startswith("WARN")]
    return metric({"ok": r.returncode == 0 and not errors, "errors": errors[:20], "warnings": warnings[:20]},
                  "actual", "check_site.py")


def content_changes(since, run=subprocess.run):
    r = run(["git", "log", f"--since={since}", "--name-only", "--pretty=format:%h %ad %s", "--date=short", "--", "deals-site/"],
            capture_output=True, text=True, cwd=gs.ROOT)
    if r.returncode != 0:
        return unavailable("git", "git log failed")
    commits = [l for l in r.stdout.splitlines() if re.match(r"^[0-9a-f]{7,} ", l)]
    files = sorted({l for l in r.stdout.splitlines() if l.startswith("deals-site/")})
    return metric({"commits": commits, "files": files}, "actual", "git log",
                  "committed changes only; local uncommitted edits are not live")


# ------------------------------------------------------------------ report

def build(today=None, inspect=False, http=gs.http_json, run=subprocess.run):
    today = today or dt.date.today()
    gsc_day = today - dt.timedelta(days=gscr.DATA_LAG_DAYS)
    month_start = today.replace(day=1)
    rep = {"date": str(today),
           "organic": organic(gsc_day, http),
           "indexed_pages": indexed_pages(http) if inspect else unavailable("url-inspection", "run with --inspect"),
           "outbound_clicks_today": outbound_clicks(today, today, http),
           "outbound_clicks_mtd": outbound_clicks(month_start, today, http),
           "commissions_mtd": commissions(today.strftime("%Y-%m")),
           "technical": technical_issues(run),
           "content": content_changes(str(today - dt.timedelta(days=1)), run)}
    com, out = rep["commissions_mtd"], rep["outbound_clicks_mtd"]
    if com["kind"] == "actual" and out["kind"] == "actual" and out["value"]["outbound"]:
        earned = sum(n["pending"] + n["approved"] + n["paid"] for n in com["value"].values())
        rep["revenue_per_outbound_click"] = metric(round(earned / out["value"]["outbound"], 2), "actual",
                                                   "earnings-log + umami", "month to date; includes pending commission")
    else:
        rep["revenue_per_outbound_click"] = unavailable("earnings-log + umami", "needs both commissions and outbound clicks")
    return rep


def fmt(m):
    if m["kind"] == "unavailable":
        return f"unavailable ({m.get('note', '')})"
    return f"{json.dumps(m['value'], ensure_ascii=False)} [{m['kind']}, {m['source']}]"


def render(rep):
    lines = [f"# Daily SEO & revenue report ({rep['date']})", "",
             "Tags: actual = measured data; estimate = labelled assumption; unavailable = no source connected.", "",
             "| Metric | Value |", "|---|---|"]
    o = rep["organic"]["summary"]
    lines.append(f"| Organic search (GSC) | {fmt(o)} |")
    lines.append(f"| Indexed pages | {fmt(rep['indexed_pages'])} |")
    lines.append(f"| Outbound clicks today | {fmt(rep['outbound_clicks_today'])} |")
    lines.append(f"| Outbound clicks month to date | {fmt(rep['outbound_clicks_mtd'])} |")
    lines.append(f"| Commissions month to date | {fmt(rep['commissions_mtd'])} |")
    lines.append(f"| Revenue per outbound click | {fmt(rep['revenue_per_outbound_click'])} |")
    t = rep["technical"]["value"] or {}
    lines.append(f"| Technical check | {'OK' if t.get('ok') else 'issues: ' + '; '.join(t.get('errors', [])[:5])} |")
    c = rep["content"]
    lines.append(f"| Content changes since yesterday | {len(c['value']['commits']) if c['kind'] == 'actual' else 'unavailable'} commits |")
    for title, key, col in (("Top queries", "top_queries", "query"), ("Top pages", "top_pages", "page")):
        rows = rep["organic"].get(key) or []
        if rows:
            lines += ["", f"## {title}", "", f"| {col} | clicks | impressions | ctr | position |", "|---|---|---|---|---|"]
            lines += [f"| {r[col]} | {r['clicks']} | {r['impressions']} | {r['ctr'] * 100:.1f}% | {r['position']} |" for r in rows]
    if c["kind"] == "actual" and c["value"]["files"]:
        lines += ["", "## Pages changed", ""] + [f"- {f}" for f in c["value"]["files"][:30]]
    return "\n".join(lines) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--date")
    ap.add_argument("--inspect", action="store_true")
    a = ap.parse_args(argv)
    rep = build(dt.date.fromisoformat(a.date) if a.date else None, a.inspect)
    gs.save_json(gs.DATA / "seo" / "daily" / f"{rep['date']}.json", rep)
    doc = gs.ROOT / "docs" / "seo" / "daily" / f"{rep['date']}.md"
    doc.parent.mkdir(parents=True, exist_ok=True)
    doc.write_text(render(rep))
    print(f"daily SEO report -> {doc.relative_to(gs.ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
