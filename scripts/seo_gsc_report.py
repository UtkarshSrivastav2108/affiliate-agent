#!/usr/bin/env python3
"""Search Console performance report: what to fix first.

Data: Search Analytics API (last 28 days by page+query, plus the previous 28 days by page), using
GSC_REFRESH_TOKEN + GSC_SITE_URL from scripts/gsc_oauth_setup.py; or a CSV export via --csv
(columns page,query,clicks,impressions,ctr,position; GSC's own "Top queries"/"Top pages" headers work too).
Without either: NOT_CONFIGURED report, exit 0.

Findings (thresholds are labelled, tune them as data grows):
  - low_ctr_pages: impressions >= LOW_CTR_MIN_IMPR and CTR < LOW_CTR_MAX
  - striking_distance: queries at average position 8-20 with impressions >= STRIKE_MIN_IMPR
  - declining_pages: clicks down >= 30% vs previous period (previous clicks >= 5), or impressions down >= 40%
  - content_gaps: queries with impressions that no keyword-map cluster covers

Outputs data/seo/gsc-<date>.json and docs/seo/gsc-report-<date>.md.
Run:  python3 scripts/seo_gsc_report.py [--csv export.csv] [--prev-csv previous.csv] [--date YYYY-MM-DD]
"""
import argparse
import csv
import datetime as dt
import json
import re
import sys
import urllib.parse
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gs_common as gs  # noqa: E402

API = "https://www.googleapis.com/webmasters/v3/sites/{site}/searchAnalytics/query"
LOW_CTR_MIN_IMPR, LOW_CTR_MAX = 100, 0.02
STRIKE_MIN_IMPR = 10
DATA_LAG_DAYS = 3  # Search Console data is complete after ~2-3 days


# ------------------------------------------------------------------ data

def access_token(http=gs.http_json):
    cid = gs.env("GSC_CLIENT_ID") or gs.env("YT_CLIENT_ID")
    sec = gs.env("GSC_CLIENT_SECRET") or gs.env("YT_CLIENT_SECRET")
    tok = http("POST", "https://oauth2.googleapis.com/token",
               headers={"Content-Type": "application/x-www-form-urlencoded"},
               body={"client_id": cid, "client_secret": sec, "refresh_token": gs.env("GSC_REFRESH_TOKEN"),
                     "grant_type": "refresh_token"})
    return tok["access_token"]


def periods(today):
    end = today - dt.timedelta(days=DATA_LAG_DAYS)
    start = end - dt.timedelta(days=27)
    pend = start - dt.timedelta(days=1)
    return (start, end), (pend - dt.timedelta(days=27), pend)


def api_rows(token, site, start, end, dimensions, http=gs.http_json):
    rows, start_row = [], 0
    while True:
        res = http("POST", API.format(site=urllib.parse.quote(site, safe="")),
                   headers={"Authorization": f"Bearer {token}"},
                   body={"startDate": str(start), "endDate": str(end), "dimensions": dimensions,
                         "rowLimit": 25000, "startRow": start_row})
        batch = res.get("rows", [])
        for r in batch:
            row = dict(zip(dimensions, r["keys"]))
            row.update(clicks=r.get("clicks", 0), impressions=r.get("impressions", 0),
                       ctr=r.get("ctr", 0.0), position=r.get("position", 0.0))
            rows.append(row)
        if len(batch) < 25000:
            return rows
        start_row += 25000


HEADERS = {"top queries": "query", "query": "query", "queries": "query", "top pages": "page", "page": "page",
           "pages": "page", "clicks": "clicks", "impressions": "impressions", "ctr": "ctr", "position": "position"}


def read_csv(path):
    rows = []
    with open(path, newline="", encoding="utf-8-sig") as f:
        for raw in csv.DictReader(f):
            r = {HEADERS.get(k.strip().lower(), k.strip().lower()): (v or "").strip() for k, v in raw.items() if k}
            ctr = r.get("ctr", "0").rstrip("%")
            rows.append({"page": r.get("page", ""), "query": r.get("query", ""),
                         "clicks": int(float(r.get("clicks") or 0)), "impressions": int(float(r.get("impressions") or 0)),
                         "ctr": float(ctr or 0) / (100 if "%" in r.get("ctr", "") or float(ctr or 0) > 1 else 1),
                         "position": float(r.get("position") or 0)})
    return rows


