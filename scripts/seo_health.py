#!/usr/bin/env python3
"""SEO & analytics health: real numbers only, "Not connected" / "No data available" instead of misleading zeros.

  site       indexable / noindex page counts, sitemap URLs, canonical problems, sitemap-vs-noindex conflicts
             (read from the built deals-site/, no network)
  inspection Google's own index status for every sitemap URL (Search Console URL Inspection API, read-only scope
             already granted for GSC; 25 URLs/day is far below the 2,000/day quota) -> data/seo/url-inspection-latest.json
  gsc        clicks / impressions from the latest data/seo/gsc-*.json (scripts/seo_gsc_report.py)
  ga4        sessions, users, organic sessions, affiliate clicks, top landing pages, top categories
             (scripts/ga4_report.py; needs the one-time GA4 OAuth)
  tracking   GA4 id configured, consent mode, production-only tags, Amazon tags on every link (pre-deploy gate)

The admin dashboard (scripts/admin_dashboard.py, encrypted) renders section_html(gather()). Secrets never leave the
server side: this module only writes counts into the encrypted page and data/seo/*.json (no tokens).

Run:  python3 scripts/seo_health.py            # print the summary
      python3 scripts/seo_health.py inspect    # refresh URL inspection (cloud: SEO agent / morning run)
"""
import datetime as dt
import html
import json
import re
import sys
import urllib.parse
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gs_common as gs  # noqa: E402

SITE = gs.ROOT / "deals-site"
INSPECTION = gs.DATA / "seo" / "url-inspection-latest.json"
INSPECT_API = "https://searchconsole.googleapis.com/v1/urlInspection/index:inspect"
NA, NC = "No data available", "Not connected"


# ------------------------------------------------------------------ on-site index audit (built files)

def _meta(text, name):
    m = re.search(rf'<meta name="{name}" content="([^"]*)"', text)
    return m.group(1) if m else ""


def site_audit(site=SITE):
    base = __import__("site_layout").SITE_URL
    sm = site / "sitemap.xml"
    locs = re.findall(r"<loc>([^<]+)</loc>", sm.read_text()) if sm.exists() else []
    pages = [p for p in site.rglob("*.html") if not any(x.startswith("zz-") for x in p.relative_to(site).parts)
             and not re.match(r"google[0-9a-f]+\.html$", p.name)]
    indexable, noindex, canon_bad, conflicts = [], [], [], []
    for p in pages:
        t = p.read_text(encoding="utf-8", errors="replace")
        rel = "/" + str(p.relative_to(site))
        url = base + ("/" if rel == "/index.html" else rel)
        if "noindex" in _meta(t, "robots"):
            noindex.append(rel)
            if url in locs:
                conflicts.append(rel)
            continue
        indexable.append(rel)
        c = re.search(r'<link rel="canonical" href="([^"]+)"', t)
        if not c or c.group(1) != url:
            canon_bad.append(rel)
    groups = {}
    for r in noindex:
        g = "product pages (/p/)" if r.startswith("/p/") else r
        groups[g] = groups.get(g, 0) + 1
    return {"pages": len(pages), "indexable": len(indexable), "noindex": len(noindex), "noindex_groups": groups,
            "sitemap_urls": len(locs), "canonical_issues": canon_bad, "sitemap_noindex_conflicts": conflicts,
            "indexable_not_in_sitemap": [r for r in indexable if (base + ("/" if r == "/index.html" else r)) not in locs]}


# ------------------------------------------------------------------ Google's index status (URL Inspection API)

