"""Scheduler health check + pre-deploy gate. Everything mocked: plists, logs, launchctl, state, notify."""
import datetime as dt
import json
import os
import plistlib
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import health_check as hc  # noqa: E402
import predeploy_gate as pg  # noqa: E402

NOW = dt.datetime(2026, 12, 1, 12, 0)


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        for d in ("agents", "logs", "data"):
            (self.tmp / d).mkdir()
        self.p = [mock.patch.object(hc, "LOGS", self.tmp / "logs"), mock.patch.object(hc, "DATA", self.tmp / "data"),
                  mock.patch.object(hc, "ROOT", self.tmp)]
        for x in self.p:
            x.start()

    def tearDown(self):
        for x in self.p:
            x.stop()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def plist(self, name, hours, run_job=True, installed=dt.datetime(2026, 11, 29, 2, 0)):
        args = (["/bin/bash", "/x/scripts/run_job.sh", name, "scripts/x.py"] if run_job
                else ["/bin/bash", "/x/scripts/run_scheduled_post.sh"])
        d = {"Label": f"com.goingsocial.{name}", "ProgramArguments": args,
             "StartCalendarInterval": [{"Hour": h, "Minute": m} for h, m in hours],
             "StandardOutPath": str(self.tmp / "logs" / f"{name}.log")}
        f = self.tmp / "agents" / f"com.goingsocial.{name}.plist"
        f.write_bytes(plistlib.dumps(d))
        ts = installed.timestamp()
        os.utime(f, (ts, ts))

    def log(self, name, lines):
        (self.tmp / "logs" / f"job-{name}.log").write_text("\n".join(lines) + "\n")

    def launchctl(self, labels, status=0):
        out = "PID\tStatus\tLabel\n" + "".join(f"-\t{status}\tcom.goingsocial.{l}\n" for l in labels)
        return lambda *a, **k: mock.Mock(stdout=out)

    def report(self, loaded, state=None, env=None):
        return hc.build_report(now=NOW, plist_dirs=[self.tmp / "agents"], run=self.launchctl(loaded),
                               env=env or {}, state=state or {})

    def status(self, r, job):
        return next(j for j in r["jobs"] if j["job"] == job)["status"]


class TestJobStatus(Base):
    def test_ok_failed_missed_never_ran_not_loaded(self):
        self.plist("daily", [(9, 0)])
        self.log("daily", ["2026-12-01 09:00:02 [daily] start: scripts/daily_run.py", "2026-12-01 09:03:10 [daily] exit 0"])
        self.plist("discovery", [(8, 30)])
        self.log("discovery", ["2026-12-01 08:30:01 [discovery] start: x", "2026-12-01 08:40:00 [discovery] exit 1"])
        self.plist("summary", [(9, 30)])  # due at 09:30, nothing logged today -> missed (daily ran nearby)
        self.log("summary", ["2026-11-30 09:30:00 [summary] start: x", "2026-11-30 09:31:00 [summary] exit 0"])
        self.plist("youtube-upload", [(18, 0)], installed=dt.datetime(2026, 12, 1, 11, 0))  # first slot 18:00 today
        self.plist("feed-check", [(9, 30)])
        r = self.report(["daily", "discovery", "summary", "youtube-upload"])
        self.assertEqual(self.status(r, "daily"), "ok")
        self.assertEqual(self.status(r, "discovery"), "failed")
        self.assertEqual(self.status(r, "summary"), "missed")
        self.assertEqual(self.status(r, "youtube-upload"), "never_ran")
        self.assertEqual(self.status(r, "feed-check"), "not_loaded")
        self.assertIn("discovery:failed", r["issues"])
        self.assertNotIn("youtube-upload:never_ran", r["issues"])

    def test_missed_while_mac_asleep(self):
        self.plist("daily", [(9, 0)])
        self.log("daily", ["2026-11-30 09:00:02 [daily] start: x", "2026-11-30 09:01:00 [daily] exit 0"])
        r = self.report(["daily"])
        job = next(j for j in r["jobs"] if j["job"] == "daily")
        self.assertEqual(job["status"], "missed")
        self.assertIn("asleep", job["detail"])

    def test_script_job_error_and_crash_without_exit(self):
        self.plist("telegram-post", [(8, 0), (11, 0)], run_job=False)
        (self.tmp / "logs" / "telegram-post.log").write_text(
            "=== 2026-12-01 11:00:01 IST ===\nposted: x\nerror: telegram_post failed\n")
        self.plist("daily", [(9, 0)])
        self.log("daily", ["2026-12-01 09:00:02 [daily] start: x"])  # no exit, no lock
        r = self.report(["telegram-post", "daily"])
        self.assertEqual(self.status(r, "telegram-post"), "failed")
        self.assertEqual(self.status(r, "daily"), "failed")
        (self.tmp / "data" / ".job-daily.lockdir").mkdir()
        self.assertEqual(self.status(self.report(["telegram-post", "daily"]), "daily"), "running")


