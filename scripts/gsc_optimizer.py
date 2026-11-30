#!/usr/bin/env python3
"""Search Console learning loop: improve titles/descriptions from real Google data, measure, keep or revert.

Runs every morning (morning.yml). Does nothing until Google shows the site for real searches (impressions > 0).

1. Striking distance: a page shown at average position 8-20 for a query (>= MIN_IMPR impressions in 28 days) whose
   title does not already contain that query gets a rewritten title + description that use the query naturally.
2. Low CTR: a page with >= LOW_CTR_IMPR impressions and CTR < 1% gets a clearer description (and title if needed).
3. Content gaps: queries with impressions where we rank beyond 20 and no page title covers them become new keyword
   clusters (evidence "gsc:<date>" in the autocomplete evidence file), so scripts/guide_writer.py writes a guide.
4. Measurement: a change older than EVAL_DAYS is compared with the same-length window before it (clicks and CTR for
   that page). If both fell, it is reverted and remembered as failed; otherwise it is kept.

Changes go through data/seo/overrides.json (applied by scripts/seo_overrides.py in build_site), max MAX_CHANGES per
run, each page at most once per COOLDOWN_DAYS. Rewrites come from the Claude CLI with no tools and must pass the same
banned-word checks as the guides. Log: data/seo/gsc-changes.json.

  python3 scripts/gsc_optimizer.py run [--dry-run]
"""
import argparse
import datetime as dt
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gs_common as gs  # noqa: E402

NAME = "gsc-optimizer"
LOG = gs.DATA / "seo" / "gsc-changes.json"
OVERRIDES = gs.DATA / "seo" / "overrides.json"
KEYWORDS = gs.DATA / "seo" / "keyword-map.json"
SITE_URL = "https://goingsocial-deals.netlify.app/"
BRAND = " | Going Social Deals"
MIN_IMPR, LOW_CTR_IMPR, GAP_IMPR = 20, 100, 30
MAX_CHANGES, COOLDOWN_DAYS, EVAL_DAYS, MAX_GAPS = 3, 21, 21, 3


def tokens(s):
    return [t for t in re.findall(r"[\wऀ-ॿ]+", (s or "").lower()) if len(t) > 2]


def covers(text, query):
    q = tokens(query)
    have = set(tokens(text))
    return bool(q) and sum(t in have for t in q) / len(q) >= 0.75


def page_of(url):
    path = url.replace(SITE_URL, "").split("#")[0].split("?")[0]
    if not path or path.endswith("/"):
        path += "index.html"
    return path if path.endswith(".html") else path + ".html"


def meta(site, rel):
    try:
        t = (site / rel).read_text(encoding="utf-8")
    except OSError:
        return None
    import html as h
    g = lambda rx: h.unescape(re.sub("<[^>]+>", "", (re.search(rx, t, re.S) or [None, ""])[1])).strip()
    return {"title": g(r"<title>(.*?)</title>"), "h1": g(r"<h1[^>]*>(.*?)</h1>"),
            "description": g(r'<meta name="description" content="([^"]*)"'), "lang": g(r'<html lang="([^"]*)"')}


def fetch_rows(today, http=gs.http_json):
    import seo_gsc_report as r
    token = r.access_token(http)
    site = gs.env("GSC_SITE_URL") or SITE_URL
    return r.api_rows(token, site, today - dt.timedelta(days=30), today - dt.timedelta(days=2), ["query", "page"], http)


def page_totals(rows):
    out = {}
    for x in rows:
        p = page_of(x["page"])
        t = out.setdefault(p, {"clicks": 0, "impressions": 0})
        t["clicks"] += x["clicks"]
        t["impressions"] += x["impressions"]
    for t in out.values():
        t["ctr"] = t["clicks"] / t["impressions"] if t["impressions"] else 0.0
    return out