def inspect(site=SITE, http=gs.http_json, today=None, limit=60):
    """Inspect every sitemap URL once; write INSPECTION. Returns the saved dict (status NOT_CONFIGURED when GSC is not set up)."""
    status, missing = gs.integration_status("GSC_REFRESH_TOKEN", "GSC_SITE_URL")
    out = {"date": (today or dt.date.today()).isoformat()}
    if status != gs.CONFIGURED:
        out.update(status="NOT_CONFIGURED", reason=f"missing {', '.join(missing)}")
        gs.save_json(INSPECTION, out)
        return out
    import seo_gsc_report
    token = seo_gsc_report.access_token(http)
    prop = gs.env("GSC_SITE_URL")
    locs = re.findall(r"<loc>([^<]+)</loc>", (site / "sitemap.xml").read_text())[:limit]
    results, errors = {}, {}
    for u in locs:
        try:
            r = http("POST", INSPECT_API, headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
                     body=json.dumps({"inspectionUrl": u, "siteUrl": prop}).encode(), timeout=60)
            ir = ((r or {}).get("inspectionResult") or {}).get("indexStatusResult") or {}
            results[u] = {"verdict": ir.get("verdict"), "coverageState": ir.get("coverageState"),
                          "lastCrawlTime": ir.get("lastCrawlTime"), "googleCanonical": ir.get("googleCanonical"),
                          "robotsTxtState": ir.get("robotsTxtState"), "indexingState": ir.get("indexingState")}
        except Exception as e:  # noqa: BLE001 - one URL failing must not stop the rest
            errors[u] = str(e)[:160]
    sitemaps = []
    try:  # Search Console's view of our submitted sitemap(s): when Google last read it, errors (read-only API)
        r = http("GET", f"https://www.googleapis.com/webmasters/v3/sites/{urllib.parse.quote(prop, safe='')}/sitemaps",
                 headers={"Authorization": f"Bearer {token}"}, timeout=60)
        sitemaps = [{k: s.get(k) for k in ("path", "lastSubmitted", "lastDownloaded", "isPending", "errors", "warnings")}
                    for s in (r or {}).get("sitemap", [])]
    except Exception as e:  # noqa: BLE001
        errors["sitemaps"] = str(e)[:160]
    out.update(status="ok", checked=len(results), results=results, errors=errors, sitemaps=sitemaps)
    gs.save_json(INSPECTION, out)
    return out


def inspection_summary():
    d = gs.load_json(INSPECTION, {})
    if d.get("status") != "ok" or not d.get("results"):
        return {"status": NC if d.get("status") == "NOT_CONFIGURED" else NA, "date": d.get("date")}
    states = {}
    for r in d["results"].values():
        states[r.get("coverageState") or "unknown"] = states.get(r.get("coverageState") or "unknown", 0) + 1
    indexed = sum(1 for r in d["results"].values() if r.get("verdict") == "PASS")
    return {"status": "ok", "date": d.get("date"), "checked": d.get("checked"), "indexed": indexed, "states": states,
            "errors": len(d.get("errors") or {}), "sitemaps": d.get("sitemaps") or []}


# ------------------------------------------------------------------ Search Console + GA4

def gsc_summary():
    files = sorted((gs.DATA / "seo").glob("gsc-*.json"))
    if not files:
        return {"status": NA}
    g = gs.load_json(files[-1], {})
    if g.get("status") != "ok":
        return {"status": NC if g.get("status") == "NOT_CONFIGURED" else NA, "date": g.get("date")}
    a = g.get("analysis") or {}
    return {"status": "ok", "date": g.get("date"), "period": g.get("period"), **(a.get("totals") or {}),
            "top_pages": (a.get("top_pages") or [])[:5]}


