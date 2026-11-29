#!/usr/bin/env python3
"""Scheduler health check: is every launchd job loaded, running on time and succeeding?

Reads (never writes) the launchd plists, job logs, launchctl status and data/state.json, then writes
data/health.json + reports/health-<date>.md. Statuses per job:
  ok          last expected run happened and exited 0
  failed      last run exited non-zero (or logged an error)
  running     started, no exit line yet, lock present
  missed      no run within GRACE after an expected slot ("Mac likely asleep/off" when no job ran then)
  not_loaded  plist installed but not loaded in launchd (or not installed at all)
  never_ran   installed recently; no slot has come due yet
Steps from data/state.json: "ERROR: ..." = failed; "skipped (X is off ...)" = off by flag (not a failure).
Flags are shown as 0/1/private/public only; credentials as set/missing names only (values never read out).

Usage: python3 scripts/health_check.py [--alert] [--strict] [--quiet]
  --alert   send the owner one alert per new issue per day (daily_run.notify: bot DM after /start,
            macOS notification fallback). Dedupe state: data/health-alerts.json
  --strict  exit 1 when there are failures or missed jobs (default: always exit 0, it's a reporter)
"""
import argparse
import datetime as dt
import json
import os
import plistlib
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
LOGS = ROOT / "logs"
OPS = ROOT / "ops"
AGENTS_DIR = Path.home() / "Library" / "LaunchAgents"
PREFIX = "com.goingsocial."
GRACE_MIN = 45            # a job counts as missed if nothing ran this long after its slot
STALE_LOCK_H = 3
LOW_DISK_GB = 5
FLAG_RE = re.compile(r"^(AUTO_[A-Z_]+|ENABLE_[A-Z_]+|YOUTUBE_UPLOAD|YT_PRIVACY|[A-Z_]*_AUTO_POST|"
                     r"COMMUNITY_AUTO_PUBLISH|META_PUBLISH|[A-Z_]*_PUBLISH)=(.*)$")
SAFE_FLAG_VALUES = {"0", "1", "true", "false", "yes", "no", "on", "off", "public", "private", "unlisted"}
CREDENTIALS = ["AMAZON_TRACKING_ID", "TELEGRAM_BOT_TOKEN", "TELEGRAM_CHANNEL", "NETLIFY_SITE_ID",
               "YT_CLIENT_ID", "YT_CLIENT_SECRET", "YT_REFRESH_TOKEN", "YT_CHANNEL_ID",
               "REDDIT_CLIENT_ID", "REDDIT_CLIENT_SECRET", "OUTREACH_SMTP_USER", "OUTREACH_SMTP_PASS",
               "ANALYTICS_UMAMI_WEBSITE_ID", "UMAMI_API_KEY", "GSC_REFRESH_TOKEN",
               "META_LONG_LIVED_TOKEN", "AMAZON_TAG_WEB", "AMAZON_TAG_TELEGRAM"]
ISSUE_STATUSES = {"failed", "missed", "not_loaded"}
TS_RE = r"(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d)"


# ------------------------------------------------------------------ inputs

def read_env(path=None):
    path = path or ROOT / ".env"
    out = {}
    if Path(path).exists():
        for line in Path(path).read_text().splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                k, v = line.split("=", 1)
                out[k.strip()] = v.strip()
    return out


def flags_summary(env):
    """Switch values only when they are plain on/off/privacy words; anything else is shown as 'set'."""
    out = {}
    for k, v in env.items():
        if FLAG_RE.match(f"{k}={v}"):
            out[k] = v if v.lower() in SAFE_FLAG_VALUES else "set"
    return dict(sorted(out.items()))


def credentials_summary(env):
    return {k: ("set" if env.get(k) else "missing") for k in CREDENTIALS}


