#!/usr/bin/env python3
"""Skip a late scheduled run when its slot already ran (GitHub cron can fire hours late; the Netlify backup scheduler
netlify/functions/dispatch.mjs has usually started that slot already, so a late cron would run the job twice).

Used by .github/workflows/_job.yml for `schedule` events only:
  python3 scripts/schedule_guard.py "<cron>"   -> prints "skip" or "run"
The slot is the latest time matching the cron (UTC, minute + hour fields only: "M H * * *", H may be a list) at or
before now. "skip" when another run of the same workflow was created at or after the slot (minus 1 min) and is not
cancelled. Any API problem prints "run" (never lose a job because the check failed).
Env: GITHUB_REPOSITORY, GITHUB_WORKFLOW_REF (owner/repo/.github/workflows/<file>@ref), GITHUB_RUN_ID, GH_TOKEN.
"""
import datetime as dt
import json
import os
import sys
import urllib.request


def latest_slot(cron, now):
    minute, hours = cron.split()[:2]
    best = None
    for day in (0, -1):
        for h in hours.split(","):
            t = dt.datetime(now.year, now.month, now.day, int(h), int(minute), tzinfo=dt.timezone.utc) + dt.timedelta(days=day)
            if t <= now and (best is None or t > best):
                best = t
    return best


def other_runs(repo, wf_file, since, token, opener=urllib.request.urlopen):
    url = (f"https://api.github.com/repos/{repo}/actions/workflows/{wf_file}/runs"
           f"?created=%3E%3D{since.strftime('%Y-%m-%dT%H:%M:%SZ')}&per_page=20")
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"})
    with opener(req, timeout=20) as r:
        return json.load(r).get("workflow_runs", [])


def decide(cron, now, runs, run_id):
    slot = latest_slot(cron, now)
    if slot is None:
        return "run"
    for r in runs:
        if str(r.get("id")) == str(run_id) or r.get("conclusion") == "cancelled":
            continue
        created = dt.datetime.strptime(r["created_at"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=dt.timezone.utc)
        if created >= slot - dt.timedelta(minutes=1):
            return "skip"
    return "run"


def main(argv=None, env=os.environ, now=None, opener=urllib.request.urlopen):
    argv = argv if argv is not None else sys.argv[1:]
    cron = (argv[0] if argv else "").strip()
    try:
        now = now or dt.datetime.now(dt.timezone.utc)
        slot = latest_slot(cron, now)
        wf_file = env["GITHUB_WORKFLOW_REF"].split("@")[0].rsplit("/", 1)[-1]
        runs = other_runs(env["GITHUB_REPOSITORY"], wf_file, slot - dt.timedelta(minutes=1), env["GH_TOKEN"], opener)
        out = decide(cron, now, runs, env.get("GITHUB_RUN_ID"))
    except Exception as e:  # noqa: BLE001
        print(f"schedule guard: check failed ({type(e).__name__}); running", file=sys.stderr)
        out = "run"
    print(out)
    return out


if __name__ == "__main__":
    main()