def ga4_summary(today=None, http=gs.http_json):
    import ga4_report
    today = today or dt.date.today()
    start, end = today - dt.timedelta(days=28), today - dt.timedelta(days=1)
    try:
        d = ga4_report.week_data(start, end, http=http)
    except ga4_report.NotConnected as e:
        return {"status": NC, "reason": str(e)[:160]}
    except Exception as e:  # noqa: BLE001
        return {"status": NA, "reason": str(e)[:160]}
    ch, t = d["channels"], d["totals"]
    cats = {}
    for page, evs in (d.get("page_events") or {}).items():
        n = evs.get("view_category", 0)
        if n:
            cats[page] = cats.get(page, 0) + n
    return {"status": "ok", "start": d["start"], "end": d["end"], "sessions": t["sessions"], "users": t["users"],
            "organic_sessions": (ch.get("Google organic") or {}).get("sessions", 0), "affiliate_clicks": t["outbound"],
            "deal_clicks": t["deal_clicks"], "landing": d.get("landing", [])[:5],
            "top_categories": sorted(cats.items(), key=lambda x: -x[1])[:5]}


def tracking_health(site=SITE):
    idx = (site / "index.html").read_text(encoding="utf-8") if (site / "index.html").exists() else ""
    m = re.search(r"window\.GS_ANALYTICS=(\{[^<]*?\});", idx)
    cfg = json.loads(m.group(1)) if m else {}
    gate = gs.load_json(gs.DATA / "predeploy-gate.json", {})
    tags = ((gate.get("checks") or {}).get("tags") or {})
    track = (site / "track.js").read_text() if (site / "track.js").exists() else ""
    return {"ga4_id": cfg.get("ga") or cfg.get("gtm") or "", "consent_default_denied": "analytics_storage:'denied'" in idx,
            "production_host_only": bool(cfg.get("host")), "host": cfg.get("host", ""),
            "affiliate_click_event": '"affiliate_click"' in track, "amazon_tags_ok": tags.get("pass"),
            "tags_detail": tags.get("detail", "")}


def image_summary():
    """Image coverage from the last build (data/product-images.json) + owner inbox + Creators API status."""
    m = gs.load_json(gs.DATA / "product-images.json", {})
    kinds = {}
    for e in (m.values() if isinstance(m, dict) else []):
        if isinstance(e, dict):
            k = "exact" if e.get("image_status") == "verified_exact" else ("similar" if e.get("kind") == "representative" else "panel")
            kinds[k] = kinds.get(k, 0) + 1
    try:
        import image_library as lib
        waiting = len(lib.inbox_files())
    except Exception:  # noqa: BLE001
        waiting = 0
    st, _ = gs.integration_status("AMAZON_CREATORS_CLIENT_ID", "AMAZON_CREATORS_CLIENT_SECRET")
    return {"total": sum(kinds.values()), **{k: kinds.get(k, 0) for k in ("exact", "similar", "panel")},
            "inbox_waiting": waiting, "creators_api": "connected" if st == gs.CONFIGURED else NC}


def gather(site=SITE, today=None, http=gs.http_json, ga4=True):
    return {"site": site_audit(site), "inspection": inspection_summary(), "gsc": gsc_summary(),
            "ga4": ga4_summary(today, http) if ga4 else {"status": NA}, "tracking": tracking_health(site),
            "images": image_summary()}


# ------------------------------------------------------------------ dashboard section

