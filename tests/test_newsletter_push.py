"""Newsletter + push: verified-only issues, UTM, disclosure, no unauthorized prices, dedupe, draft vs send
gating, provider errors/429, report parsing; push eligibility, caps, gating, NOT_CONFIGURED. No network."""
import datetime as dt
import io
import json
import shutil
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import gs_common as gs  # noqa: E402
import newsletter as nl  # noqa: E402
import push_notify as pn  # noqa: E402

TAG = "formlessrealm-21"
DAY = dt.date(2026, 11, 29)  # a Sunday


def prod(asin, cat="Home & Kitchen", **kw):
    p = {"asin": asin, "title": f"Product {asin}", "category": cat, "blurb": "Useful thing.", "store": "amazon",
         "_stars": 4.2, "_available": True}
    p.update(kw)
    return p


class Resp(io.BytesIO):
    headers = {}

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class FakeAPI:
    """Records requests; returns queued JSON or raises queued HTTP errors."""

    def __init__(self, *responses):
        self.calls, self.responses = [], list(responses)

    def __call__(self, req, timeout=None):
        self.calls.append((req.get_method(), req.full_url, json.loads(req.data) if req.data else None, dict(req.headers)))
        r = self.responses.pop(0) if self.responses else {}
        if isinstance(r, int):
            raise urllib.error.HTTPError(req.full_url, r, "err", {"Retry-After": "0"}, io.BytesIO(b'{"message":"x"}'))
        return Resp(json.dumps(r).encode())


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        (self.tmp / "data" / "newsletter").mkdir(parents=True)
        (self.tmp / "site").mkdir()
        self.env = {"AMAZON_TRACKING_ID": TAG}
        self.p = [mock.patch.object(gs, "DATA", self.tmp / "data"), mock.patch.object(gs, "LOGS", self.tmp / "logs"),
                  mock.patch.object(gs, "env", lambda k, d="": self.env.get(k, d)),
                  mock.patch.object(nl, "DIR", self.tmp / "data" / "newsletter"),
                  mock.patch.object(nl, "CONFIG", self.tmp / "data" / "newsletter" / "config.json"),
                  mock.patch.object(nl, "HISTORY", self.tmp / "data" / "newsletter" / "history.json"),
                  mock.patch.object(pn, "HISTORY", self.tmp / "data" / "push" / "history.json")]
        for x in self.p:
            x.start()

    def tearDown(self):
        for x in self.p:
            x.stop()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def products(self, items):
        gs.save_json(self.tmp / "data" / "products.json", items)


class TestIssue(Base):
    def test_verified_only_utm_disclosure_and_no_unauthorized_prices(self):
        items = [prod("B0GOOD0001", price_inr=499, price_source="scraped"),  # price not authorized -> hidden
                 prod("B0GOOD0002", "Home Decor", price_inr=799, price_source="pa-api", price_verified_at="2026-11-29T08:00"),
                 prod("B0LOW00001", _stars=3.1), prod("B0GONE0001", _available=False),
                 prod("B0GOOD0003", "Electronics")]
        issue = nl.build_issue(items, DAY, {}, site=self.tmp / "site")
        keys = [r["key"] for r in issue["items"]]
        self.assertEqual(sorted(keys), ["B0GOOD0001", "B0GOOD0002", "B0GOOD0003"])
        for r in issue["items"]:
            self.assertIn("utm_source=newsletter&utm_medium=email&utm_campaign=2026-11-29", r["link"])
            self.assertIn(f"utm_content={r['key']}", r["link"])
            self.assertTrue(r["link"].startswith(gs.SITE_URL))
        self.assertNotIn("₹499", issue["html"])
        self.assertIn("₹799", issue["html"])
        self.assertIn("Amazon Associate", issue["html"])
        self.assertIn("{{ unsubscribe }}", issue["html"])
        self.assertIn("Prices change often", issue["text"])

    def test_dedupe_and_category_cap(self):
        items = [prod(f"B0KIT0000{i}") for i in range(5)] + [prod("B0DEC00001", "Home Decor")]
        history = {"2026-11-22": {"items": ["B0KIT00000"]}, "2026-09-01": {"items": ["B0KIT00001"]}}
        issue = nl.build_issue(items, DAY, history, site=self.tmp / "site")
        keys = [r["key"] for r in issue["items"]]
        self.assertNotIn("B0KIT00000", keys)  # featured 7 days ago
        self.assertLessEqual(sum(k.startswith("B0KIT") for k in keys), 2)

    def test_product_page_link_preferred_when_present(self):
        (self.tmp / "site" / "p").mkdir()
        (self.tmp / "site" / "p" / "b0good0001.html").write_text("x")
        self.assertTrue(nl.landing(prod("B0GOOD0001"), self.tmp / "site").endswith("/p/b0good0001.html"))
        self.assertIn("picks.html#B0OTHER001", nl.landing(prod("B0OTHER001"), self.tmp / "site"))

    def test_due_weekly_and_daily(self):
        cfg = dict(nl.DEFAULT_CONFIG)
        self.assertTrue(nl.due(DAY, cfg, {}))
        self.assertFalse(nl.due(DAY - dt.timedelta(days=1), cfg, {}))
        self.assertFalse(nl.due(DAY, cfg, {"2026-11-29": {}}))
        self.assertTrue(nl.due(DAY - dt.timedelta(days=1), {**cfg, "schedule": "daily"}, {}))