def candidates(rows, site, log, today):
    """[(page, reason, queries)] most promising first."""
    recent = {c["page"] for c in log if c.get("status") in ("applied", "kept") and
              (today - dt.date.fromisoformat(c["date"])).days < COOLDOWN_DAYS}
    failed = {(c["page"], c.get("query")) for c in log if c.get("status") == "reverted"}
    by_page = {}
    for x in rows:
        by_page.setdefault(page_of(x["page"]), []).append(x)
    out = []
    for p, qs in by_page.items():
        m = meta(site, p)
        if not m or p in recent:
            continue
        strike = sorted([q for q in qs if 8 <= q["position"] <= 20 and q["impressions"] >= MIN_IMPR
                         and not covers(m["title"], q["query"]) and (p, q["query"]) not in failed],
                        key=lambda q: -q["impressions"])
        if strike:
            out.append((sum(q["impressions"] for q in strike), p, "striking", [q["query"] for q in strike[:3]]))
            continue
        impr = sum(q["impressions"] for q in qs)
        clicks = sum(q["clicks"] for q in qs)
        if impr >= LOW_CTR_IMPR and clicks / impr < 0.01:
            out.append((impr, p, "low-ctr", [q["query"] for q in sorted(qs, key=lambda q: -q["impressions"])[:3]]))
    return [(p, why, qs) for _, p, why, qs in sorted(out, reverse=True)]


def prompt(m, why, queries):
    lang = "Hindi (Devanagari; everyday English search words may stay)" if m["lang"].startswith("hi") else "plain Indian English"
    goal = ("Google shows this page around positions 8-20 for these searches; make the title and description match "
            "them naturally so searchers see it answers their question" if why == "striking" else
            "Google shows this page often but few people click; make the description (and title if needed) clearer "
            "about what the page answers")
    return f"""Rewrite the search title and meta description of one page of an Indian shopping-guide site.
{goal}.
Searches: {json.dumps(queries, ensure_ascii=False)}
Current title: {m['title']}
Page H1: {m['h1']}
Current description: {m['description']}
Rules: write in {lang}; the title must describe what the page really covers (the H1), use the main search words,
be at most {60 - len(BRAND)} characters before "{BRAND.strip()}" and end with "{BRAND}"; description 70-155 characters.
Never mention prices, discounts, ratings, reviews, commission or guarantees; no clickbait, no year.
Answer with JSON only: {{"title": "...", "description": "..."}}"""


def validate(new, queries, why):
    import guide_writer as gw
    errs = []
    t, d = new.get("title", ""), new.get("description", "")
    if not t.endswith(BRAND) or len(t) > 60:
        errs.append("title must end with the brand and be <= 60 chars")
    if not 70 <= len(d) <= 155:
        errs.append("description length")
    if re.search(r"\b20\d\d\b", t):
        errs.append("year in title")
    if why == "striking" and not covers(t + " " + d, queries[0]):
        errs.append("main search not used")
    hit = gw.BANNED.search(gw.NEGATED.sub(" ", t + " " + d))
    if hit:
        errs.append(f"banned wording {hit.group(0)!r}")
    return errs


def set_override(page, title, description, reason, now):
    ov = gs.load_json(OVERRIDES, {"pages": {}, "img_alt": {}})
    ov.setdefault("pages", {})
    ov.setdefault("img_alt", {})
    prev = dict(ov["pages"].get(page, {}))
    ov["pages"][page] = {**prev, "title": title, "description": description, "set_at": now, "reason": reason[:160]}
    gs.save_json(OVERRIDES, ov)
    return prev


def restore_override(page, prev):
    ov = gs.load_json(OVERRIDES, {"pages": {}, "img_alt": {}})
    if prev:
        ov.setdefault("pages", {})[page] = prev
    else:
        ov.setdefault("pages", {}).pop(page, None)
    gs.save_json(OVERRIDES, ov)


def evaluate(log, today, totals_fn):
    """Keep or revert changes older than EVAL_DAYS. totals_fn(start, end) -> {page: {clicks, impressions, ctr}}."""
    done = []
    for c in log:
        if c.get("status") != "applied":
            continue
        start = dt.date.fromisoformat(c["date"])
        if (today - start).days < EVAL_DAYS:
            continue
        before = totals_fn(start - dt.timedelta(days=EVAL_DAYS), start - dt.timedelta(days=1)).get(c["page"], {})
        after = totals_fn(start + dt.timedelta(days=2), start + dt.timedelta(days=EVAL_DAYS)).get(c["page"], {})
        worse = after.get("clicks", 0) < before.get("clicks", 0) and after.get("ctr", 0) < before.get("ctr", 0)
        if worse:
            restore_override(c["page"], c.get("prev") or {})
            c["status"] = "reverted"
        else:
            c["status"] = "kept"
        c["evaluated"] = str(today)
        c["result"] = {"before": before, "after": after}
        done.append(c["page"])
    return done