# ------------------------------------------------------------------ analysis (pure)

def by(rows, key):
    out = {}
    for r in rows:
        k = r.get(key) or ""
        if not k:
            continue
        a = out.setdefault(k, {key: k, "clicks": 0, "impressions": 0, "_pos": 0.0})
        a["clicks"] += r["clicks"]
        a["impressions"] += r["impressions"]
        a["_pos"] += r["position"] * r["impressions"]
    for a in out.values():
        a["ctr"] = round(a["clicks"] / a["impressions"], 4) if a["impressions"] else 0.0
        a["position"] = round(a.pop("_pos") / a["impressions"], 1) if a["impressions"] else 0.0
    return out


def low_ctr_pages(pages, min_impr=LOW_CTR_MIN_IMPR, max_ctr=LOW_CTR_MAX):
    return sorted((p for p in pages.values() if p["impressions"] >= min_impr and p["ctr"] < max_ctr),
                  key=lambda p: -p["impressions"])


def striking_distance(queries, min_impr=STRIKE_MIN_IMPR):
    return sorted((q for q in queries.values() if 8 <= q["position"] <= 20 and q["impressions"] >= min_impr),
                  key=lambda q: -q["impressions"])


def declining_pages(cur, prev):
    out = []
    for page, p in prev.items():
        c = cur.get(page, {"clicks": 0, "impressions": 0})
        clicks_drop = p["clicks"] >= 5 and c["clicks"] <= 0.7 * p["clicks"]
        impr_drop = p["impressions"] >= 50 and c["impressions"] <= 0.6 * p["impressions"]
        if clicks_drop or impr_drop:
            out.append({"page": page, "clicks_prev": p["clicks"], "clicks_now": c["clicks"],
                        "impressions_prev": p["impressions"], "impressions_now": c["impressions"]})
    return sorted(out, key=lambda x: x["clicks_now"] - x["clicks_prev"])


def tokens(s):
    return {t for t in re.findall(r"[a-z0-9]+", s.lower()) if len(t) > 2 and t not in {"for", "the", "and", "best", "with"}}


def content_gaps(queries, keyword_map):
    covered = [tokens(q) for c in keyword_map.get("clusters", []) for q in c.get("queries", [])]
    gaps = []
    for q in queries.values():
        t = tokens(q["query"])
        if not t:
            continue
        best = max((len(t & c) / len(t) for c in covered), default=0)
        if best < 0.5:
            gaps.append(q)
    return sorted(gaps, key=lambda q: -q["impressions"])


def analyze(rows, prev_rows, keyword_map):
    pages, queries = by(rows, "page"), by(rows, "query")
    total_clicks = sum(r["clicks"] for r in rows)
    total_impr = sum(r["impressions"] for r in rows)
    return {"totals": {"clicks": total_clicks, "impressions": total_impr,
                       "ctr": round(total_clicks / total_impr, 4) if total_impr else 0.0,
                       "pages": len(pages), "queries": len(queries)},
            "top_pages": sorted(pages.values(), key=lambda p: -p["clicks"])[:15],
            "top_queries": sorted(queries.values(), key=lambda q: -q["clicks"])[:20],
            "low_ctr_pages": low_ctr_pages(pages)[:20],
            "striking_distance": striking_distance(queries)[:30],
            "declining_pages": declining_pages(pages, by(prev_rows, "page"))[:20] if prev_rows else [],
            "content_gaps": content_gaps(queries, keyword_map)[:30]}


# ------------------------------------------------------------------ output