def load_plists(dirs):
    """{job_name: {label, schedule:[(h,m,weekday|None)], log, kind, path, mtime}} for com.goingsocial.* plists."""
    jobs = {}
    for d in dirs:
        for f in sorted(Path(d).glob(f"{PREFIX}*.plist")) if Path(d).exists() else []:
            try:
                p = plistlib.loads(f.read_bytes())
            except Exception:
                continue
            label = p.get("Label") or f.stem
            name = label[len(PREFIX):] if label.startswith(PREFIX) else label
            args = p.get("ProgramArguments", [])
            sched = p.get("StartCalendarInterval") or []
            sched = sched if isinstance(sched, list) else [sched]
            slots = [(s.get("Hour"), s.get("Minute", 0), s.get("Weekday")) for s in sched if s.get("Hour") is not None]
            if any(str(a).endswith("run_job.sh") for a in args):
                i = next(i for i, a in enumerate(args) if str(a).endswith("run_job.sh"))
                job_log, kind, tag = LOGS / f"job-{args[i + 1]}.log", "run_job", args[i + 1]
            else:
                job_log, kind, tag = Path(p.get("StandardOutPath") or LOGS / f"{name}.log"), "script", name
            if name not in jobs:  # first dir wins (installed before ops)
                jobs[name] = {"label": label, "schedule": slots, "log": str(job_log), "kind": kind, "tag": tag,
                              "path": str(f), "mtime": f.stat().st_mtime,
                              "interval": p.get("StartInterval")}
    return jobs


def launchctl_status(run=subprocess.run):
    """{label: last_exit_status} for loaded com.goingsocial jobs (None if unknown)."""
    try:
        out = run(["launchctl", "list"], capture_output=True, text=True, timeout=20).stdout
    except Exception:
        return None
    loaded = {}
    for line in out.splitlines():
        parts = line.split()
        if len(parts) >= 3 and parts[2].startswith(PREFIX):
            try:
                loaded[parts[2]] = int(parts[1])
            except ValueError:
                loaded[parts[2]] = None
    return loaded


def parse_runs(log_path, kind, name):
    """List of runs [{start: dt, exit: int|None, error: bool}] from a job log, oldest first."""
    p = Path(log_path)
    if not p.exists():
        return []
    runs = []
    for line in p.read_text(errors="replace").splitlines():
        if kind == "run_job":
            m = re.match(TS_RE + r" \[" + re.escape(name) + r"\] (start:|exit (-?\d+)|previous run still active)", line)
            if not m:
                continue
            ts = dt.datetime.strptime(m.group(1), "%Y-%m-%d %H:%M:%S")
            if m.group(2) == "start:":
                runs.append({"start": ts, "exit": None, "error": False})
            elif m.group(3) is not None and runs:
                runs[-1]["exit"] = int(m.group(3))
            elif "previous run still active" in m.group(2):
                runs.append({"start": ts, "exit": 0, "error": False, "skipped_overlap": True})
        else:  # run_scheduled_post.sh style: "=== 2026-11-29 08:00:01 IST ===" then output lines
            m = re.match(r"=== " + TS_RE, line)
            if m:
                runs.append({"start": dt.datetime.strptime(m.group(1), "%Y-%m-%d %H:%M:%S"), "exit": None,
                             "error": False})
            elif runs and re.match(r"(error:|Traceback|Telegram error)", line.strip()):
                runs[-1]["error"] = True
    return runs


def last_expected_slot(schedule, now, lookback_days=8):
    """Most recent scheduled datetime <= now (weekday: launchd 0/7=Sunday ... 6=Saturday)."""
    best = None
    for back in range(lookback_days):
        day = (now - dt.timedelta(days=back)).date()
        for h, m, wd in schedule:
            if wd is not None and (day.isoweekday() % 7) != (wd % 7):
                continue
            t = dt.datetime.combine(day, dt.time(int(h), int(m)))
            if t <= now and (best is None or t > best):
                best = t
        if best:
            return best
    return best


# ------------------------------------------------------------------ evaluation

