#!/usr/bin/env python3
"""Daily growth report -> reports/growth/<date>.md (public repo: NO revenue numbers here; revenue/commission is only
in the encrypted admin dashboard, scripts/admin_dashboard.py).

Sections (actual data only; unavailable metrics are labelled):
  Website      live coupons, coupons published/updated/expired/taken down today, coupon pages (indexable vs not)
  SEO          Search Console totals (latest data/seo/gsc-*.json), URL inspection summary, sitemap URL count
  Distribution Telegram coupon posts, Pinterest coupon items, community drafts, duplicates prevented, failures
Usage: python3 scripts/growth_daily_report.py [--date YYYY-MM-DD]
"""
import argparse
import datetime as dt
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gs_common as gs  # noqa: E402

OUT = gs.ROOT / "reports" / "growth"


def _today_entries(history, day):
    return [h for h in history or [] if str(h.get("at", ""))[:10] == day]


def website(day, db, site):
    import coupons_lib as cl
    live = cl.live_coupons(db, dt.date.fromisoformat(day))
    cps = db.get("coupons", [])
    published = sum(1 for c in cps if str(c.get("verified_at") or "")[:10] == day and c.get("published"))
    updated = sum(1 for c in cps if any(h.get("field") not in (None, "status") for h in _today_entries(c.get("history"), day)))
    expired = sum(1 for c in cps if c.get("status") == "expired" and str(c.get("updated_at") or "")[:10] == day)
    taken_down = sum(1 for c in cps if any(h.get("note") == "no longer returned by the network"
                                           for h in _today_entries(c.get("history"), day)))
    pages = ([site / "coupons.html"] if (site / "coupons.html").exists() else []) + sorted((site / "coupons").glob("*.html"))
    noindex = sum(1 for f in pages if 'content="noindex' in f.read_text(encoding="utf-8"))
    return {"live": len(live), "published_today": published, "updated_today": updated, "expired_today": expired,
            "taken_down_today": taken_down, "coupon_pages": len(pages), "coupon_pages_indexable": len(pages) - noindex}


def seo(site):
    out = {"gsc": None, "inspection": None, "sitemap_urls": None}
    files = sorted((gs.DATA / "seo").glob("gsc-*.json"))
    if files:
        g = gs.load_json(files[-1], {})
        t = (g.get("analysis") or {}).get("totals")
        if g.get("status") == "ok" and t:
            out["gsc"] = {**t, "period": g.get("period"), "source": g.get("source")}
    ins = gs.load_json(gs.DATA / "seo" / "url-inspection-latest.json", {})
    if ins.get("results"):
        states = {}
        for r in ins["results"].values():
            states[r.get("coverageState") or "unknown"] = states.get(r.get("coverageState") or "unknown", 0) + 1
        out["inspection"] = {"checked": ins.get("checked"), "states": states}
    sm = site / "sitemap.xml"
    if sm.exists():
        out["sitemap_urls"] = len(re.findall(r"<loc>", sm.read_text()))
    return out


def distribution(day):
    import coupon_distribute as cd
    st = cd.day_stats(day)
    items = gs.load_json(gs.DATA / "community" / "items.json", {}) or {}
    drafts = 0
    for it in (items.values() if isinstance(items, dict) else []):
        if any(h.get("to") in ("draft_generated", "ready") for h in _today_entries(it.get("history"), day)):
            drafts += 1
    return {"telegram_coupon_posts": st["by"].get(("telegram", "published"), 0),
            "pinterest_coupon_items": st["by"].get(("pinterest", "published"), 0),
            "community_drafts": drafts, "duplicates_prevented": st["duplicates_prevented"],
            "failures": [f"{p['platform']} {p['coupon_id']}: {p.get('error')}" for p in st["failures"]]}


def render(day, w, s, d):
    na = "unavailable"
    g = s["gsc"]
    lines = [f"# Growth report — {day}", "",
             "Revenue and commission are not in this public report; see the private admin dashboard.", "",
             "## Website", f"- Live coupons: {w['live']} (published today {w['published_today']}, updated {w['updated_today']}, "
             f"expired {w['expired_today']}, taken down {w['taken_down_today']})",
             f"- Coupon pages: {w['coupon_pages']} ({w['coupon_pages_indexable']} indexable)", "",
             "## SEO",
             (f"- Search Console ({g.get('source')}, {' to '.join(g.get('period') or [])}): clicks {g.get('clicks')}, "
              f"impressions {g.get('impressions')}, CTR {round((g.get('ctr') or 0) * 100, 1)}%, queries {g.get('queries')}"
              if g else f"- Search Console: {na}"),
             (f"- URL inspection ({s['inspection']['checked']}): " + ", ".join(f"{k} {v}" for k, v in sorted(s["inspection"]["states"].items()))
              if s["inspection"] else f"- URL inspection: {na}"),
             f"- Sitemap URLs: {s['sitemap_urls'] if s['sitemap_urls'] is not None else na}", "",
             "## Distribution",
             f"- Telegram coupon posts: {d['telegram_coupon_posts']}",
             f"- Pinterest coupon items added: {d['pinterest_coupon_items']}",
             f"- Reddit/Quora drafts created: {d['community_drafts']} (drafts only, posted manually)",
             f"- Duplicate posts prevented: {d['duplicates_prevented']}",
             "- Failures: " + ("; ".join(d["failures"]) if d["failures"] else "none"), ""]
    return "\n".join(lines) + "\n"


def write(day=None, db=None, site=None, out_dir=None):
    import coupons_lib as cl
    day = day or dt.date.today().isoformat()
    db = db if db is not None else cl.load()
    site = Path(site or gs.ROOT / "deals-site")
    w, s, d = website(day, db, site), seo(site), distribution(day)
    out = Path(out_dir or OUT)
    out.mkdir(parents=True, exist_ok=True)
    (out / f"{day}.md").write_text(render(day, w, s, d))
    return out / f"{day}.md", {"website": w, "seo": s, "distribution": d}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--date")
    a = ap.parse_args(argv)
    path, data = write(a.date)
    print(f"growth report -> {path.relative_to(gs.ROOT)}")
    print(json.dumps(data, default=str)[:600])
    return 0


if __name__ == "__main__":
    sys.exit(main())
