#!/usr/bin/env python3
"""Autonomous SEO agent: audit -> safe fixes -> re-audit -> learn, three times a day (docs/seo/seo-agent.md).

Score tool (one, consistent): Lighthouse 12.8.2 (tools/lighthouse, pinned) run against the LOCAL build served on a
free port, mobile emulation (+ desktop for the homepage). Primary metric: Lighthouse "seo" category per page.
Target: every audited INDEXABLE page >= 95 (min and mean reported). Pages that are intentionally noindex (product
pages until they have enough unique text, search, saved) fail Lighthouse's "is-crawlable" audit by design: their raw
score is reported, plus "seo_excl_crawlable" (the same Lighthouse weights without that one audit), and they are
exempt from the target with that reason. Performance / accessibility / best-practices and lab CWV (LCP, CLS, TBT)
are recorded separately (local server: no CDN/compression, so performance is indicative only).
Site-wide issue counts come from the existing helpers: .claude/skills/seo-site-audit (on-page/sitemap),
seo-internal-linking (orphans/broken links), seo-schema-validator (JSON-LD), scripts/check_site.py.

Fixes are applied ONLY through data/seo/overrides.json (read by build_site via scripts/seo_overrides.py):
derived titles/descriptions from the page's own H1/lede text, never invented content. Each page's title/description
changes at most once per COOLDOWN days; a fix that made a page worse is reverted and remembered as failed (not
retried for 14 days). Structural problems (canonical, sitemap, robots, broken links, missing alt text, schema) are
reported for a generator fix — not patched in generated HTML.

Usage:
  python3 scripts/seo_agent.py [--run 1|2|3] [--dry-run] [--no-deploy] [--pages N]   # one run (slot from time)
  python3 scripts/seo_agent.py --latest        # print the newest run report
  python3 scripts/seo_agent.py --summary       # (re)write today's daily-summary.md
  python3 scripts/seo_agent.py --status        # last run / last success / stale?
"""
import argparse
import datetime as dt
import hashlib
import html
import json
import os
import re
import socket
import subprocess
import sys
import time
import traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gs_common as gs  # noqa: E402

NAME = "seo-agent"
ROOT = gs.ROOT
PY = sys.executable
LH_VERSION = "12.8.2"
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
DEFAULTS = {
    "target": 95, "product_sample": 10, "desktop_pages": ["index.html"], "cooldown_days": 7,
    "failed_fix_block_days": 14, "page_timeout_s": 150, "run_budget_s": 1500, "retries": 2,
    "title_max": 60, "desc_min": 70, "desc_max": 155, "stale_hours": 9,
    "exclude": ["zz-", "google"],
}
SLOTS = {1: "08:15", 2: "14:15", 3: "20:15"}


# ------------------------------------------------------------------ paths (resolved per call: tests patch gs.DATA)

def P(name):
    d = gs.DATA / "seo"
    return {"config": d / "agent-config.json", "history": d / "agent-history.jsonl", "lessons": d / "lessons.json",
            "state": d / "agent-state.json", "overrides": d / "overrides.json"}[name]


def site_dir():
    return gs.ROOT / "deals-site"


def reports_dir(day):
    return gs.ROOT / "reports" / "seo" / str(day)


def load_config():
    cfg = dict(DEFAULTS)
    cfg.update(gs.load_json(P("config"), {}))
    return cfg


def load_history():
    out = []
    f = P("history")
    if f.exists():
        for line in f.read_text().splitlines():
            try:
                out.append(json.loads(line))
            except ValueError:
                continue
    return out


def append_history(rec):
    f = P("history")
    f.parent.mkdir(parents=True, exist_ok=True)
    with f.open("a") as fh:
        fh.write(json.dumps(rec, ensure_ascii=False) + "\n")


def load_lessons():
    d = gs.load_json(P("lessons"), {})
    for k in ("failed_fixes", "worked", "recurring", "notes"):
        d.setdefault(k, {} if k in ("failed_fixes", "recurring") else [])
    return d


# ------------------------------------------------------------------ pages

def page_meta(path):
    t = path.read_text(encoding="utf-8", errors="replace")
    robots = re.search(r'<meta\s+name="robots"\s+content="([^"]*)"', t, re.I)
    h1 = re.search(r"<h1[^>]*>(.*?)</h1>", t, re.S | re.I)
    title = re.search(r"<title>(.*?)</title>", t, re.S | re.I)
    desc = re.search(r'<meta\s+name="description"\s+content="([^"]*)"', t, re.I)
    lede = re.search(r'<p[^>]*class="[^"]*(?:lede|hero__sub|lead)[^"]*"[^>]*>(.*?)</p>', t, re.S | re.I) or \
        re.search(r"<main.*?<p[^>]*>(.*?)</p>", t, re.S | re.I)
    strip = lambda s: re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s or ""))).strip()
    return {"noindex": bool(robots and "noindex" in robots.group(1).lower()), "h1": strip(h1.group(1)) if h1 else "",
            "title": strip(title.group(1)) if title else "", "description": html.unescape(desc.group(1)) if desc else "",
            "lede": strip(lede.group(1)) if lede else ""}


def select_pages(cfg, day, run_no, site=None):
    """All non-product pages + a rotating product sample (every product covered across days)."""
    site = Path(site or site_dir())
    files = sorted(f.relative_to(site).as_posix() for f in site.rglob("*.html"))
    files = [f for f in files if not any(f.split("/")[-1].startswith(x) for x in cfg["exclude"])
             and not f.startswith("stories/")]  # AMP Web Stories: fixed format, never rewritten by the agent
    static = [f for f in files if not f.startswith("p/")]
    products = [f for f in files if f.startswith("p/")]
    n = cfg["product_sample"]
    sample = []
    if products and n:
        offset = ((day.toordinal() * 3 + (run_no - 1)) * n) % len(products)
        sample = [products[(offset + i) % len(products)] for i in range(min(n, len(products)))]
    return static + sample