def evaluate_job(name, job, loaded, now, all_starts):
    runs = parse_runs(job["log"], job["kind"], job.get("tag", name))
    last = runs[-1] if runs else None
    slot = last_expected_slot(job["schedule"], now) if job["schedule"] else None
    installed_at = dt.datetime.fromtimestamp(job["mtime"])
    res = {"job": name, "label": job["label"], "schedule": [f"{h:02d}:{m:02d}" for h, m, _ in job["schedule"]],
           "log": job["log"], "runs_logged": len(runs), "expected_last_slot": slot.isoformat() if slot else None,
           "last_start": last["start"].isoformat() if last else None,
           "last_exit": last["exit"] if last else None}
    lc_exit = loaded.get(job["label"]) if loaded is not None else None
    if loaded is not None and job["label"] not in loaded:
        res["status"], res["detail"] = "not_loaded", "plist exists but launchd has not loaded it"
        return res
    due = slot is not None and now >= slot + dt.timedelta(minutes=GRACE_MIN) and slot >= installed_at
    if last and slot and last["start"] >= slot - dt.timedelta(minutes=5):
        pass  # ran for the latest slot: judge its result below
    elif due:
        quiet = not any(slot - dt.timedelta(minutes=5) <= s <= slot + dt.timedelta(minutes=GRACE_MIN)
                        for s in all_starts)
        res["status"] = "missed"
        res["detail"] = (f"no run after {slot:%d %b %H:%M}"
                         + (" (Mac likely asleep/off: no job ran in that window)" if quiet else ""))
        return res
    if not last:
        res["status"], res["detail"] = "never_ran", "no scheduled slot has come due since it was installed"
        if job["kind"] == "script" and lc_exit not in (None, 0):
            res["status"], res["detail"] = "failed", f"launchd last exit status {lc_exit}"
        return res
    if last["exit"] is None and job["kind"] == "run_job":
        lock = DATA / f".job-{Path(job['log']).stem.replace('job-', '')}.lockdir"
        if lock.exists():
            res["status"], res["detail"] = "running", f"started {last['start']:%d %b %H:%M}"
            return res
        res["status"], res["detail"] = "failed", "started but no exit line (crashed or killed)"
        return res
    if (last["exit"] not in (None, 0)) or last["error"] or (job["kind"] == "script" and lc_exit not in (None, 0)):
        code = last["exit"] if last["exit"] is not None else lc_exit
        res["status"] = "failed"
        res["detail"] = f"last run {last['start']:%d %b %H:%M} " + (f"exit {code}" if code is not None else "logged an error")
        return res
    res["status"], res["detail"] = "ok", f"last run {last['start']:%d %b %H:%M}"
    return res


def step_results(state):
    out = {"failed": {}, "off_by_flag": {}, "skipped": {}, "ok": {}}
    for k, v in (state.get("last_results") or {}).items():
        v = str(v)
        if v.startswith("ERROR"):
            out["failed"][k] = v[:200]
        elif v.startswith("skipped") and re.search(r"\b(is off|off;|ENABLE_|AUTO_|switch)", v):
            out["off_by_flag"][k] = v[:120]
        elif v.startswith("skipped"):
            out["skipped"][k] = v[:120]
        else:
            out["ok"][k] = v[:120]
    return out


def stale_locks(now_ts=None):
    now_ts = now_ts or time.time()
    out = []
    for p in list(DATA.glob(".job-*.lockdir")) + list(DATA.glob(".daily*.lock")):
        age_h = (now_ts - p.stat().st_mtime) / 3600
        if age_h > STALE_LOCK_H:
            out.append({"path": str(p.relative_to(ROOT)), "age_hours": round(age_h, 1)})
    return out


CLOUD_FAIL = {"failure", "timed_out", "startup_failure"}
# Workflows that must run on their own schedule every day (names as in .github/workflows/*.yml "name:")
EXPECTED_SCHEDULED = ("Telegram posts", "Morning run", "SEO agent", "Evening run", "Coupon refresh")