def render(report):
    if report["status"] != "ok":
        return (f"# Search Console report ({report['date']})\n\nStatus: **{report['status']}**. {report.get('reason', '')}\n\n"
                "Set up: enable 'Google Search Console API' in the Google Cloud project, then run "
                "`python3 scripts/gsc_oauth_setup.py`, or pass a GSC export with `--csv`.\n")
    a, t = report["analysis"], report["analysis"]["totals"]
    pct = lambda x: f"{x * 100:.1f}%"
    lines = [f"# Search Console report ({report['date']})", "",
             f"Period: {report['period'][0]} to {report['period'][1]} (source: {report['source']}). All numbers are actual GSC data.", "",
             f"- Clicks {t['clicks']}, impressions {t['impressions']}, CTR {pct(t['ctr'])}, pages {t['pages']}, queries {t['queries']}", ""]

    def table(title, rows, cols, why):
        lines.extend([f"## {title}", "", why, ""])
        if not rows:
            lines.extend(["None.", ""])
            return
        lines.append("| " + " | ".join(cols) + " |")
        lines.append("|" + "---|" * len(cols))
        for r in rows:
            lines.append("| " + " | ".join(pct(r[c]) if c == "ctr" else str(r.get(c, "")) for c in cols) + " |")
        lines.append("")
    table("Fix titles first: high impressions, low CTR", a["low_ctr_pages"], ["page", "impressions", "clicks", "ctr", "position"],
          f"Pages with at least {LOW_CTR_MIN_IMPR} impressions and CTR under {pct(LOW_CTR_MAX)}. See docs/seo/ctr-process.md.")
    table("Striking distance: positions 8-20", a["striking_distance"], ["query", "impressions", "clicks", "position"],
          "Improve the matching section and internal links; these can move to page one.")
    table("Declining pages vs previous 28 days", a["declining_pages"],
          ["page", "clicks_prev", "clicks_now", "impressions_prev", "impressions_now"], "Check for lost rankings, removed content or indexing problems.")
    table("Content gaps: impressions without a matching cluster", a["content_gaps"], ["query", "impressions", "position"],
          "Add the query to data/seo/keyword-map.json if it fits our products; consider a section or guide.")
    table("Top queries", a["top_queries"], ["query", "clicks", "impressions", "ctr", "position"], "")
    table("Top pages", a["top_pages"], ["page", "clicks", "impressions", "ctr", "position"], "")
    return "\n".join(lines) + "\n"


def build(today=None, csv_path=None, prev_csv=None, http=gs.http_json):
    today = today or dt.date.today()
    km = gs.load_json(gs.DATA / "seo" / "keyword-map.json", {})
    (start, end), (pstart, pend) = periods(today)
    if csv_path:
        rows = read_csv(csv_path)
        prev = read_csv(prev_csv) if prev_csv else []
        return {"date": str(today), "status": "ok", "source": f"csv:{Path(csv_path).name}",
                "period": [str(start), str(end)], "analysis": analyze(rows, prev, km)}
    status, missing = gs.integration_status("GSC_REFRESH_TOKEN", "GSC_SITE_URL")
    if status != gs.CONFIGURED:
        return {"date": str(today), "status": gs.NOT_CONFIGURED, "reason": f"missing {', '.join(missing)}"}
    try:
        token = access_token(http)
        site = gs.env("GSC_SITE_URL")
        rows = api_rows(token, site, start, end, ["page", "query"], http)
        prev = api_rows(token, site, pstart, pend, ["page"], http)
    except Exception as e:  # report the failure instead of crashing the daily run
        return {"date": str(today), "status": "error", "reason": str(e)[:300]}
    return {"date": str(today), "status": "ok", "source": "api", "period": [str(start), str(end)],
            "analysis": analyze(rows, prev, km)}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv")
    ap.add_argument("--prev-csv")
    ap.add_argument("--date")
    a = ap.parse_args(argv)
    today = dt.date.fromisoformat(a.date) if a.date else None
    report = build(today, a.csv, a.prev_csv)
    gs.save_json(gs.DATA / "seo" / f"gsc-{report['date']}.json", report)
    doc = gs.ROOT / "docs" / "seo" / f"gsc-report-{report['date']}.md"
    doc.parent.mkdir(parents=True, exist_ok=True)
    doc.write_text(render(report))
    print(f"GSC report: {report['status']} -> {doc.relative_to(gs.ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