# ------------------------------------------------------------------ Lighthouse

def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


class Server:
    """python http.server for the local build (retries a few ports)."""

    def __init__(self, site, retries=3):
        self.site, self.retries, self.proc, self.port = Path(site), retries, None, None

    def __enter__(self):
        last = None
        for _ in range(self.retries):
            self.port = free_port()
            self.proc = subprocess.Popen([PY, "-m", "http.server", str(self.port), "--bind", "127.0.0.1",
                                          "--directory", str(self.site)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            for _ in range(40):
                try:
                    with socket.create_connection(("127.0.0.1", self.port), timeout=0.5):
                        return self
                except OSError as e:
                    last = e
                    time.sleep(0.25)
            self.proc.kill()
        raise RuntimeError(f"local server did not start: {last}")

    def url(self, rel):
        return f"http://127.0.0.1:{self.port}/" + ("" if rel == "index.html" else rel)

    def __exit__(self, *a):
        if self.proc:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.proc.kill()


def chrome_path():
    """CHROME_PATH env, the macOS app, or google-chrome/chromium on PATH (GitHub Actions ubuntu has google-chrome)."""
    import shutil
    if os.environ.get("CHROME_PATH") and Path(os.environ["CHROME_PATH"]).exists():
        return os.environ["CHROME_PATH"]
    if Path(CHROME).exists():
        return CHROME
    for name in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser"):
        p = shutil.which(name)
        if p:
            return p
    return None


def lighthouse_cmd():
    """Pinned local install (tools/lighthouse) or `npx --yes lighthouse@<version>` (CI)."""
    lh = gs.ROOT / "tools" / "lighthouse" / "node_modules" / ".bin" / "lighthouse"
    if lh.exists():
        return [str(lh)]
    npx = gs.tool_path("npx")
    if npx and npx != "npx" or __import__("shutil").which("npx"):
        return [npx, "--yes", f"lighthouse@{LH_VERSION}"]
    raise RuntimeError("Lighthouse not available: run `npm ci --prefix tools/lighthouse` (or install Node for npx)")


def lighthouse_env():
    env = dict(os.environ)
    node = gs.tool_path("node")
    if node and node != "node":
        env["PATH"] = str(Path(node).parent) + os.pathsep + env.get("PATH", "")
    chrome = chrome_path()
    if chrome:
        env["CHROME_PATH"] = chrome
    return env


def run_lighthouse(url, desktop=False, timeout=150):
    """Real Lighthouse run -> parsed JSON dict. Raises on failure (caller retries)."""
    import tempfile
    out = Path(tempfile.gettempdir()) / f"lh-{os.getpid()}-{abs(hash(url)) % 10**8}.json"
    cmd = lighthouse_cmd() + [url, "--quiet", "--output=json", f"--output-path={out}",
           "--only-categories=seo,performance,accessibility,best-practices",
           "--chrome-flags=--headless=new --no-sandbox --disable-gpu"]
    if desktop:
        cmd.append("--preset=desktop")
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, env=lighthouse_env())
    if r.returncode != 0 or not out.exists():
        raise RuntimeError(f"lighthouse exit {r.returncode}: {r.stderr[-300:]}")
    try:
        return json.loads(out.read_text())
    finally:
        out.unlink(missing_ok=True)


def parse_lh(d, noindex=False):
    cats = d.get("categories", {})
    sc = lambda k: (round(cats[k]["score"] * 100) if cats.get(k, {}).get("score") is not None else None)
    audits = d.get("audits", {})
    seo_refs = cats.get("seo", {}).get("auditRefs", [])
    failing = []
    num = den = 0.0
    for ref in seo_refs:
        a = audits.get(ref["id"], {})
        s, w = a.get("score"), ref.get("weight", 0)
        if s is not None and w:
            if not (noindex and ref["id"] == "is-crawlable"):
                num += s * w
                den += w
        if s is not None and s < 1 and w:
            failing.append({"id": ref["id"], "title": a.get("title", ref["id"]), "score": s,
                            "detail": _audit_detail(a)})
    val = lambda k: audits.get(k, {}).get("numericValue")
    return {"seo": sc("seo"), "seo_excl_crawlable": round(num / den * 100) if den else None,
            "performance": sc("performance"), "accessibility": sc("accessibility"), "best_practices": sc("best-practices"),
            "lcp_ms": round(val("largest-contentful-paint")) if val("largest-contentful-paint") is not None else None,
            "cls": round(val("cumulative-layout-shift"), 3) if val("cumulative-layout-shift") is not None else None,
            "tbt_ms": round(val("total-blocking-time")) if val("total-blocking-time") is not None else None,
            "seo_failing": failing}


def _audit_detail(a):
    items = (a.get("details") or {}).get("items") or []
    out = []
    for it in items[:5]:
        node = it.get("node") or {}
        out.append(str(node.get("snippet") or it.get("url") or it.get("text") or "")[:120])
    return out


def audit_pages(pages, server, cfg, runner=run_lighthouse, deadline=None, site=None):
    """{page: result} — per-page isolation + retries; pages past the time budget are marked skipped."""
    site = Path(site or site_dir())
    res = {}
    jobs = [(p, False) for p in pages] + [(p, True) for p in cfg["desktop_pages"] if p in pages]
    for rel, desktop in jobs:
        key = rel + ("#desktop" if desktop else "")
        if deadline and time.time() > deadline:
            res[key] = {"error": "skipped: run time budget reached"}
            continue
        meta = page_meta(site / rel)
        err = None
        for attempt in range(cfg["retries"] + 1):
            try:
                r = parse_lh(runner(server.url(rel), desktop=desktop, timeout=cfg["page_timeout_s"]), meta["noindex"])
                r.update(noindex=meta["noindex"], device="desktop" if desktop else "mobile")
                res[key] = r
                err = None
                break
            except Exception as e:  # transient Chrome/Lighthouse failures: retry
                err = str(e)[:300]
                time.sleep(2 * (attempt + 1))
        if err:
            res[key] = {"error": err, "noindex": meta["noindex"]}
    return res


def score_summary(res, target):
    idx = {k: v for k, v in res.items() if "seo" in v and not v.get("noindex")}
    exempt = {k: v for k, v in res.items() if "seo" in v and v.get("noindex")}
    seo = [v["seo"] for v in idx.values() if v["seo"] is not None]
    failed = [k for k, v in res.items() if "error" in v]
    below = sorted(k for k, v in idx.items() if v["seo"] is not None and v["seo"] < target)
    avg = lambda xs: round(sum(xs) / len(xs), 1) if xs else None
    return {"pages_audited": len(res) - len(failed), "pages_failed": failed, "indexable": len(idx),
            "seo_min": min(seo) if seo else None, "seo_mean": avg(seo), "below_target": below,
            "target_met": bool(seo) and not below and not failed,
            "noindex_exempt": {k: {"seo": v["seo"], "seo_excl_crawlable": v.get("seo_excl_crawlable")} for k, v in exempt.items()},
            "performance_mean": avg([v["performance"] for v in res.values() if v.get("performance") is not None]),
            "accessibility_mean": avg([v["accessibility"] for v in res.values() if v.get("accessibility") is not None]),
            "best_practices_mean": avg([v["best_practices"] for v in res.values() if v.get("best_practices") is not None])}


# ------------------------------------------------------------------ site-wide issues (existing helpers)

SEVERITY = {
    "critical": {"http-status-code", "is-crawlable", "robots-txt", "canonical", "sitemap", "robots", "broken-link",
                 "build", "check_site"},
    "high": {"document-title", "meta-description", "title", "meta-description-missing", "duplicate-title", "image-alt",
             "img-alt", "link-text", "crawlable-anchors", "structured-data", "schema", "rel-sponsored", "disclosure", "hreflang"},
    "medium": {"title-length", "description-length", "open-graph", "h1", "duplicate-description", "orphan"},
    "low": {"thin-content", "info"},
}


def severity(check, detail=""):
    if check == "title" and "chars" in detail:
        check = "title-length"
    if check == "meta-description" and "chars" in detail:
        check = "description-length"
    for sev, keys in SEVERITY.items():
        if check in keys:
            return sev
    return "medium"


def site_issues(runner=None):
    """Issues from site_audit (+ link graph, schema validator, check_site). Returns list of dicts."""
    run = runner or (lambda cmd: subprocess.run(cmd, capture_output=True, text=True, timeout=300, cwd=gs.ROOT))
    issues = []
    sa = gs.ROOT / ".claude/skills/seo-site-audit/scripts/site_audit.py"
    if sa.exists():
        r = run([PY, str(sa), "--json"])
        try:
            for f in json.loads(r.stdout).get("findings", []):
                if f["severity"] == "info":
                    continue
                # AMP Web Stories (stories/) follow Google's own format: no shared layout, their own titles. Rewriting
                # them made story titles equal to their guides' (1 Dec 2026) and blocked the deploy gate.
                pages = [x.strip() for x in str(f.get("page", "")).split(",") if not x.strip().startswith("stories/")]
                if not pages:
                    continue
                f = dict(f, page=", ".join(pages))
                sev = severity(f["check"], f["detail"])
                if f["severity"] == "error" and sev != "critical":
                    sev = "high"
                elif f["severity"] == "warning" and sev in ("critical", "high"):
                    sev = "medium"   # audit warnings (e.g. no canonical on a noindex admin page) are never critical
                issues.append({"source": "site_audit", "page": f["page"], "check": f["check"], "detail": f["detail"],
                               "severity": sev})
        except (ValueError, KeyError):
            issues.append({"source": "site_audit", "page": "-", "check": "build", "detail": "site_audit output unreadable",
                           "severity": "critical"})
    lg = gs.ROOT / ".claude/skills/seo-internal-linking/scripts/link_graph.py"
    if lg.exists():
        r = run([PY, str(lg), "--json"])
        try:
            d = json.loads(r.stdout)
            for o in d.get("orphans", []):
                issues.append({"source": "link_graph", "page": o, "check": "orphan", "detail": "no internal links point here",
                               "severity": "medium"})
            for b in d.get("broken_internal_links", d.get("broken", [])):
                issues.append({"source": "link_graph", "page": b.get("from", "?") if isinstance(b, dict) else str(b),
                               "check": "broken-link", "detail": json.dumps(b)[:160], "severity": "critical"})
        except ValueError:
            pass
    vs = gs.ROOT / ".claude/skills/seo-schema-validator/scripts/validate_schema.py"
    if vs.exists():
        r = run([PY, str(vs), "--site", "deals-site"])
        if r.returncode != 0:
            issues.append({"source": "validate_schema", "page": "-", "check": "schema", "detail": r.stdout.strip()[-200:],
                           "severity": "high"})
    r = run([PY, "scripts/check_site.py"])
    if r.returncode != 0 or not r.stdout.strip().endswith("OK"):
        for line in [l for l in r.stdout.splitlines() if l.startswith("ERROR")][:20]:
            issues.append({"source": "check_site", "page": line.split(":", 1)[0].replace("ERROR", "").strip(),
                           "check": "check_site", "detail": line[:200], "severity": "critical"})
    return issues


def counts(issues):
    out = {s: 0 for s in ("critical", "high", "medium", "low")}
    for i in issues:
        out[i["severity"]] = out.get(i["severity"], 0) + 1
    return out


# ------------------------------------------------------------------ fix planning (overrides only)

def _trim(s, n):
    s = re.sub(r"\s+", " ", s).strip()
    if len(s) <= n:
        return s
    cut = s[:n].rsplit(" ", 1)[0].rstrip(" ,;:-–—|")
    return cut


def derive_title(meta, cfg):
    h1 = meta["h1"] or meta["title"].split("|")[0]
    if not h1:
        return None
    brand = " | Going Social Deals"
    t = _trim(h1, cfg["title_max"] - len(brand)) + brand if len(h1) + len(brand) <= cfg["title_max"] + 25 else _trim(h1, cfg["title_max"])
    return t if len(t) <= cfg["title_max"] + 5 else _trim(t, cfg["title_max"])


def derive_description(meta, cfg):
    src = meta["lede"] or ""
    if len(src) < cfg["desc_min"]:
        return None
    d = src if len(src) <= cfg["desc_max"] else _trim(src, cfg["desc_max"] - 1) + "…"
    return d if cfg["desc_min"] <= len(d) <= cfg["desc_max"] else None


def fingerprint(page, field, value):
    return f"{page}|{field}|{hashlib.sha1((value or '').encode()).hexdigest()[:10]}"


def last_change(history, page):
    for rec in reversed(history):
        for ch in rec.get("changes_kept", []):
            if ch["page"] == page:
                return rec["started"][:10]
    return None


def plan_fixes(lh_res, issues, history, lessons, overrides, cfg, today, site=None):
    """Return (fixes, skipped). Fix = {page, field, value, old, reason, issue}."""
    site = Path(site or site_dir())
    wanted = {}  # page -> {field: reason}
    for page, r in lh_res.items():
        page = page.split("#")[0]
        for f in r.get("seo_failing", []):
            if f["id"] == "document-title":
                wanted.setdefault(page, {})["title"] = "Lighthouse: document-title failing"
            if f["id"] == "meta-description":
                wanted.setdefault(page, {})["description"] = "Lighthouse: meta-description failing"
    for i in issues:
        if i["source"] != "site_audit":
            continue
        pages = [p.strip() for p in i["page"].split(",")]
        if i["check"] == "title" or (i["check"] == "duplicate-title"):
            for p in (pages[1:] if i["check"] == "duplicate-title" else pages):
                wanted.setdefault(p, {}).setdefault("title", f"site_audit: {i['check']} {i['detail']}")
        if i["check"] in ("meta-description",) or i["check"] == "duplicate-description":
            for p in (pages[1:] if i["check"] == "duplicate-description" else pages):
                wanted.setdefault(p, {}).setdefault("description", f"site_audit: {i['check']} {i['detail']}")
    fixes, skipped = [], []
    block = dt.timedelta(days=cfg["failed_fix_block_days"])
    wanted = {p: v for p, v in wanted.items() if not p.startswith("stories/")}   # AMP Web Stories: never rewritten
    for page, fields in sorted(wanted.items()):
        f = site / page
        if not f.is_file():
            continue
        meta = page_meta(f)
        lc = last_change(history, page)
        if lc and (today - dt.date.fromisoformat(lc)).days < cfg["cooldown_days"]:
            skipped.append({"page": page, "reason": f"cooldown: changed on {lc} (max once per {cfg['cooldown_days']} days)"})
            continue
        for field, reason in fields.items():
            value = derive_title(meta, cfg) if field == "title" else derive_description(meta, cfg)
            current = meta["title"] if field == "title" else meta["description"]
            if not value:
                skipped.append({"page": page, "field": field, "reason": "no page text to derive from — needs manual copy"})
                continue
            if value == current or overrides["pages"].get(page, {}).get(field) == value:
                continue  # idempotent: already in place
            fp = fingerprint(page, field, value)
            fail = lessons["failed_fixes"].get(fp)
            if fail and today - dt.date.fromisoformat(fail["last"][:10]) < block:
                skipped.append({"page": page, "field": field, "reason": f"same fix failed before ({fail['reason']})"})
                continue
            fixes.append({"page": page, "field": field, "value": value, "old": current, "reason": reason, "fingerprint": fp})
    return fixes, skipped


def apply_fixes(fixes, now):
    ov = gs.load_json(P("overrides"), {})
    ov.setdefault("pages", {})
    ov.setdefault("img_alt", {})
    prev = json.loads(json.dumps(ov))
    for fx in fixes:
        e = ov["pages"].setdefault(fx["page"], {})
        e[fx["field"]] = fx["value"]
        e["set_at"], e["reason"] = now, fx.get("reason", "")[:160]
    gs.save_json(P("overrides"), ov)
    return prev


def revert_fix(fx, prev):
    ov = gs.load_json(P("overrides"), {"pages": {}, "img_alt": {}})
    old = prev.get("pages", {}).get(fx["page"], {})
    e = ov["pages"].get(fx["page"], {})
    if fx["field"] in old:
        e[fx["field"]] = old[fx["field"]]
    else:
        e.pop(fx["field"], None)
    if not {k for k in e if k in ("title", "description")}:
        ov["pages"].pop(fx["page"], None)
    else:
        ov["pages"][fx["page"]] = e
    gs.save_json(P("overrides"), ov)


def regressions(before, after, fixes):
    """Fixes whose page got a lower SEO score (or failed) after the change."""
    bad = []
    for fx in fixes:
        b, a = before.get(fx["page"], {}), after.get(fx["page"], {})
        if "error" in a or (b.get("seo") is not None and a.get("seo") is not None and a["seo"] < b["seo"]):
            bad.append((fx, f"SEO {b.get('seo')} -> {a.get('seo', 'error')}"))
    return bad


# ------------------------------------------------------------------ build / gate / deploy

def build(runner=None):
    run = runner or (lambda cmd: subprocess.run(cmd, capture_output=True, text=True, timeout=900, cwd=gs.ROOT))
    r = run([PY, "scripts/build_site.py"])
    if r.returncode != 0:
        raise BuildError((r.stderr or r.stdout)[-1500:])
    run([PY, "scripts/build_feed.py"])
    return True


class BuildError(RuntimeError):
    pass


def gate_and_deploy(changed, dry_run, no_deploy, runner=None):
    run = runner or (lambda cmd: subprocess.run(cmd, capture_output=True, text=True, timeout=1200, cwd=gs.ROOT))
    if not changed:
        return {"gate": "not needed (no changes)", "deploy": "not needed (no changes)"}
    g = run([PY, "scripts/predeploy_gate.py"])
    allowed = "DEPLOY ALLOWED" in g.stdout
    out = {"gate": "PASS" if allowed else "BLOCKED: " + g.stdout.strip()[-400:]}
    if not allowed:
        out["deploy"] = "blocked by gate"
    elif dry_run or no_deploy:
        out["deploy"] = "skipped (dry run / --no-deploy)"
    elif gs.env("AUTO_DEPLOY") != "1":
        out["deploy"] = "skipped (AUTO_DEPLOY is off; changes stay local)"
    else:
        import daily_run
        state = daily_run.load(daily_run.STATE, {})
        try:
            out["deploy"] = daily_run.step_deploy(state, {"checks_ok": True})
            daily_run.save(daily_run.STATE, state)
        except Exception as e:
            out["deploy"] = f"FAILED: {str(e)[:300]}"
    return out


# ------------------------------------------------------------------ learning

def learn(history, rec, lessons, cfg):
    """Update lessons from this run and compare with history (correlation, not causation)."""
    for fx, why in rec.get("_reverted", []):
        lessons["failed_fixes"][fx["fingerprint"]] = {"page": fx["page"], "field": fx["field"], "reason": why,
                                                     "last": rec["started"], "count": lessons["failed_fixes"].get(fx["fingerprint"], {}).get("count", 0) + 1}
    for fx in rec.get("changes_kept", []):
        lessons["worked"].append({"at": rec["started"], "page": fx["page"], "field": fx["field"],
                                  "seo_before": fx.get("seo_before"), "seo_after": fx.get("seo_after")})
    lessons["worked"] = lessons["worked"][-200:]
    for i in rec.get("issue_keys", []):
        lessons["recurring"][i] = lessons["recurring"].get(i, 0) + 1
    notes = []
    prev = next((h for h in reversed(history) if h.get("status") == "ok"), None)
    cur = rec.get("after_summary") or {}
    if prev and cur.get("seo_mean") is not None and prev.get("after_summary", {}).get("seo_mean") is not None:
        delta = round(cur["seo_mean"] - prev["after_summary"]["seo_mean"], 1)
        if delta < 0:
            declined = [p for p, v in (rec.get("after") or {}).items()
                        if v.get("seo") is not None and (prev.get("after") or {}).get(p, {}).get("seo") is not None
                        and v["seo"] < prev["after"][p]["seo"]]
            touched = {c["page"] for c in prev.get("changes_kept", [])}
            notes.append(f"Mean SEO fell {delta} vs previous run; declined pages: {', '.join(declined[:8]) or 'none'}; "
                         f"pages changed in the previous run among them: {', '.join(sorted(set(declined) & touched)) or 'none'} "
                         f"(correlation only — not proof of cause).")
    rec["learning"] = notes
    lessons["notes"] = (lessons["notes"] + [{"at": rec["started"], "note": n} for n in notes])[-100:]
    gs.save_json(P("lessons"), lessons)
    return notes


def previous_decline_reverts(history, before, cfg):
    """If a page's SEO fell by >= 5 since the run that changed it, propose reverting that change."""
    out = []
    for rec in reversed(history[-6:]):
        for ch in rec.get("changes_kept", []):
            now = before.get(ch["page"], {}).get("seo")
            if now is not None and ch.get("seo_after") is not None and now <= ch["seo_after"] - 5:
                out.append({**ch, "why": f"page SEO {ch['seo_after']} -> {now} since the change on {rec['started'][:16]}"})
    return out


# ------------------------------------------------------------------ reports

def fmt(v):
    return "–" if v is None else str(v)


def write_report(rec, history, cfg):
    day = rec["started"][:10]
    d = reports_dir(day)
    d.mkdir(parents=True, exist_ok=True)
    path = d / f"run-{rec['run']}-{rec['started'][11:16].replace(':', '')}.md"
    b, a = rec.get("before_summary") or {}, rec.get("after_summary") or {}
    L = [f"# SEO agent — run {rec['run']} — {rec['started'][:16]} IST", "",
         f"**Status: {rec['status'].upper()}**" + (f" — {rec.get('error', '')}" if rec["status"] != "ok" else ""), "",
         f"- Tool: Lighthouse {LH_VERSION} (local build, mobile; desktop for {', '.join(cfg['desktop_pages'])})",
         f"- Pages audited: {fmt(a.get('pages_audited') or b.get('pages_audited'))} (failed: {', '.join((a or b).get('pages_failed', [])) or 'none'})",
         f"- SEO before: min {fmt(b.get('seo_min'))} · mean {fmt(b.get('seo_mean'))}  →  after: min {fmt(a.get('seo_min'))} · mean {fmt(a.get('seo_mean'))}",
         f"- Target {cfg['target']}+ on every indexable page: {'MET' if a.get('target_met') else 'NOT MET'}"
         + (f" (below: {', '.join(a.get('below_target', []))})" if a.get("below_target") else ""),
         f"- Other categories (mean): performance {fmt(a.get('performance_mean'))} (local server, indicative) · accessibility {fmt(a.get('accessibility_mean'))} · best practices {fmt(a.get('best_practices_mean'))}",
         f"- Site issues before → after: {rec.get('issues_before', {})} → {rec.get('issues_after', {})}",
         f"- Gate / deploy: {rec.get('gate', '–')} / {rec.get('deploy', '–')}", ""]
    if rec.get("after") or rec.get("before"):
        L += ["## Per page (Lighthouse SEO before → after)", "", "| Page | Device | SEO before | SEO after | Perf | A11y | BP | LCP ms | CLS | Note |",
              "|---|---|---|---|---|---|---|---|---|---|"]
        after = rec.get("after") or rec.get("before")
        for page in sorted(after):
            v, bv = after[page], (rec.get("before") or {}).get(page, {})
            note = v.get("error") or ("noindex (exempt; SEO w/o is-crawlable: %s)" % fmt(v.get("seo_excl_crawlable")) if v.get("noindex") else
                                      ", ".join(f["id"] for f in v.get("seo_failing", [])) or "")
            L.append(f"| {page.split('#')[0]} | {v.get('device', '–')} | {fmt(bv.get('seo'))} | {fmt(v.get('seo'))} | {fmt(v.get('performance'))} | "
                     f"{fmt(v.get('accessibility'))} | {fmt(v.get('best_practices'))} | {fmt(v.get('lcp_ms'))} | {fmt(v.get('cls'))} | {note} |")
        L.append("")
    L += ["## Changes made", ""]
    if rec.get("changes_kept") or rec.get("_reverted"):
        for c in rec.get("changes_kept", []):
            L.append(f"- KEPT `{c['page']}` {c['field']}: “{c['old'][:70]}” → “{c['value']}” — reason: {c['reason']} — "
                     f"validation: rebuild + Lighthouse — SEO {fmt(c.get('seo_before'))} → {fmt(c.get('seo_after'))}. "
                     f"File: data/seo/overrides.json (applied by scripts/seo_overrides.py in build_site).")
        for fx, why in rec.get("_reverted", []):
            L.append(f"- REVERTED `{fx['page']}` {fx['field']} → {fx['value'][:70]} — {why}; recorded as failed fix (not retried for {cfg['failed_fix_block_days']} days).")
    else:
        L.append("- No changes (nothing safe and needed to change; idempotent run).")
    if rec.get("skipped"):
        L += ["", "Skipped:"] + [f"- `{s['page']}` {s.get('field', '')}: {s['reason']}" for s in rec["skipped"][:20]]
    L += ["", "## Open issues by priority", ""]
    for sev in ("critical", "high", "medium", "low"):
        items = [i for i in rec.get("issues", []) if i["severity"] == sev]
        if items:
            L.append(f"**{sev}** ({len(items)})")
            L += [f"- `{i['page'][:60]}` {i['check']}: {i['detail'][:140]} ({i['source']})" for i in items[:15]]
    L += ["", "## Historical comparison", ""]
    today_runs = [h for h in history if h["started"][:10] == day and h.get("status") == "ok"]
    yday = [h for h in history if h["started"][:10] == str(dt.date.fromisoformat(day) - dt.timedelta(days=1)) and h.get("status") == "ok"]
    best = max((h for h in history if h.get("after_summary", {}).get("seo_mean") is not None),
               key=lambda h: h["after_summary"]["seo_mean"], default=None)
    if today_runs:
        L.append(f"- Earlier today: " + "; ".join(f"run {h['run']} mean {fmt(h['after_summary'].get('seo_mean'))} min {fmt(h['after_summary'].get('seo_min'))}" for h in today_runs))
    L.append(f"- Yesterday (last run): " + (f"mean {fmt(yday[-1]['after_summary'].get('seo_mean'))}" if yday else "no data"))
    L.append(f"- Best ever: " + (f"mean {fmt(best['after_summary']['seo_mean'])} ({best['started'][:16]})" if best else "this is the first run"))
    rec_l = load_lessons()
    top = sorted(rec_l["recurring"].items(), key=lambda x: -x[1])[:5]
    L.append(f"- Recurring issues: " + (", ".join(f"{k} ×{v}" for k, v in top) if top else "none yet"))
    L.append(f"- Failed fix attempts on record: {len(rec_l['failed_fixes'])}")
    for n in rec.get("learning", []):
        L.append(f"- Learning: {n}")
    L += ["", "## Search Console", "", rec.get("gsc", "Not connected (GSC_REFRESH_TOKEN missing) — no search performance data; "
                                                 "technical audit only. Setup: python3 scripts/gsc_oauth_setup.py")]
    L += ["", "## Next actions", ""]
    nxt = [f"Fix (generator): {i['page'][:50]} {i['check']} — {i['detail'][:80]}" for i in rec.get("issues", []) if i["severity"] in ("critical", "high")][:6]
    nxt += [f"Manual review: {s['page']} {s.get('field', '')} — {s['reason']}" for s in rec.get("skipped", []) if "manual" in s["reason"]][:4]
    if not nxt:
        nxt = ["Nothing urgent. Keep monitoring; next run re-audits a new product sample."]
    L += [f"- {x}" for x in nxt]
    path.write_text("\n".join(L) + "\n")
    return path


def daily_summary(day, history, cfg):
    runs = [h for h in history if h["started"][:10] == str(day)]
    d = reports_dir(day)
    d.mkdir(parents=True, exist_ok=True)
    ok = [h for h in runs if h.get("status") == "ok"]
    allp = {}
    for h in ok:
        for p, v in (h.get("after") or {}).items():
            if v.get("seo") is not None and not v.get("noindex"):
                allp.setdefault(p.split("#")[0], []).append(v["seo"])
    ranked = sorted(((p, round(sum(s) / len(s), 1)) for p, s in allp.items()), key=lambda x: -x[1])
    kept = [c for h in ok for c in h.get("changes_kept", [])]
    reverted = [r for h in ok for r in h.get("reverted", [])]
    lessons = load_lessons()
    rec_issues = sorted(lessons["recurring"].items(), key=lambda x: -x[1])[:5]
    met = ok and all(h.get("after_summary", {}).get("target_met") for h in ok)
    missing = sorted({1, 2, 3} - {h["run"] for h in runs})
    L = [f"# SEO daily summary — {day}", "",
         f"Runs: {len(runs)} ({len(ok)} ok, {len(runs) - len(ok)} failed){'; missing runs: ' + ', '.join(map(str, missing)) if missing else ''}", "",
         f"1. **Target {cfg['target']}+ maintained?** {'Yes' if met else 'No'}" + ("" if ok else " (no successful run)"),
         f"2. **Best pages:** " + (", ".join(f"{p} ({s})" for p, s in ranked[:5]) or "–"),
         f"3. **Worst pages:** " + (", ".join(f"{p} ({s})" for p, s in ranked[-5:][::-1]) or "–"),
         f"4. **Changes that worked (kept, no regression on re-audit):** " + (", ".join(f"{c['page']} {c['field']}" for c in kept) or "none"),
         f"5. **Changes that did not work (reverted):** " + (", ".join(f"{r['page']} {r['field']}" for r in reverted) or "none"),
         f"6. **Recurring problems:** " + (", ".join(f"{k} ×{v}" for k, v in rec_issues) or "none"),
         f"7. **Regressions caused by changes:** " + (str(len(reverted)) + " (all reverted)" if reverted else "none detected"),
         f"8. **What the agent learned today:** " + ("; ".join(n for h in ok for n in h.get("learning", [])) or "no score declines to analyse"),
         f"9. **Tomorrow's priority:** " + ("; ".join({i['check'] + ' on ' + i['page'][:40] for h in ok[-1:] for i in h.get('issues', []) if i['severity'] in ('critical', 'high')}) or
                                           "keep 95+; audit the next product sample"),
         "", "Ranking/traffic impact is not claimed: Lighthouse scores are not rankings; Search Console data is needed for that."]
    f = d / "daily-summary.md"
    f.write_text("\n".join(L) + "\n")
    return f


# ------------------------------------------------------------------ state / alerts

def save_state(**kw):
    s = gs.load_json(P("state"), {})
    s.update(kw)
    gs.save_json(P("state"), s)
    return s


def stale_check(cfg, now):
    s = gs.load_json(P("state"), {})
    last = s.get("last_success")
    if not last:
        return "no successful run recorded yet"
    age = (now - dt.datetime.fromisoformat(last)).total_seconds() / 3600
    return f"last successful run {round(age, 1)} h ago (stale > {cfg['stale_hours']} h)" if age > cfg["stale_hours"] else None


def alert(text):
    try:
        import daily_run
        state = daily_run.load(daily_run.STATE, {})
        daily_run.notify(state, f"SEO agent: {text}"[:300])
        daily_run.save(daily_run.STATE, state)
    except Exception as e:
        gs.log(NAME, f"alert failed: {e}")


def slot_for(now):
    return 1 if now.hour < 12 else 2 if now.hour < 18 else 3


# ------------------------------------------------------------------ main run

def gsc_section(today=None, builder=None):
    """Search Console summary for the run report (real GSC data via scripts/seo_gsc_report.py, last 28 days).
    Returns (markdown, summary dict). Never raises: an API problem is reported, not hidden."""
    try:
        import seo_gsc_report as gscr
        rep = (builder or gscr.build)(today)
    except Exception as e:  # noqa: BLE001
        return f"Search Console check failed: {type(e).__name__}: {str(e)[:200]}", {"status": "error"}
    if rep.get("status") != "ok":
        return (f"Search Console: {rep.get('status')} ({rep.get('reason', '')}). "
                "Setup: python3 scripts/gsc_oauth_setup.py"), {"status": rep.get("status")}
    a, t = rep["analysis"], rep["analysis"]["totals"]
    pos = [q["position"] for q in a.get("top_queries", []) if q.get("impressions")]
    lines = [f"Source: Search Console API, {rep['period'][0]} to {rep['period'][1]} (actual data).",
             f"- Clicks {t['clicks']}, impressions {t['impressions']}, CTR {t['ctr'] * 100:.1f}%, "
             f"pages with impressions {t['pages']}, queries {t['queries']}"
             + (f", avg position of top queries {sum(pos) / len(pos):.1f}" if pos else "")]
    for label, key, fmt in (("Low CTR pages (fix title/description first)", "low_ctr_pages",
                             lambda x: f"{x.get('page', '')} — {x['impressions']} impr, CTR {x['ctr'] * 100:.1f}%"),
                            ("Striking distance (positions 8-20)", "striking_distance",
                             lambda x: f"\"{x.get('query', '')}\" pos {x['position']:.1f}, {x['impressions']} impr")):
        items = a.get(key, [])[:5]
        lines.append(f"- {label}: " + ("none" if not items else ""))
        lines += [f"  - {fmt(x)}" for x in items]
    if not t["impressions"]:
        lines.append("- No impressions yet: Google has not shown the site in results in this period (new site). "
                     "Technical fixes continue; GSC-driven title changes start once impressions exist.")
    summary = {"status": "ok", "clicks": t["clicks"], "impressions": t["impressions"], "ctr": t["ctr"],
               "low_ctr": len(a.get("low_ctr_pages", [])), "striking": len(a.get("striking_distance", []))}
    return "\n".join(lines), summary


def run(run_no=None, dry_run=False, no_deploy=False, pages_limit=None, now=None, lh=run_lighthouse,
        builder=build, issues_fn=site_issues, deployer=gate_and_deploy, notify=alert, gsc_fn=None):
    now = now or dt.datetime.now()
    cfg = load_config()
    run_no = run_no or slot_for(now)
    rec = {"run": run_no, "started": now.isoformat(timespec="seconds"), "status": "running", "dry_run": dry_run}
    history = load_history()
    lessons = load_lessons()
    stale = stale_check(cfg, now)
    if stale:
        rec["stale_before_start"] = stale
    save_state(last_run=rec["started"], status="running")
    deadline = time.time() + cfg["run_budget_s"]
    try:
        with gs.FileLock("seo-agent", max_age=2 * 3600):
            builder()
            pages = select_pages(cfg, now.date(), run_no)
            if pages_limit:
                pages = pages[:pages_limit]
            rec["pages"] = pages
            with Server(site_dir()) as srv:
                before = audit_pages(pages, srv, cfg, lh, deadline)
                rec["before"], rec["before_summary"] = before, score_summary(before, cfg["target"])
                issues = issues_fn()
                rec["issues_before"] = counts(issues)
                overrides = gs.load_json(P("overrides"), {"pages": {}, "img_alt": {}})
                overrides.setdefault("pages", {})
                fixes, skipped = plan_fixes(before, issues, history, lessons, overrides, cfg, now.date())
                # earlier changes that coincided with a >=5-point decline on their page are rolled back first
                for old in previous_decline_reverts(history, before, cfg):
                    fixes.append({"page": old["page"], "field": old["field"], "value": old.get("old", ""), "old": old["value"],
                                  "reason": "rollback: " + old["why"] + " (correlation, re-measured)", "fingerprint": old["fingerprint"],
                                  "rollback": True})
                rec["skipped"] = skipped
                kept, reverted = [], []
                if fixes and not dry_run:
                    prev = apply_fixes([f for f in fixes if not f.get("rollback")], rec["started"])
                    for f in [f for f in fixes if f.get("rollback")]:
                        revert_fix(f, {"pages": {}})
                    builder()
                    changed_pages = sorted({f["page"] for f in fixes} & set(pages))
                    after_part = audit_pages(changed_pages, srv, cfg, lh, deadline + 300) if changed_pages else {}
                    for fx, why in regressions(before, after_part, [f for f in fixes if not f.get("rollback")]):
                        revert_fix(fx, prev)
                        reverted.append((fx, why))
                    if reverted:
                        builder()
                        after_part.update(audit_pages(sorted({f['page'] for f, _ in reverted}), srv, cfg, lh, deadline + 600))
                    for fx in fixes:
                        if any(fx is r for r, _ in reverted):
                            continue
                        fx["seo_before"] = before.get(fx["page"], {}).get("seo")
                        fx["seo_after"] = after_part.get(fx["page"], {}).get("seo")
                        kept.append(fx)
                    after = dict(before)
                    after.update(after_part)
                    issues_after = issues_fn()
                else:
                    after, issues_after = before, issues
                    if fixes and dry_run:
                        rec["dry_run_fixes"] = fixes
            rec["after"], rec["after_summary"] = after, score_summary(after, cfg["target"])
            rec["issues"] = issues_after
            rec["issues_after"] = counts(issues_after)
            rec["issue_keys"] = sorted({f"{i['check']}" for i in issues_after})
            rec["changes_kept"], rec["_reverted"] = kept, reverted
            rec["reverted"] = [{**fx, "why": why} for fx, why in reverted]
            changed = bool(kept or reverted) and not dry_run
            rec.update(deployer(changed, dry_run, no_deploy))
            if not rec["after_summary"]["pages_audited"]:
                raise RuntimeError("no page could be audited (Lighthouse failed on every page)")
            rec["status"] = "ok"
    except Exception as e:
        rec["status"] = "failed"
        rec["error"] = f"{type(e).__name__}: {str(e)[:500]}"
        rec["trace"] = traceback.format_exc()[-2000:]
    rec["finished"] = dt.datetime.now().isoformat(timespec="seconds")
    if gsc_fn:  # real Search Console data in every run report (main() passes gsc_section; tests stay offline)
        rec["gsc"], rec["gsc_summary"] = gsc_fn(now.date())
    if rec["status"] == "ok":
        learn(history, rec, lessons, cfg)
    report = write_report(rec, history + [rec], cfg)
    rec["report"] = str(report.relative_to(gs.ROOT))
    clean = {k: v for k, v in rec.items() if not k.startswith("_")}
    append_history(clean)
    if run_no == 3 or rec.get("summary_requested"):
        daily_summary(now.date(), load_history(), cfg)
    if rec["status"] == "ok":
        save_state(status="ok", last_success=rec["started"], last_report=rec["report"],
                   seo_min=rec["after_summary"]["seo_min"], seo_mean=rec["after_summary"]["seo_mean"])
        problems = []
        if not rec["after_summary"]["target_met"]:
            problems.append(f"SEO below {cfg['target']} on {', '.join(rec['after_summary']['below_target'][:5]) or 'some pages'}")
        if rec["reverted"]:
            problems.append(f"{len(rec['reverted'])} change(s) reverted after a regression")
        if problems and not dry_run:
            notify("; ".join(problems) + f" — report {rec['report']}")
    else:
        save_state(status="failed", last_error=rec["error"], last_report=rec["report"])
        if not dry_run:
            notify(f"run {run_no} FAILED: {rec['error'][:160]} — report {rec['report']}")
    gs.log(NAME, f"run {run_no} {rec['status']}: SEO min {rec.get('after_summary', {}).get('seo_min')} "
                 f"mean {rec.get('after_summary', {}).get('seo_mean')} -> {rec['report']}")
    return rec


def latest_report():
    base = gs.ROOT / "reports" / "seo"
    files = sorted(base.glob("*/run-*.md"), key=lambda f: f.stat().st_mtime) if base.exists() else []
    return files[-1] if files else None


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", type=int, choices=[1, 2, 3])
    ap.add_argument("--dry-run", action="store_true", help="audit + plan, no file changes, no deploy, no alerts")
    ap.add_argument("--no-deploy", action="store_true")
    ap.add_argument("--pages", type=int, help="limit pages (testing)")
    ap.add_argument("--latest", action="store_true")
    ap.add_argument("--summary", action="store_true")
    ap.add_argument("--status", action="store_true")
    a = ap.parse_args(argv)
    if a.latest:
        f = latest_report()
        print(f"{f}\n\n{f.read_text()}" if f else "no SEO report yet")
        return 0
    if a.summary:
        print(daily_summary(dt.date.today(), load_history(), load_config()))
        return 0
    if a.status:
        s = gs.load_json(P("state"), {})
        print(json.dumps({**s, "stale": stale_check(load_config(), dt.datetime.now())}, indent=1))
        return 0
    rec = run(a.run, a.dry_run, a.no_deploy, a.pages, gsc_fn=gsc_section)
    return 0 if rec["status"] == "ok" else 1


if __name__ == "__main__":
    sys.exit(main())
