import datetime as dt
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import schedule_guard as g  # noqa: E402

U = dt.timezone.utc


def run(i, created, conclusion="success"):
    return {"id": i, "created_at": created, "conclusion": conclusion}


class Guard(unittest.TestCase):
    def test_latest_slot_with_hour_list_and_previous_day(self):
        self.assertEqual(g.latest_slot("30 3,7,11,15 * * *", dt.datetime(2026, 11, 30, 9, 0, tzinfo=U)),
                         dt.datetime(2026, 11, 30, 7, 30, tzinfo=U))
        self.assertEqual(g.latest_slot("0 16 * * *", dt.datetime(2026, 12, 1, 2, 0, tzinfo=U)),
                         dt.datetime(2026, 11, 30, 16, 0, tzinfo=U))

    def test_late_cron_skips_when_backup_already_ran_the_slot(self):
        now = dt.datetime(2026, 11, 30, 12, 53, tzinfo=U)            # morning cron 03:00 fired ~10 h late
        runs = [run(2, "2026-11-30T12:53:19Z", None), run(1, "2026-11-30T03:10:24Z")]
        self.assertEqual(g.decide("0 3 * * *", now, runs, 2), "skip")

    def test_on_time_cron_runs_and_ignores_itself_and_cancelled(self):
        now = dt.datetime(2026, 11, 30, 3, 1, tzinfo=U)
        runs = [run(5, "2026-11-30T03:01:00Z", None), run(4, "2026-11-30T03:00:30Z", "cancelled"),
                run(3, "2026-11-29T03:05:00Z")]
        self.assertEqual(g.decide("0 3 * * *", now, runs, 5), "run")

    def test_api_failure_means_run(self):
        def boom(*a, **k):
            raise OSError("down")
        env = {"GITHUB_WORKFLOW_REF": "o/r/.github/workflows/morning.yml@refs/heads/main", "GITHUB_REPOSITORY": "o/r",
               "GH_TOKEN": "x", "GITHUB_RUN_ID": "1"}
        self.assertEqual(g.main(["0 3 * * *"], env=env, now=dt.datetime(2026, 11, 30, 5, tzinfo=U), opener=boom), "run")

    def test_job_workflow_uses_the_guard(self):
        wf = (Path(__file__).resolve().parent.parent / ".github" / "workflows" / "_job.yml").read_text()
        self.assertIn("schedule_guard.py", wf)
        self.assertIn("GS_SKIP", wf)


if __name__ == "__main__":
    unittest.main()