class TestStepsFlagsSecrets(Base):
    def test_off_by_flag_is_not_a_failure(self):
        state = {"last_run": "2026-12-01", "last_results": {
            "deploy": "skipped (AUTO_DEPLOY is off; site built and checked locally)",
            "community": "skipped (ENABLE_COMMUNITY is off)", "verify": "ERROR: captcha",
            "build": "build + checks OK", "report": "skipped (dry run)"}}
        r = self.report([], state=state)
        self.assertEqual(set(r["steps"]["off_by_flag"]), {"deploy", "community"})
        self.assertEqual(set(r["steps"]["failed"]), {"verify"})
        self.assertIn("step:verify:failed", r["issues"])
        self.assertNotIn("step:deploy:failed", r["issues"])

    def test_no_secret_values_in_output(self):
        env = {"TELEGRAM_BOT_TOKEN": "123:SECRETVALUE", "AUTO_DEPLOY": "0", "ENABLE_TRENDING": "1",
               "YT_PRIVACY": "private", "ENABLE_WEIRD": "sk-live-abc", "YT_CLIENT_SECRET": "GOCSPX-zzz"}
        r = self.report([], env=env)
        blob = json.dumps(r) + hc.to_markdown(r)
        for secret in ("SECRETVALUE", "sk-live-abc", "GOCSPX-zzz"):
            self.assertNotIn(secret, blob)
        self.assertEqual(r["flags"]["AUTO_DEPLOY"], "0")
        self.assertEqual(r["flags"]["ENABLE_WEIRD"], "set")
        self.assertEqual(r["credentials"]["TELEGRAM_BOT_TOKEN"], "set")
        self.assertEqual(r["credentials"]["REDDIT_CLIENT_ID"], "missing")

    def test_stale_lock_reported(self):
        lock = self.tmp / "data" / ".job-daily.lockdir"
        lock.mkdir()
        old = (NOW - dt.timedelta(hours=5)).timestamp()
        os.utime(lock, (old, old))
        with mock.patch("time.time", return_value=NOW.timestamp()):
            r = self.report([])
        self.assertTrue(any("job-daily" in l["path"] for l in r["stale_locks"]))


class TestAlerts(Base):
    def test_one_alert_per_issue_per_day(self):
        r = {"issues": ["daily:failed", "summary:missed"],
             "jobs": [{"job": "daily", "status": "failed", "detail": "exit 1"},
                      {"job": "summary", "status": "missed", "detail": "no run"}]}
        sent = []
        path = self.tmp / "data" / "health-alerts.json"
        self.assertEqual(hc.alert(r, notify=sent.append, now=NOW, path=path), ["daily:failed", "summary:missed"])
        self.assertEqual(hc.alert(r, notify=sent.append, now=NOW, path=path), [])  # same day: deduped
        self.assertEqual(len(sent), 1)
        self.assertIn("exit 1", sent[0])
        self.assertEqual(hc.alert(r, notify=sent.append, now=NOW + dt.timedelta(days=1), path=path),
                         ["daily:failed", "summary:missed"])  # new day: alert again

    def test_no_alert_when_healthy(self):
        sent = []
        self.assertEqual(hc.alert({"issues": [], "jobs": []}, notify=sent.append, now=NOW,
                                  path=self.tmp / "data" / "a.json"), [])
        self.assertEqual(sent, [])