def cloud_job_results(now, run=subprocess.run, hours=26):
    """In GitHub Actions (GS_CLOUD=1): latest scheduled run of each workflow in the last `hours`,
    from `gh run list` (GH_TOKEN = the job's own token). Same row shape as evaluate_job."""
    try:
        out = run(["gh", "run", "list", "--limit", "80", "--json", "workflowName,conclusion,status,createdAt,event,url"],
                  capture_output=True, text=True, timeout=60).stdout
        runs = json.loads(out or "[]")
    except Exception as e:
        return [{"job": "github-actions", "label": "gh", "schedule": [], "status": "failed",
                 "detail": f"could not read workflow runs: {str(e)[:80]}"}]
    cutoff = now.astimezone(dt.timezone.utc) - dt.timedelta(hours=hours) if now.tzinfo else \
        dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=hours)
    latest, dispatched = {}, {}
    for r in runs:
        when = dt.datetime.fromisoformat(r["createdAt"].replace("Z", "+00:00"))
        if when < cutoff:
            continue
        if r.get("event") == "workflow_dispatch":  # started by the Netlify backup scheduler (or by hand)
            dispatched.setdefault(r["workflowName"], (r, when))
        if r.get("event") != "schedule" or r["workflowName"] in latest:
            continue
        latest[r["workflowName"]] = (r, when)
    rows = []
    # A scheduled workflow with no run at all in the window is "missed" (29 Nov 2026: GitHub never registered the
    # crons of the new repo and this report still said "all good"). Runs started by the backup scheduler
    # (netlify/functions/dispatch.mjs, workflow_dispatch) count as ran, with a note that GitHub's cron isn't firing.
    for name in EXPECTED_SCHEDULED:
        if name in latest:
            continue
        if name in dispatched:
            r, when = dispatched[name]
            latest[name] = (r, when)
            continue
        rows.append({"job": name, "label": "github", "schedule": [], "status": "missed",
                     "detail": f"no run in the last {hours} h (GitHub cron not firing and the Netlify backup "
                               f"scheduler didn't start it: is GH_DISPATCH_TOKEN set?)"})
    for name, (r, when) in sorted(latest.items()):
        if r["status"] != "completed":
            status = "running"
        elif r.get("conclusion") in CLOUD_FAIL:
            status = "failed"
        else:
            status = "ok"
        via = " (via backup scheduler / manual: GitHub cron not firing)" if r.get("event") == "workflow_dispatch" else ""
        rows.append({"job": name, "label": "github", "schedule": [], "status": status,
                     "detail": f"{r.get('conclusion') or r['status']} at {when.astimezone().strftime('%d %b %H:%M')}{via} {r.get('url', '')}"})
    return rows


def build_report(now=None, plist_dirs=None, run=subprocess.run, env=None, state=None):
    now = now or dt.datetime.now()
    cloud = os.environ.get("GS_CLOUD") == "1" and not plist_dirs
    jobs = {} if cloud else load_plists(plist_dirs or [AGENTS_DIR])
    available = sorted(set(load_plists([OPS])) - set(jobs)) if not plist_dirs and not cloud else []
    loaded = None if cloud else launchctl_status(run)
    all_starts = [r["start"] for n, j in jobs.items() for r in parse_runs(j["log"], j["kind"], j.get("tag", n))]
    results = cloud_job_results(now, run) if cloud else \
        [evaluate_job(n, j, loaded, now, all_starts) for n, j in sorted(jobs.items())]
    env = env if env is not None else read_env()
    state = state if state is not None else json.loads((DATA / "state.json").read_text()) if (DATA / "state.json").exists() else {}
    free_gb = round(shutil.disk_usage(ROOT).free / 1e9, 1)
    report = {"checked_at": now.isoformat(timespec="minutes"), "jobs": results,
              "not_installed_from_ops": available,
              "steps": step_results(state), "last_daily_run": state.get("last_run"),
              "flags": flags_summary(env), "credentials": credentials_summary(env),
              "disk_free_gb": free_gb, "low_disk": free_gb < LOW_DISK_GB, "stale_locks": stale_locks(),
              "launchctl_available": loaded is not None}
    report["issues"] = issues(report)
    return report


def issues(report):
    out = [f"{j['job']}:{j['status']}" for j in report["jobs"] if j["status"] in ISSUE_STATUSES]
    out += [f"step:{k}:failed" for k in report["steps"]["failed"]]
    out += [f"lock:{l['path']}" for l in report["stale_locks"]]
    if report["low_disk"]:
        out.append("disk:low")
    return out


# ------------------------------------------------------------------ output

