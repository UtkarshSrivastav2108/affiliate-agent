#!/usr/bin/env python3
"""Pre-deploy gate: the site goes live only if every check passes.

Checks (each reported pass/fail with a reason):
  tests       python3 -m unittest discover -s tests   (full suite, timeout)
  site        scripts/check_site.py                   (links, affiliate tags, disclosure, images, ...)
  feed        deals-site/feed.xml parses and has items (Pinterest RSS)
  schema      .claude/skills/seo-schema-validator/scripts/validate_schema.py (read-only; only if present)
  sitemap     sitemap.xml has not lost more than 15% of the URLs that are live now (an old copy once replaced 235 with 21)
  tags        every amazon.in product link in deals-site/*.html carries one of our Associates tags
Exit 0 = all passed (deploy allowed); exit 1 = blocked. Writes data/predeploy-gate.json.

Usage: python3 scripts/predeploy_gate.py [--skip-tests] [--json]
Designed to be called by daily_run step_build before step_deploy.
"""
import argparse
import datetime as dt
import json
import os
import re
import subprocess
import sys
import urllib.request
import xml.dom.minidom
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SITE = ROOT / "deals-site"
PY = sys.executable
SCHEMA = ROOT / ".claude" / "skills" / "seo-schema-validator" / "scripts" / "validate_schema.py"
TEST_TIMEOUT = 900
LIVE_SITEMAP = "https://goingsocial-deals.netlify.app/sitemap.xml"


def _run(cmd, timeout, run=subprocess.run):
    try:
        r = run(cmd, cwd=ROOT, capture_output=True, text=True, timeout=timeout)
        return r.returncode, (r.stdout or "") + (r.stderr or "")
    except subprocess.TimeoutExpired:
        return 124, f"timed out after {timeout}s"
    except Exception as e:
        return 1, str(e)


def check_tests(run=subprocess.run):
    code, out = _run([PY, "-m", "unittest", "discover", "-s", "tests"], TEST_TIMEOUT, run)
    summary = next((l for l in reversed(out.splitlines()) if l.startswith(("OK", "FAILED", "Ran "))), "")
    ran = next((l for l in out.splitlines() if l.startswith("Ran ")), "")
    if code == 0:
        return True, f"{ran} {summary}".strip()
    fails = [l for l in out.splitlines() if l.startswith(("FAIL:", "ERROR:"))][:8]
    return False, f"{summary or 'tests failed'}; " + "; ".join(fails)


def check_site(run=subprocess.run):
    code, out = _run([PY, "scripts/check_site.py"], 300, run)
    errs = [l for l in out.splitlines() if l.startswith("ERROR")][:8]
    return code == 0, ("OK" if code == 0 else "; ".join(errs) or out.strip()[-300:])


def check_feed(site=SITE):
    f = Path(site) / "feed.xml"
    if not f.exists():
        return False, "deals-site/feed.xml missing"
    try:
        n = len(xml.dom.minidom.parseString(f.read_bytes()).getElementsByTagName("item"))
    except Exception as e:
        return False, f"feed.xml does not parse: {str(e)[:120]}"
    return (n > 0), f"{n} items" if n else "feed.xml has no items"


def check_schema(run=subprocess.run, script=SCHEMA):
    if not Path(script).exists():
        return True, "validator not installed (skipped)"
    code, out = _run([PY, str(script), "--site", str(SITE)], 300, run)
    return code == 0, ("no JSON-LD errors" if code == 0 else out.strip()[-400:])


def check_tags(site=SITE, tags=None):
    tags = tags or _tags()
    if not tags:
        return False, "no Associates tag configured (AMAZON_TRACKING_ID)"
    bad = []
    for f in Path(site).rglob("*.html"):
        if f.name.startswith("google"):
            continue
        for href in re.findall(r'href="(https?://(?:www\.)?amazon\.in/[^"]+)"', f.read_text(errors="replace")):
            if "/dp/" in href or "/gp/product/" in href:
                m = re.search(r"[?&](?:amp;)?tag=([^&\"]+)", href)
                if not m or m.group(1) not in tags:
                    bad.append(f"{f.relative_to(site)}: {href[:80]}")
    return (not bad), ("all Amazon product links tagged" if not bad else f"{len(bad)} untagged: " + "; ".join(bad[:5]))


def check_links(run=subprocess.run):
    """Affiliate link audit across every channel (scripts/link_audit.py exits 1 on errors)."""
    if not (ROOT / "scripts" / "link_audit.py").exists():
        return True, "link audit not installed (skipped)"
    code, out = _run([PY, "scripts/link_audit.py"], 300, run)
    tail = (out.strip().splitlines() or [""])[-1][:200]
    return code == 0, (tail or "link audit OK") if code == 0 else ("link audit errors: " + out.strip()[-300:])


def _live_sitemap():
    with urllib.request.urlopen(LIVE_SITEMAP, timeout=20) as r:
        return r.read().decode("utf-8", "replace")


def check_sitemap(site=SITE, live=_live_sitemap):
    """Block a deploy that would drop many indexed pages. ALLOW_SITEMAP_SHRINK=1 for a deliberate clean-up."""
    f = Path(site) / "sitemap.xml"
    if not f.exists():
        return False, "deals-site/sitemap.xml missing"
    new = f.read_text(encoding="utf-8").count("<loc>")
    try:
        old = live().count("<loc>")
    except Exception as e:  # offline: the other checks still decide
        return new > 0, f"{new} URLs (live site not reachable: {type(e).__name__})"
    if new < old * 0.85 and os.environ.get("ALLOW_SITEMAP_SHRINK") != "1":
        return False, f"sitemap would shrink from {old} to {new} URLs"
    return new > 0, f"{new} URLs (live: {old})"


def _tags():
    env = {}
    p = ROOT / ".env"
    if p.exists():
        for line in p.read_text().splitlines():
            if "=" in line and not line.startswith("#"):
                k, v = line.split("=", 1)
                env[k.strip()] = v.strip()
    return {v for k, v in env.items() if (k == "AMAZON_TRACKING_ID" or k.startswith("AMAZON_TAG_")) and v}


def gate(skip_tests=False, run=subprocess.run, site=SITE, tags=None, schema_script=SCHEMA):
    checks = {}
    checks["tests"] = (True, "skipped (--skip-tests)") if skip_tests else check_tests(run)
    checks["site"] = check_site(run)
    checks["feed"] = check_feed(site)
    checks["schema"] = check_schema(run, schema_script)
    if Path(site) == SITE:
        checks["sitemap"] = check_sitemap(site)
    checks["tags"] = check_tags(site, tags)
    checks["links"] = check_links(run)
    ok = all(v[0] for v in checks.values())
    return ok, {k: {"pass": v[0], "detail": v[1]} for k, v in checks.items()}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--skip-tests", action="store_true")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    ok, checks = gate(skip_tests=a.skip_tests)
    out = {"checked_at": dt.datetime.now().isoformat(timespec="minutes"), "deploy_allowed": ok, "checks": checks}
    (ROOT / "data" / "predeploy-gate.json").write_text(json.dumps(out, indent=1) + "\n")
    if a.json:
        print(json.dumps(out, indent=1))
    else:
        for k, v in checks.items():
            print(f"{'PASS' if v['pass'] else 'FAIL'}  {k}: {v['detail']}")
        print("DEPLOY ALLOWED" if ok else "DEPLOY BLOCKED")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