class TestGate(unittest.TestCase):
    def setUp(self):
        self.site = Path(tempfile.mkdtemp())
        (self.site / "feed.xml").write_text("<rss><channel><item><title>x</title></item></channel></rss>")
        (self.site / "index.html").write_text('<a href="https://www.amazon.in/dp/B0X?tag=formlessrealm-21">x</a>')

    def tearDown(self):
        shutil.rmtree(self.site, ignore_errors=True)

    def ok_run(self, *a, **k):
        return mock.Mock(returncode=0, stdout="Ran 10 tests\n\nOK\n", stderr="")

    def test_all_pass(self):
        ok, checks = pg.gate(run=self.ok_run, site=self.site, tags={"formlessrealm-21"},
                             schema_script=self.site / "none.py")
        self.assertTrue(ok, checks)
        self.assertIn("1 items", checks["feed"]["detail"])

    def test_failing_tests_block_deploy(self):
        def run(cmd, **k):
            if "unittest" in cmd:
                return mock.Mock(returncode=1, stdout="FAIL: test_x (t.T)\nRan 5 tests\nFAILED (failures=1)\n", stderr="")
            return self.ok_run()
        ok, checks = pg.gate(run=run, site=self.site, tags={"formlessrealm-21"}, schema_script=self.site / "none.py")
        self.assertFalse(ok)
        self.assertIn("FAIL: test_x", checks["tests"]["detail"])

    def test_untagged_link_bad_feed_and_site_errors_block(self):
        (self.site / "p.html").write_text('<a href="https://www.amazon.in/dp/B0Y">no tag</a>')
        (self.site / "feed.xml").write_text("<rss><broken")
        def run(cmd, **k):
            if "check_site.py" in " ".join(cmd):
                return mock.Mock(returncode=1, stdout="ERROR p.html: broken internal link\n", stderr="")
            return self.ok_run()
        ok, checks = pg.gate(skip_tests=True, run=run, site=self.site, tags={"formlessrealm-21"},
                             schema_script=self.site / "none.py")
        self.assertFalse(ok)
        self.assertFalse(checks["tags"]["pass"])
        self.assertFalse(checks["feed"]["pass"])
        self.assertIn("broken internal link", checks["site"]["detail"])
        self.assertEqual(checks["tests"]["detail"], "skipped (--skip-tests)")

    def test_schema_validator_failure_blocks(self):
        script = self.site / "validate.py"
        script.write_text("")
        def run(cmd, **k):
            if str(script) in cmd:
                return mock.Mock(returncode=1, stdout="ERROR p.html: forbidden key offers\n", stderr="")
            return self.ok_run()
        ok, checks = pg.gate(skip_tests=True, run=run, site=self.site, tags={"formlessrealm-21"}, schema_script=script)
        self.assertFalse(ok)
        self.assertIn("offers", checks["schema"]["detail"])


if __name__ == "__main__":
    unittest.main()


class TestMissedSchedules(unittest.TestCase):
    def runs(self, items):
        out = json.dumps(items)
        return lambda *a, **k: mock.Mock(stdout=out)

    def test_no_runs_means_every_schedule_missed_and_dispatched_runs_count(self):
        now = dt.datetime(2026, 11, 29, 19, 0, tzinfo=dt.timezone.utc)
        manual = [{"workflowName": "Morning run", "conclusion": "success", "status": "completed",
                   "createdAt": "2026-11-29T11:27:00Z", "event": "workflow_dispatch", "url": "u"}]
        rows = hc.cloud_job_results(now, run=self.runs(manual))
        missed = sorted(r["job"] for r in rows if r["status"] == "missed")
        self.assertEqual(missed, sorted(set(hc.EXPECTED_SCHEDULED) - {"Morning run"}))
        morning = next(r for r in rows if r["job"] == "Morning run")
        self.assertEqual(morning["status"], "ok")
        self.assertIn("GitHub cron not firing", morning["detail"])
        rep = {"jobs": rows, "steps": {"failed": []}, "stale_locks": [], "low_disk": False}
        self.assertIn("Telegram posts:missed", hc.issues(rep))

    def test_scheduled_runs_are_ok(self):
        now = dt.datetime(2026, 11, 30, 19, 0, tzinfo=dt.timezone.utc)
        sched = [{"workflowName": n, "conclusion": "success", "status": "completed",
                  "createdAt": "2026-11-30T15:30:00Z", "event": "schedule", "url": "u"} for n in hc.EXPECTED_SCHEDULED]
        rows = hc.cloud_job_results(now, run=self.runs(sched))
        self.assertEqual({r["status"] for r in rows}, {"ok"})
