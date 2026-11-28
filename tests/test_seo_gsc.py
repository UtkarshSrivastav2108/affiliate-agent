"""Search Console report, OAuth helper and keyword map validation. No network: API calls are mocked."""
import datetime as dt
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import gs_common as gs  # noqa: E402
import seo_gsc_report as r  # noqa: E402
import seo_keyword_map as km  # noqa: E402
import gsc_oauth_setup as setup  # noqa: E402


def row(page, query, clicks, impr, pos):
    return {"page": page, "query": query, "clicks": clicks, "impressions": impr,
            "ctr": clicks / impr if impr else 0, "position": pos}


KM = {"clusters": [{"queries": ["mahadev painting for living room", "car dashboard idols"]}]}


class TestAnalysis(unittest.TestCase):
    def test_low_ctr_and_striking_distance(self):
        rows = [row("/a", "mahadev painting for living room", 1, 300, 9.0),
                row("/b", "car dashboard idols", 30, 200, 3.0),
                row("/c", "random gadget", 0, 40, 15.0)]
        a = r.analyze(rows, [], KM)
        self.assertEqual([p["page"] for p in a["low_ctr_pages"]], ["/a"])
        self.assertEqual({q["query"] for q in a["striking_distance"]}, {"mahadev painting for living room", "random gadget"})
        self.assertEqual(a["totals"]["clicks"], 31)
        self.assertEqual([q["query"] for q in a["content_gaps"]], ["random gadget"])

    def test_declining_pages(self):
        cur = r.by([row("/a", "x", 2, 100, 5)], "page")
        prev = r.by([row("/a", "x", 10, 120, 5), row("/b", "y", 1, 10, 5)], "page")
        out = r.declining_pages(cur, prev)
        self.assertEqual([d["page"] for d in out], ["/a"])

    def test_weighted_position(self):
        p = r.by([row("/a", "q1", 0, 100, 10), row("/a", "q2", 0, 300, 2)], "page")["/a"]
        self.assertEqual(p["position"], 4.0)

    def test_periods_respect_data_lag(self):
        (s, e), (ps, pe) = r.periods(dt.date(2026, 11, 29))
        self.assertEqual(e, dt.date(2026, 11, 26))
        self.assertEqual((e - s).days, 27)
        self.assertEqual(pe, s - dt.timedelta(days=1))


class TestSources(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_csv_export_with_gsc_headers(self):
        f = self.tmp / "q.csv"
        f.write_text("Top queries,Clicks,Impressions,CTR,Position\nshiva painting for home,3,150,2%,8.4\n")
        rows = r.read_csv(f)
        self.assertEqual(rows[0]["query"], "shiva painting for home")
        self.assertAlmostEqual(rows[0]["ctr"], 0.02)
        self.assertEqual(rows[0]["impressions"], 150)

    def test_not_configured_without_token(self):
        with mock.patch.object(gs, "env", lambda k, d="": d):
            rep = r.build(dt.date(2026, 11, 29))
        self.assertEqual(rep["status"], gs.NOT_CONFIGURED)
        self.assertIn("NOT_CONFIGURED", r.render(rep))

    def test_api_flow_pages_through_results(self):
        envs = {"GSC_REFRESH_TOKEN": "r", "GSC_SITE_URL": "sc-domain:example.com", "YT_CLIENT_ID": "c", "YT_CLIENT_SECRET": "s"}
        calls = []

        def http(method, url, headers=None, body=None, **k):
            calls.append((url, body))
            if "oauth2" in url:
                return {"access_token": "tok"}
            dims = body["dimensions"]
            return {"rows": [{"keys": ["/p", "q"][:len(dims)], "clicks": 1, "impressions": 50, "ctr": 0.02, "position": 9.0}]}
        with mock.patch.object(gs, "env", lambda k, d="": envs.get(k, d)), \
                mock.patch.object(gs, "load_json", lambda p, d=None: KM):
            rep = r.build(dt.date(2026, 11, 29), http=http)
        self.assertEqual(rep["status"], "ok")
        self.assertIn("sc-domain%3Aexample.com", calls[1][0])  # site URL encoded in the path
        self.assertEqual(rep["analysis"]["totals"]["impressions"], 50)

    def test_api_error_is_reported_not_raised(self):
        envs = {"GSC_REFRESH_TOKEN": "r", "GSC_SITE_URL": "sc-domain:example.com"}

        def http(*a, **k):
            raise gs.HttpError(403, "forbidden")
        with mock.patch.object(gs, "env", lambda k, d="": envs.get(k, d)):
            rep = r.build(dt.date(2026, 11, 29), http=http)
        self.assertEqual(rep["status"], "error")


class TestOAuthHelper(unittest.TestCase):
    def test_reuses_youtube_client_unless_gsc_client_set(self):
        with mock.patch.object(gs, "env", lambda k, d="": {"YT_CLIENT_ID": "yt", "YT_CLIENT_SECRET": "ys"}.get(k, d)):
            self.assertEqual(setup.client(), ("yt", "ys"))
        with mock.patch.object(gs, "env", lambda k, d="": {"YT_CLIENT_ID": "yt", "YT_CLIENT_SECRET": "ys",
                                                           "GSC_CLIENT_ID": "g", "GSC_CLIENT_SECRET": "gs"}.get(k, d)):
            self.assertEqual(setup.client(), ("g", "gs"))

    def test_read_only_scope_and_site_choice(self):
        self.assertEqual(setup.SCOPE, "https://www.googleapis.com/auth/webmasters.readonly")
        sites = [{"siteUrl": "sc-domain:a.com"}, {"siteUrl": "https://goingsocial-deals.netlify.app/"}]
        self.assertEqual(setup.pick_site(sites, "2"), "https://goingsocial-deals.netlify.app/")
        self.assertIsNone(setup.pick_site(sites, "3"))
        self.assertIsNone(setup.pick_site(sites, "x"))


class TestKeywordMap(unittest.TestCase):
    def test_repo_keyword_map_is_valid(self):
        self.assertEqual(km.validate(km.load()), [])

    def test_rejects_invented_metrics_and_unbacked_queries(self):
        data = km.load()
        bad = json.loads(json.dumps(data))
        bad["clusters"][0]["volume"] = 5000
        bad["clusters"][0]["queries"].append("made up query nobody searched")
        problems = km.validate(bad)
        self.assertTrue(any("invented metric" in p for p in problems))
        self.assertTrue(any("without evidence" in p for p in problems))


if __name__ == "__main__":
    unittest.main()