ICON = {"ok": "✅", "failed": "❌", "missed": "⚠️", "not_loaded": "⛔", "never_ran": "⏳", "running": "🔄"}


def to_markdown(r):
    lines = [f"# Scheduler health — {r['checked_at']}", "",
             f"Issues: {len(r['issues'])}" + (f" ({', '.join(r['issues'])})" if r["issues"] else " — all good"), "",
             "| Job | Schedule (IST) | Status | Detail |", "|---|---|---|---|"]
    for j in r["jobs"]:
        lines.append(f"| {j['job']} | {', '.join(j['schedule']) or '-'} | {ICON.get(j['status'], '')} {j['status']} | {j['detail']} |")
    s = r["steps"]
    lines += ["", f"## daily_run steps (last run {r['last_daily_run'] or 'never'})",
              "- Failed: " + (", ".join(f"{k} ({v[:80]})" for k, v in s["failed"].items()) or "none"),
              "- Off by flag (not failures): " + (", ".join(s["off_by_flag"]) or "none"),
              "- Skipped (other): " + (", ".join(s["skipped"]) or "none"),
              "", "## Switches", ", ".join(f"{k}={v}" for k, v in r["flags"].items()) or "none",
              "", "## Credentials (presence only)",
              ", ".join(f"{k}: {v}" for k, v in r["credentials"].items()),
              "", f"Disk free: {r['disk_free_gb']} GB" + (" (LOW)" if r["low_disk"] else ""),
              "Stale locks: " + (", ".join(f"{l['path']} ({l['age_hours']} h)" for l in r["stale_locks"]) or "none")]
    if r.get("not_installed_from_ops"):
        lines.append("Available in ops/ but not installed (by design): " + ", ".join(r["not_installed_from_ops"]))
    if any(j["status"] == "missed" for j in r["jobs"]) and os.environ.get("GS_CLOUD") != "1":
        lines += ["", "Missed runs usually mean the Mac was asleep or off at that time. launchd runs a missed "
                  "calendar job once on wake; to wake automatically: `sudo pmset repeat wakeorpoweron MTWRFSU 07:55:00`."]
    return "\n".join(lines) + "\n"


def alert(report, notify=None, now=None, path=None):
    """Send one alert per new issue per day. Returns the issues alerted."""
    path = Path(path or DATA / "health-alerts.json")
    today = (now or dt.datetime.now()).date().isoformat()
    seen = json.loads(path.read_text()) if path.exists() else {}
    sent_today = set(seen.get(today, []))
    new = [i for i in report["issues"] if i not in sent_today]
    if not new:
        return []
    details = {f"{j['job']}:{j['status']}": j["detail"] for j in report["jobs"]}
    text = "Going Social health alert:\n" + "\n".join(f"• {i} — {details.get(i, '')}".rstrip(" —") for i in new)
    if notify is None:
        sys.path.insert(0, str(ROOT / "scripts"))
        import daily_run  # reuse the owner notification path (bot DM after /start, macOS fallback)
        state = json.loads((DATA / "state.json").read_text()) if (DATA / "state.json").exists() else {}
        notify = lambda t: daily_run.notify(state, t)
    notify(text)
    seen = {d: v for d, v in seen.items() if d >= (dt.date.fromisoformat(today) - dt.timedelta(days=7)).isoformat()}
    seen[today] = sorted(sent_today | set(new))
    path.write_text(json.dumps(seen, indent=1) + "\n")
    return new


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--alert", action="store_true")
    ap.add_argument("--strict", action="store_true")
    ap.add_argument("--quiet", action="store_true")
    a = ap.parse_args(argv)
    r = build_report()
    (DATA / "health.json").write_text(json.dumps(r, indent=1, default=str) + "\n")
    (ROOT / "reports").mkdir(exist_ok=True)
    md = to_markdown(r)
    (ROOT / "reports" / f"health-{dt.date.today()}.md").write_text(md)
    if not a.quiet:
        print(md)
    if a.alert:
        sent = alert(r)
        print(f"alerts sent: {len(sent)}")
    return 1 if (a.strict and r["issues"]) else 0


if __name__ == "__main__":
    sys.exit(main())