class TestNewsletterRun(Base):
    def setUp(self):
        super().setUp()
        self.products([prod(f"B0P{i:07d}", c) for i, c in enumerate(["Home & Kitchen", "Home Decor", "Electronics", "Personal Care"])])
        self.env.update({"BREVO_API_KEY": "k", "NEWSLETTER_LIST_ID": "3", "NEWSLETTER_SENDER_EMAIL": "deals@example.com"})

    def history(self):
        return json.loads((self.tmp / "data" / "newsletter" / "history.json").read_text())

    def test_off_by_default(self):
        api = FakeAPI()
        self.assertEqual(nl.main([], today=DAY, opener=api), 0)
        self.assertEqual(api.calls, [])

    def test_enabled_creates_draft_only(self):
        self.env["ENABLE_NEWSLETTER"] = "1"
        api = FakeAPI({"id": 42})
        nl.main([], today=DAY, opener=api)
        self.assertEqual([(c[0], c[1].split("/v3")[1]) for c in api.calls], [("POST", "/emailCampaigns")])
        body = api.calls[0][2]
        self.assertEqual(body["recipients"]["listIds"], [3])
        self.assertIn("api-key", {k.lower() for k in api.calls[0][3]})
        self.assertEqual(self.history()["2026-11-29"]["status"], "draft")

    def test_send_flag_sends_and_429_is_retried(self):
        self.env.update({"ENABLE_NEWSLETTER": "1", "NEWSLETTER_SEND": "1"})
        api = FakeAPI(429, {"id": 7}, {})
        nl.main([], today=DAY, opener=api, sleep=lambda s: None)
        self.assertTrue(api.calls[-1][1].endswith("/emailCampaigns/7/sendNow"))
        self.assertEqual(self.history()["2026-11-29"]["status"], "sent")

    def test_provider_error_recorded_and_not_configured(self):
        self.env["ENABLE_NEWSLETTER"] = "1"
        self.assertEqual(nl.main([], today=DAY, opener=FakeAPI(400)), 1)
        self.assertEqual(self.history()["2026-11-29"]["status"], "failed")
        (self.tmp / "data" / "newsletter" / "history.json").unlink()
        del self.env["BREVO_API_KEY"]
        nl.main([], today=DAY, opener=FakeAPI())
        self.assertIn("NOT_CONFIGURED", self.history()["2026-11-29"]["status"])

    def test_thin_issue_skipped(self):
        self.env["ENABLE_NEWSLETTER"] = "1"
        self.products([prod("B0ONLY0001")])
        api = FakeAPI()
        nl.main([], today=DAY, opener=api)
        self.assertEqual(api.calls, [])

    def test_report_parses_stats(self):
        gs.save_json(self.tmp / "data" / "newsletter" / "history.json", {"2026-11-29": {"status": "sent", "campaign_id": 7, "items": []}})
        api = FakeAPI({"status": "sent", "statistics": {"globalStats": {"delivered": 120, "uniqueViews": 40, "uniqueClicks": 9,
                                                                         "unsubscriptions": 1}}})
        nl.main(["--report"], today=DAY, opener=api)
        text = (self.tmp / "data" / "newsletter" / "report-2026-11-29.md").read_text()
        self.assertIn("delivered 120 | opens 40 | clicks 9 | unsubscribes 1", text)


