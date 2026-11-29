#!/usr/bin/env python3
"""Free-minutes guard for GitHub Actions (GitHub Free = 2,000 Linux minutes a month for the whole account,
shared with every other private repo). Counts this repo's billable minutes this month (each job rounded UP
to a whole minute, as GitHub bills) and decides whether a job may run:

  essential (Telegram posts, daily build + deploy): allowed until HARD_CAP (default 1.25 x budget)
  optional  (SEO agent passes, Shorts, AI agents, summary extras): allowed only while usage is on or
            below the month's pace (budget x day/days-in-month) and under 85 % of the budget

Budget = ACTIONS_BUDGET_MIN (default 1000, leaving the other half of the free 2,000 for other repos).
Usage:  python3 scripts/actions_budget.py --need optional   -> exit 0 = go, exit 3 = skip (prints why)
        python3 scripts/actions_budget.py --report           -> print usage
Needs GH_TOKEN (the job's own token, actions:read) and GITHUB_REPOSITORY; outside Actions it uses gh's login.
Cache: data/actions-budget.json (finished runs are counted once).
"""
import argparse
import calendar
import datetime as dt
import json
import math
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / "data" / "actions-budget.json"
REPO = os.environ.get("GITHUB_REPOSITORY", "UtkarshSrivastav2108/affiliate-agent")
SKIP = 3


def gh_api(path, run=subprocess.run):
    out = run(["gh", "api", path], capture_output=True, text=True, timeout=60)
    if out.returncode != 0:
        raise RuntimeError(out.stderr.strip()[:200])
    return json.loads(out.stdout or "{}")


def job_minutes(job):
    """Billable minutes of one job: whole minutes, rounded up; skipped/never-started jobs cost 0."""
    if job.get("conclusion") == "skipped" or not job.get("started_at") or not job.get("completed_at"):
        return 0
    if not job.get("runner_name"):  # never got a runner (e.g. quota block): not billed
        return 0
    a = dt.datetime.fromisoformat(job["started_at"].replace("Z", "+00:00"))
    b = dt.datetime.fromisoformat(job["completed_at"].replace("Z", "+00:00"))
    secs = (b - a).total_seconds()
    return max(1, math.ceil(secs / 60)) if secs > 0 else 0


def month_usage(today=None, api=gh_api, cache_path=CACHE):
    today = today or dt.date.today()
    month = today.strftime("%Y-%m")
    cache = json.loads(cache_path.read_text()) if cache_path.exists() else {}
    if cache.get("month") != month:
        cache = {"month": month, "runs": {}}
    page = 1
    while True:
        data = api(f"/repos/{REPO}/actions/runs?created=%3E%3D{month}-01&per_page=100&page={page}")
        runs = data.get("workflow_runs", [])
        for r in runs:
            rid = str(r["id"])
            if r.get("status") != "completed" or rid in cache["runs"]:
                continue
            jobs = api(f"/repos/{REPO}/actions/runs/{rid}/jobs?per_page=100").get("jobs", [])
            cache["runs"][rid] = {"name": r.get("name"), "minutes": sum(job_minutes(j) for j in jobs)}
        if len(runs) < 100:
            break
        page += 1
    cache["used"] = sum(v["minutes"] for v in cache["runs"].values())
    cache["checked_at"] = dt.datetime.now().isoformat(timespec="minutes")
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    cache_path.write_text(json.dumps(cache, indent=1))
    return cache


def decide(need, used, today=None, budget=None):
    today = today or dt.date.today()
    budget = budget or int(os.environ.get("ACTIONS_BUDGET_MIN", "1000"))
    days = calendar.monthrange(today.year, today.month)[1]
    pace = budget * today.day / days
    hard = budget * 1.25
    if need == "essential":
        ok = used < hard
        why = f"used {used} of hard cap {hard:.0f} min"
    else:
        ok = used <= pace and used < budget * 0.85
        why = f"used {used} min, month pace {pace:.0f}, budget {budget}"
    return ok, why


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--need", choices=["essential", "optional"])
    ap.add_argument("--report", action="store_true")
    a = ap.parse_args(argv)
    try:
        used = month_usage()["used"]
    except Exception as e:  # cannot measure: let essential run, hold optional back
        print(f"[actions-budget] usage unavailable ({e}); essential=go optional=skip")
        return 0 if a.need != "optional" else SKIP
    if a.report or not a.need:
        print(f"[actions-budget] {used} billable minutes this month (budget {os.environ.get('ACTIONS_BUDGET_MIN', '1000')})")
        return 0
    ok, why = decide(a.need, used)
    print(f"[actions-budget] {a.need}: {'GO' if ok else 'SKIP'} ({why})")
    return 0 if ok else SKIP


if __name__ == "__main__":
    sys.exit(main())
