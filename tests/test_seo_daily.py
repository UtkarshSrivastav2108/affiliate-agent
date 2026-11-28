"""Daily SEO & revenue report: metric tagging, unavailable sources, earnings log, derived revenue per click.
No network or real git/check_site: everything external is mocked."""
import datetime as dt
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import gs_common as gs  # noqa: E402
import seo_daily_report as d  # noqa: E402

CSV = ("month,network,channel_tag,clicks,orders,gross_sales_inr,commission_pending_inr,commission_approved_inr,"
       "commission_paid_inr,notes,campaign\n"
       "2026-12,amazon,formlessrealm-21,200,4,3200,96,0,0,dashboard,\n"
       "2026-11,amazon,formlessrealm-21,16,0,0,0,0,0,old,\n")


def fake_run(cmd, **k):
    if "git" in cmd[0]:
        return mock.Mock(returncode=0, stdout="abc1234 2026-12-10 Add guide\ndeals-site/guides/x.html\n", stderr="")
    return mock.Mock(returncode=0, stdout="checked 17 html pages\nOK\n", stderr="")


class TestDaily(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        (self.tmp / "earnings-log.csv").write_text(CSV)
        self.p = mock.patch.object(gs, "DATA", self.tmp)
        self.p.start()

    def tearDown(self):
        self.p.stop()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_everything_unavailable_without_credentials(self):
        with mock.patch.object(gs, "env", lambda k, de="": de):
            rep = d.build(dt.date(2026, 12, 10), run=fake_run, http=lambda *a, **k: self.fail("no network"))
        self.assertEqual(rep["organic"]["summary"]["kind"], "unavailable")
        self.assertEqual(rep["outbound_clicks_today"]["kind"], "unavailable")
        self.assertEqual(rep["indexed_pages"]["kind"], "unavailable")
        self.assertEqual(rep["revenue_per_outbound_click"]["kind"], "unavailable")
        self.assertEqual(rep["commissions_mtd"]["kind"], "actual")
        self.assertEqual(rep["commissions_mtd"]["value"]["amazon"]["orders"], 4)
        self.assertTrue(rep["technical"]["value"]["ok"])
        self.assertEqual(rep["content"]["value"]["files"], ["deals-site/guides/x.html"])
        md = d.render(rep)
        self.assertIn("unavailable", md)
        self.assertIn("actual", md)

    def test_revenue_per_click_needs_both_sources(self):
        envs = {"UMAMI_API_KEY": "k", "ANALYTICS_UMAMI_WEBSITE_ID": "w"}

        def http(method, url, headers=None, body=None, **k):
            self.assertIn("type=event", url)
            self.assertEqual(headers["x-umami-api-key"], "k")
            return [{"x": "outbound", "y": 48}, {"x": "affiliate_outbound_clicked", "y": 40}, {"x": "search_used", "y": 5}]
        with mock.patch.object(gs, "env", lambda k, de="": envs.get(k, de)):
            rep = d.build(dt.date(2026, 12, 10), run=fake_run, http=http)
        self.assertEqual(rep["outbound_clicks_mtd"]["value"]["outbound"], 48)
        self.assertEqual(rep["revenue_per_outbound_click"]["value"], 2.0)  # ₹96 / 48 clicks
        self.assertEqual(rep["revenue_per_outbound_click"]["kind"], "actual")

    def test_check_site_errors_are_surfaced(self):
        run = lambda cmd, **k: (mock.Mock(returncode=1, stdout="ERROR picks.html: product card without an image\n1 error(s)\n", stderr="")
                                if "check_site" in " ".join(map(str, cmd)) else fake_run(cmd))
        t = d.technical_issues(run)
        self.assertFalse(t["value"]["ok"])
        self.assertIn("product card without an image", t["value"]["errors"][0])

    def test_month_without_rows_is_unavailable(self):
        self.assertEqual(d.commissions("2027-01", self.tmp / "earnings-log.csv")["kind"], "unavailable")

    def test_umami_error_is_unavailable_not_zero(self):
        envs = {"UMAMI_API_KEY": "k", "ANALYTICS_UMAMI_WEBSITE_ID": "w"}

        def http(*a, **k):
            raise gs.HttpError(401, "bad key")
        with mock.patch.object(gs, "env", lambda k, de="": envs.get(k, de)):
            m = d.outbound_clicks(dt.date(2026, 12, 1), dt.date(2026, 12, 10), http)
        self.assertEqual(m["kind"], "unavailable")
        self.assertIsNone(m["value"])


if __name__ == "__main__":
    unittest.main()