class TestPush(Base):
    NOW = dt.datetime(2026, 11, 29, 10, 0)

    def test_candidates_verified_drops_campaigns_new(self):
        site = self.tmp / "site"
        (site / "sale.html").write_text("x")
        (site / "home-kitchen.html").write_text("x")
        products = [prod("B0DROP0001", price_source="pa-api"), prod("B0DROP0002", price_source="scraped"),
                    prod("B0NEW00001", verified_at="2026-11-29T03:00"), prod("B0NEW00002", verified_at="2026-11-28T20:00"),
                    prod("B0OLD00001", verified_at="2026-10-01T00:00", category="Electronics")]
        drops = {"B0DROP0001": {"old": 999, "new": 799}, "B0DROP0002": {"old": 999, "new": 499}}
        camps = [{"id": "sale", "name": "Big Sale", "status": "active", "page": "sale.html"},
                 {"id": "old", "name": "Old", "status": "ended", "page": "sale.html"}]
        c = pn.candidates(products, self.NOW.date(), drops, camps, site)
        self.assertEqual([x["kind"] for x in c], ["price_drop", "campaign", "new_products"])
        self.assertIn("B0DROP0001", c[0]["id"])  # scraped-price drop ignored
        self.assertIn("utm_source=push&utm_medium=web_push", c[0]["url"])
        self.assertEqual(c[2]["target"]["filters"][0]["key"], "cat_home_kitchen")

    def test_caps(self):
        h = {"a": {"status": "sent", "at": "2026-11-29T01:00"}}
        self.assertFalse(pn.allowed_now(h, self.NOW, 1, 20)[0])
        h = {"a": {"status": "sent", "at": "2026-11-29T00:00"}}
        self.assertFalse(pn.allowed_now(h, self.NOW, 2, 20)[0])  # under the daily cap, but only 10 h since last push
        h = {"a": {"status": "sent", "at": "2026-11-27T09:00"}}
        self.assertTrue(pn.allowed_now(h, self.NOW, 1, 20)[0])

    def _setup_campaign(self):
        site = self.tmp / "site"
        (site / "sale.html").write_text("x")
        self.products([prod("B0X0000001")])
        return site, [{"id": "sale", "name": "Big Sale", "status": "active", "page": "sale.html"}]

    def test_gating_and_send(self):
        site, camps = self._setup_campaign()
        with mock.patch("campaigns.campaigns", return_value=camps):
            api = FakeAPI()
            pn.main([], now=self.NOW, opener=api, site=site)
            self.assertEqual(api.calls, [])  # switches off
            self.env.update({"ENABLE_PUSH": "1", "PUSH_SEND": "1"})
            pn.main([], now=self.NOW, opener=api, site=site)
            self.assertEqual(api.calls, [])  # NOT_CONFIGURED
            self.env.update({"ONESIGNAL_APP_ID": "app", "ONESIGNAL_REST_API_KEY": "rk"})
            api = FakeAPI({"id": "n1"})
            pn.main([], now=self.NOW, opener=api, site=site)
            m, url, body, headers = api.calls[0]
            self.assertTrue(url.startswith("https://api.onesignal.com/notifications"))
            self.assertEqual(body["included_segments"], ["Subscribed Users"])
            self.assertEqual(headers.get("Authorization"), "Key rk")
            api2 = FakeAPI({"id": "n2"})
            pn.main([], now=self.NOW + dt.timedelta(days=2), opener=api2, site=site)
            self.assertEqual(api2.calls, [])  # same campaign never re-sent

    def test_failed_send_recorded_and_retryable(self):
        site, camps = self._setup_campaign()
        self.env.update({"ENABLE_PUSH": "1", "PUSH_SEND": "1", "ONESIGNAL_APP_ID": "app", "ONESIGNAL_REST_API_KEY": "rk"})
        with mock.patch("campaigns.campaigns", return_value=camps):
            pn.main([], now=self.NOW, opener=FakeAPI(400), site=site)
            h = json.loads((self.tmp / "data" / "push" / "history.json").read_text())
            self.assertEqual(h["campaign:sale"]["status"], "failed")
            api = FakeAPI({"id": "n3"})
            pn.main([], now=self.NOW + dt.timedelta(hours=1), opener=api, site=site)
            self.assertEqual(len(api.calls), 1)


if __name__ == "__main__":
    unittest.main()