def section_html(h):
    e = html.escape
    s, ins, gsc, ga, tr = h["site"], h["inspection"], h["gsc"], h["ga4"], h["tracking"]
    row = lambda k, v: f"<tr><th>{e(k)}</th><td>{v}</td></tr>"
    na = lambda d: f'<span class="m">{e(d.get("status") or NA)}{(" — " + e(d["reason"])) if d.get("reason") else ""}</span>'
    if ins.get("status") == "ok":
        idx = f"{ins['indexed']} of {ins['checked']} sitemap URLs (checked {e(str(ins['date']))})"
        states = ", ".join(f"{e(k)}: {v}" for k, v in sorted(ins["states"].items()))
    else:
        idx, states = na(ins), na(ins)
    if gsc.get("status") == "ok":
        g = f"{gsc.get('clicks', 0)} clicks · {gsc.get('impressions', 0)} impressions ({e(' to '.join(gsc.get('period') or []))})"
        g += " — Google has not shown the site in search yet" if not gsc.get("impressions") else ""
    else:
        g = na(gsc)
    if ga.get("status") == "ok":
        ga_rows = (row("GA4 sessions / users (28 days)", f"{ga['sessions']} / {ga['users']}")
                   + row("Organic sessions", str(ga["organic_sessions"]))
                   + row("Affiliate outbound clicks", f"{ga['affiliate_clicks']} (+{ga['deal_clicks']} coupon get-deal)")
                   + row("Top landing pages", ", ".join(f"{e(x.get('landingPage', ''))} ({x.get('sessions')})" for x in ga["landing"]) or NA)
                   + row("Top categories (view_category)", ", ".join(f"{e(p)} ({n})" for p, n in ga["top_categories"]) or NA))
        ga_note = "GA4 counts only visitors who accept analytics in the consent bar; Amazon Associates reports are the source of truth for clicks and orders."
    else:
        ga_rows = row("GA4 (sessions, users, organic, affiliate clicks, landing pages, categories)", na(ga))
        ga_note = "One-time setup: python3 scripts/ga4_oauth_setup.py && bash scripts/cutover.sh secrets"
    ok = lambda b: "✅" if b else ("⚠️" if b is None else "❌")
    track = (f"{ok(bool(tr['ga4_id']))} GA4 id {e(tr['ga4_id'] or 'missing')} · {ok(tr['consent_default_denied'])} consent default denied · "
             f"{ok(tr['production_host_only'])} tags only on {e(tr['host'] or 'any host')} · {ok(tr['affiliate_click_event'])} affiliate_click event · "
             f"{ok(tr['amazon_tags_ok'])} Amazon tags ({e(tr['tags_detail'] or 'gate not run')})")
    im = h.get("images") or {}
    images_html = (f'{im.get("exact", 0)} exact photos · {im.get("similar", 0)} labelled similar-item photos · '
                   f'{im.get("panel", 0)} "Photo on store" panels (of {im.get("total", 0)}) · Amazon Creators API: '
                   f'{e(str(im.get("creators_api", NC)))} · owner-photos inbox: {im.get("inbox_waiting", 0)} waiting'
                   if im.get("total") else NA)
    groups = ", ".join(f"{e(k)}: {v}" for k, v in sorted(s["noindex_groups"].items()))
    issues = s["canonical_issues"] + s["sitemap_noindex_conflicts"] + s["indexable_not_in_sitemap"]
    return f"""<h2>SEO &amp; analytics health</h2><table>
{row("Indexed by Google", idx)}
{row("Index coverage", states)}
{row("Indexable pages (built site)", str(s["indexable"]))}
{row("Noindex pages", f'{s["noindex"]} ({groups})')}
{row("Sitemap", f'{s["sitemap_urls"]} URLs' + ("" if not s["sitemap_noindex_conflicts"] else f' — {len(s["sitemap_noindex_conflicts"])} noindex URL(s) listed!')
     + "".join(f' · Search Console: last read {e(str(m.get("lastDownloaded") or "never")[:10])}, {e(str(m.get("errors") or 0))} errors'
               for m in ins.get("sitemaps") or []))}
{row("Canonical / sitemap issues", "none" if not issues else e(", ".join(issues[:10])))}
{row("Search Console", g)}
{ga_rows}
{row("Tracking health", track)}
{row("Product images", images_html)}
</table><p class="m">{e(ga_note)}</p>"""


def main(argv=None):
    argv = argv if argv is not None else sys.argv[1:]
    if argv[:1] == ["inspect"]:
        r = inspect()
        print("URL inspection:", r.get("status"), f"{r.get('checked', 0)} URLs" if r.get("status") == "ok" else r.get("reason", ""))
        return 0
    h = gather()
    print(json.dumps({k: v for k, v in h.items()}, indent=1, default=str)[:4000])
    return 0


if __name__ == "__main__":
    sys.exit(main())