def content_gaps(rows, site, today):
    """Queries we appear for (position > 20) that no page title covers -> new keyword clusters."""
    titles = [m["title"] + " " + m["h1"] for m in (meta(site, f.relative_to(site).as_posix()) for f in site.rglob("*.html")) if m]
    agg = {}
    for x in rows:
        a = agg.setdefault(x["query"], {"impressions": 0, "position": []})
        a["impressions"] += x["impressions"]
        a["position"].append(x["position"])
    gaps = [q for q, a in sorted(agg.items(), key=lambda kv: -kv[1]["impressions"])
            if a["impressions"] >= GAP_IMPR and min(a["position"]) > 20 and not any(covers(t, q) for t in titles)][:MAX_GAPS]
    if not gaps:
        return []
    km = gs.load_json(KEYWORDS, {})
    ev_path = gs.ROOT / km["evidence_file"]
    ev = gs.load_json(ev_path, {})
    ev.setdefault("suggestions", {})[f"gsc:{today}"] = gaps
    have = {c["id"] for c in km["clusters"]}
    added = []
    for q in gaps:
        cid = "gsc-" + "-".join(tokens(q))[:50]
        if cid in have:
            continue
        km["clusters"].append({"id": cid, "intent": "informational", "priority": "high", "queries": [q],
                               "source": "gsc_optimizer.py", "added": str(today)})
        added.append(cid)
    gs.save_json(ev_path, ev)
    gs.save_json(KEYWORDS, km)
    return added


def run(dry_run=False, today=None, rows=None, ask=None, totals_fn=None, site=None):
    today = today or dt.date.today()
    site = Path(site or gs.ROOT / "deals-site")
    try:
        rows = rows if rows is not None else fetch_rows(today)
    except Exception as e:  # noqa: BLE001
        return {"status": f"no data ({type(e).__name__})"}
    if not any(r["impressions"] for r in rows):
        return {"status": "waiting: no impressions yet"}
    log = gs.load_json(LOG, [])
    if totals_fn is None:
        def totals_fn(a, b):
            import seo_gsc_report as r
            return page_totals(r.api_rows(r.access_token(), gs.env("GSC_SITE_URL") or SITE_URL, a, b, ["query", "page"]))
    evaluated = [] if dry_run else evaluate(log, today, totals_fn)
    changes = []
    import guide_writer as gw
    for page, why, queries in candidates(rows, site, log, today)[:MAX_CHANGES]:
        m = meta(site, page)
        try:
            new = gw.parse((ask or gw.ask_claude)(prompt(m, why, queries))) or {}
        except Exception as e:  # noqa: BLE001
            gs.log(NAME, f"{page}: writer error {str(e)[:120]}")
            continue
        problems = validate(new, queries, why)
        entry = {"date": str(today), "page": page, "why": why, "query": queries[0], "queries": queries,
                 "old": {"title": m["title"], "description": m["description"]}, "new": new}
        if problems:
            entry["status"] = "rejected"
            entry["reason"] = "; ".join(problems)
        elif dry_run:
            entry["status"] = "dry run"
        else:
            entry["prev"] = set_override(page, new["title"], new["description"], f"gsc {why}: {queries[0]}", str(today))
            entry["status"] = "applied"
        log.append(entry)
        changes.append({k: entry[k] for k in ("page", "why", "status")})
    gaps = [] if dry_run else content_gaps(rows, site, today)
    if not dry_run:
        gs.save_json(LOG, log[-300:])
    out = {"status": "ok", "changes": changes, "evaluated": evaluated, "new_clusters": gaps}
    gs.log(NAME, json.dumps(out, ensure_ascii=False)[:400])
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--dry-run", action="store_true")
    a = ap.parse_args(argv)
    print(json.dumps(run(dry_run=a.dry_run), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
