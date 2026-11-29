"""Free-minutes guard: billing rounding, month pace decisions, cached usage counting. No network."""
import datetime as dt
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import actions_budget as b  # noqa: E402


def job(secs, runner="GitHub Actions 1", concl="success"):
    a = dt.datetime(2026, 12, 3, 3, 0, 0, tzinfo=dt.timezone.utc)
    return {"started_at": a.isoformat().replace("+00:00", "Z"),
            "completed_at": (a + dt.timedelta(seconds=secs)).isoformat().replace("+00:00", "Z"),
            "runner_name": runner, "conclusion": concl}


class TestBudget(unittest.TestCase):
    def test_rounds_up_like_github(self):
        self.assertEqual(b.job_minutes(job(5)), 1)
        self.assertEqual(b.job_minutes(job(61)), 2)
        self.assertEqual(b.job_minutes(job(600)), 10)
        self.assertEqual(b.job_minutes(job(300, concl="skipped")), 0)
        self.assertEqual(b.job_minutes(job(300, runner=None)), 0)  # quota-blocked: never got a runner

    def test_pace_and_caps(self):
        d10 = dt.date(2026, 12, 10)  # pace at day 10 of 31 with budget 1000 = 322
        self.assertTrue(b.decide("optional", 300, d10, 1000)[0])
        self.assertFalse(b.decide("optional", 400, d10, 1000)[0])
        self.assertFalse(b.decide("optional", 860, dt.date(2026, 12, 31), 1000)[0])  # 85 % stop
        self.assertTrue(b.decide("essential", 1200, d10, 1000)[0])
        self.assertFalse(b.decide("essential", 1250, d10, 1000)[0])  # hard cap 1.25 x

    def test_usage_counted_once_and_reset_monthly(self):
        tmp = Path(tempfile.mkdtemp())
        calls = []

        def api(path):
            calls.append(path)
            if path.endswith("/jobs?per_page=100"):
                return {"jobs": [job(90), job(20)]}
            return {"workflow_runs": [{"id": 1, "status": "completed", "name": "Telegram posts"},
                                      {"id": 2, "status": "in_progress", "name": "Morning run"}]}
        try:
            c = tmp / "budget.json"
            self.assertEqual(b.month_usage(dt.date(2026, 12, 3), api, c)["used"], 3)
            n = len(calls)
            self.assertEqual(b.month_usage(dt.date(2026, 12, 3), api, c)["used"], 3)
            self.assertEqual(len(calls), n + 1)  # finished run not re-fetched
            self.assertEqual(json.loads(c.read_text())["month"], "2026-12")
            b.month_usage(dt.date(2027, 1, 2), api, c)
            self.assertEqual(json.loads(c.read_text())["month"], "2027-01")
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
