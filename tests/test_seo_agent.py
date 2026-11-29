"""SEO agent, SEO overrides and GA4/GTM consent tags. Lighthouse, builds, site audits and deploys are mocked."""
import datetime as dt
import json
import plistlib
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import gs_common as gs  # noqa: E402
import seo_agent as sa  # noqa: E402
import seo_overrides as so  # noqa: E402
import analytics_tags as at  # noqa: E402

PAGE = """<!doctype html><html><head><meta charset="utf-8"><title>{title}</title>
<meta name="description" content="{desc}">{robots}</head><body><main><h1>{h1}</h1>
<p class="lede">{lede}</p><img src="/img/a.svg"></main></body></html>"""


def lh_json(seo=1.0, failing=(), perf=0.9):
    refs = [{"id": i, "weight": 1} for i in ("document-title", "meta-description", "is-crawlable", "image-alt", "link-text")]
    audits = {r["id"]: {"score": 0 if r["id"] in failing else 1, "title": r["id"]} for r in refs}
    audits.update({"largest-contentful-paint": {"numericValue": 2100.4}, "cumulative-layout-shift": {"numericValue": 0.01},
                   "total-blocking-time": {"numericValue": 10}})
    return {"categories": {"seo": {"score": seo, "auditRefs": refs}, "performance": {"score": perf},
                           "accessibility": {"score": 1.0}, "best-practices": {"score": 1.0}}, "audits": audits}


class Sandbox(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        (self.tmp / "data" / "seo").mkdir(parents=True)
        self.site = self.tmp / "deals-site"
        (self.site / "p").mkdir(parents=True)
        self.write("index.html", title="Going Social Deals: hand-checked product picks from Indian stores",
                   desc="Useful finds checked before we list them. Search and compare well-rated products for your home.",
                   h1="Useful finds, checked before we list them",
                   lede="109 well-rated products for your home, kitchen, car and daily life. Search, compare, and see today's price on the store.")
        self.write("guides/long.html", title="X" * 90, desc="short",
                   h1="Shiva paintings for your home",
                   lede="Four Lord Shiva canvas paintings we list from Amazon India, how to pick the right size and frame for your wall.")
        for i in range(3):
            self.write(f"p/B0TEST000{i}.html", title=f"Product {i} | Going Social Deals", desc="d" * 90, h1=f"Product {i}",
                       lede="x", robots='<meta name="robots" content="noindex, follow">')
        self.p = [mock.patch.object(gs, "DATA", self.tmp / "data"), mock.patch.object(gs, "ROOT", self.tmp),
                  mock.patch.object(gs, "env", lambda k, d="": {"AUTO_DEPLOY": "0"}.get(k, d))]
        for x in self.p:
            x.start()

    def tearDown(self):
        for x in self.p:
            x.stop()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def write(self, rel, title, desc, h1, lede, robots=""):
        f = self.site / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(PAGE.format(title=title, desc=desc, h1=h1, lede=lede, robots=robots))


class TestScoring(Sandbox):
    def test_parse_and_summary_min_mean_target_and_noindex_exempt(self):
        r = sa.parse_lh(lh_json(seo=0.92, failing=("meta-description",)))
        self.assertEqual(r["seo"], 92)
        self.assertEqual([f["id"] for f in r["seo_failing"]], ["meta-description"])
        self.assertEqual(r["lcp_ms"], 2100)
        noidx = sa.parse_lh(lh_json(seo=0.69, failing=("is-crawlable",)), noindex=True)
        self.assertEqual(noidx["seo_excl_crawlable"], 100)  # same weights without is-crawlable
        res = {"index.html": {**sa.parse_lh(lh_json(1.0)), "noindex": False},
               "guides/long.html": {**r, "noindex": False},
               "p/B0TEST0000.html": {**noidx, "noindex": True}}
        s = sa.score_summary(res, 95)
        self.assertEqual((s["seo_min"], s["seo_mean"]), (92, 96.0))
        self.assertFalse(s["target_met"])
        self.assertEqual(s["below_target"], ["guides/long.html"])
        self.assertIn("p/B0TEST0000.html", s["noindex_exempt"])

    def test_page_selection_rotates_products(self):
        cfg = dict(sa.DEFAULTS, product_sample=1)
        a = sa.select_pages(cfg, dt.date(2026, 11, 30), 1, self.site)
        b = sa.select_pages(cfg, dt.date(2026, 11, 30), 2, self.site)
        self.assertIn("index.html", a)
        self.assertNotEqual([x for x in a if x.startswith("p/")], [x for x in b if x.startswith("p/")])

    def test_retry_then_success_and_failure_isolation(self):
        calls = {"n": 0}

        def flaky(url, desktop=False, timeout=0):
            calls["n"] += 1
            if "guides" in url:
                raise RuntimeError("chrome crashed")
            if calls["n"] == 1:
                raise RuntimeError("transient")
            return lh_json()
        srv = mock.Mock(url=lambda rel: "http://x/" + rel)
        cfg = dict(sa.DEFAULTS, retries=1, desktop_pages=[])
        with mock.patch("time.sleep"):
            res = sa.audit_pages(["index.html", "guides/long.html"], srv, cfg, flaky, site=self.site)
        self.assertEqual(res["index.html"]["seo"], 100)
        self.assertIn("error", res["guides/long.html"])


class TestFixesAndLearning(Sandbox):
    def lh_res(self):
        return {"guides/long.html": {"seo": 92, "noindex": False, "seo_failing": [{"id": "meta-description"}]},
                "index.html": {"seo": 100, "noindex": False, "seo_failing": []}}

    def test_plan_derives_from_page_text_and_is_idempotent(self):
        issues = [{"source": "site_audit", "page": "guides/long.html", "check": "title", "detail": "90 chars", "severity": "medium"}]
        fixes, _ = sa.plan_fixes(self.lh_res(), issues, [], sa.load_lessons(), {"pages": {}}, sa.DEFAULTS,
                                 dt.date(2026, 11, 30), self.site)
        by = {f["field"]: f for f in fixes}
        self.assertEqual(by["title"]["value"], "Shiva paintings for your home | Going Social Deals")
        self.assertTrue(by["description"]["value"].startswith("Four Lord Shiva canvas"))
        self.assertLessEqual(len(by["title"]["value"]), 65)
        sa.apply_fixes(fixes, "2026-11-30T08:15:00")
        ov = gs.load_json(sa.P("overrides"), {})
        fixes2, _ = sa.plan_fixes(self.lh_res(), issues, [], sa.load_lessons(), ov, sa.DEFAULTS, dt.date(2026, 11, 30), self.site)
        self.assertEqual(fixes2, [])  # second run: nothing new to change

    def test_cooldown_and_failed_fix_memory(self):
        hist = [{"started": "2026-11-28T08:15:00", "changes_kept": [{"page": "guides/long.html", "field": "title"}]}]
        fixes, skipped = sa.plan_fixes(self.lh_res(), [], hist, sa.load_lessons(), {"pages": {}}, sa.DEFAULTS,
                                       dt.date(2026, 11, 30), self.site)
        self.assertEqual(fixes, [])
        self.assertIn("cooldown", skipped[0]["reason"])
        lessons = sa.load_lessons()
        fx, _ = sa.plan_fixes(self.lh_res(), [], [], lessons, {"pages": {}}, sa.DEFAULTS, dt.date(2026, 11, 30), self.site)
        lessons["failed_fixes"][fx[0]["fingerprint"]] = {"last": "2026-11-29T20:15:00", "reason": "SEO 92 -> 88"}
        fx2, sk2 = sa.plan_fixes(self.lh_res(), [], [], lessons, {"pages": {}}, sa.DEFAULTS, dt.date(2026, 11, 30), self.site)
        self.assertEqual(fx2, [])
        self.assertIn("failed before", sk2[0]["reason"])

    def test_regression_detection_and_targeted_revert(self):
        fx = {"page": "guides/long.html", "field": "description", "value": "new text " * 10, "fingerprint": "f"}
        other = {"page": "index.html", "field": "title", "value": "Home title | Going Social Deals", "fingerprint": "g"}
        prev = sa.apply_fixes([fx, other], "2026-11-30T08:15:00")
        bad = sa.regressions({"guides/long.html": {"seo": 92}, "index.html": {"seo": 100}},
                             {"guides/long.html": {"seo": 85}, "index.html": {"seo": 100}}, [fx, other])
        self.assertEqual([b[0]["page"] for b in bad], ["guides/long.html"])
        sa.revert_fix(fx, prev)
        ov = gs.load_json(sa.P("overrides"), {})
        self.assertNotIn("guides/long.html", ov["pages"])   # only the responsible change reverted
        self.assertIn("index.html", ov["pages"])

    def test_history_lessons_and_decline_note(self):
        prev = {"status": "ok", "started": "2026-11-30T08:15:00", "after_summary": {"seo_mean": 99},
                "after": {"guides/long.html": {"seo": 100}}, "changes_kept": [{"page": "guides/long.html"}]}
        rec = {"started": "2026-11-30T14:15:00", "after_summary": {"seo_mean": 96},
               "after": {"guides/long.html": {"seo": 92}}, "changes_kept": [], "_reverted": [], "issue_keys": ["thin-content"]}
        notes = sa.learn([prev], rec, sa.load_lessons(), sa.DEFAULTS)
        self.assertIn("correlation only", notes[0])
        self.assertIn("guides/long.html", notes[0])
        self.assertEqual(sa.load_lessons()["recurring"]["thin-content"], 1)
        sa.append_history({"started": "x", "status": "ok"})
        self.assertEqual(sa.load_history()[-1]["status"], "ok")


class TestRun(Sandbox):
    def fake_lh(self, url, desktop=False, timeout=0):
        return lh_json(0.92 if "guides" in url else 1.0, ("meta-description",) if "guides" in url else ())

    def run_once(self, **kw):
        srv = mock.MagicMock()
        srv.__enter__.return_value = mock.Mock(url=lambda rel: "http://x/" + rel)
        with mock.patch.object(sa, "Server", return_value=srv):
            return sa.run(run_no=1, now=dt.datetime(2026, 11, 30, 8, 15), lh=self.fake_lh, builder=lambda: True,
                          issues_fn=lambda: [], deployer=lambda c, d, n: {"gate": "PASS" if c else "n/a", "deploy": "skipped"},
                          notify=lambda t: None, **kw)

    def test_full_run_report_history_state_and_idempotent_second_run(self):
        rec = self.run_once()
        self.assertEqual(rec["status"], "ok")
        self.assertTrue((self.tmp / rec["report"]).exists())
        self.assertEqual([c["field"] for c in rec["changes_kept"]], ["description"])
        st = gs.load_json(sa.P("state"), {})
        self.assertEqual(st["status"], "ok")
        rec2 = self.run_once()
        self.assertEqual(rec2["changes_kept"], [])  # nothing changes twice
        self.assertEqual(len(sa.load_history()), 2)

    def test_build_failure_writes_failed_report_never_success(self):
        def boom():
            raise sa.BuildError("syntax error in build_site")
        srv = mock.MagicMock()
        with mock.patch.object(sa, "Server", return_value=srv):
            rec = sa.run(run_no=2, now=dt.datetime(2026, 11, 30, 14, 15), lh=self.fake_lh, builder=boom,
                         issues_fn=lambda: [], deployer=lambda *a: {}, notify=lambda t: None)
        self.assertEqual(rec["status"], "failed")
        txt = (self.tmp / rec["report"]).read_text()
        self.assertIn("**Status: FAILED**", txt)
        self.assertNotIn("Target 95+ on every indexable page: MET", txt)
        self.assertEqual(gs.load_json(sa.P("state"), {})["status"], "failed")

    def test_lock_prevents_overlap(self):
        (self.tmp / "data" / ".seo-agent.lock").write_text("123")
        rec = self.run_once()
        self.assertEqual(rec["status"], "failed")
        self.assertIn("in progress", rec["error"])

    def test_run3_writes_daily_summary(self):
        srv = mock.MagicMock()
        srv.__enter__.return_value = mock.Mock(url=lambda rel: "http://x/" + rel)
        with mock.patch.object(sa, "Server", return_value=srv):
            sa.run(run_no=3, now=dt.datetime(2026, 11, 30, 20, 15), lh=self.fake_lh, builder=lambda: True,
                   issues_fn=lambda: [], deployer=lambda *a: {}, notify=lambda t: None)
        s = (self.tmp / "reports" / "seo" / "2026-11-30" / "daily-summary.md").read_text()
        for q in ("Target 95+ maintained", "Best pages", "Worst pages", "learned today", "Tomorrow's priority", "missing runs: 1, 2"):
            self.assertIn(q, s)


class TestOverrides(unittest.TestCase):
    def test_apply_is_idempotent_and_adds_og(self):
        tmp = Path(tempfile.mkdtemp())
        try:
            (tmp / "a.html").write_text('<html><head><title>Old</title><meta name="description" content="old"></head>'
                                        '<body><img src="/img/p/X.svg"><img src="/k.png" alt="kept"></body></html>')
            ov = tmp / "ov.json"
            ov.write_text(json.dumps({"pages": {"a.html": {"title": "New & better", "description": "New desc"}},
                                      "img_alt": {"/img/p/X": "Kettle illustration", "/k.png": "never used"}}))
            self.assertEqual(set(so.apply(tmp, ov)), {"a.html"})
            t = (tmp / "a.html").read_text()
            self.assertIn("<title>New &amp; better</title>", t)
            self.assertIn('property="og:title" content="New &amp; better"', t)
            self.assertIn('alt="Kettle illustration"', t)
            self.assertIn('alt="kept"', t)  # existing alt never replaced
            self.assertEqual(so.apply(tmp, ov), {})  # second pass: no change
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


class TestAnalyticsTags(unittest.TestCase):
    def cfg(self, **env):
        return at.config(lambda k, d="": env.get(k, d))

    def test_config_rules_no_double_counting(self):
        self.assertIsNone(self.cfg())
        self.assertIsNone(self.cfg(GA4_MEASUREMENT_ID="nope"))
        c = self.cfg(GTM_CONTAINER_ID="GTM-W64LKZMV", GA4_MEASUREMENT_ID="G-W5QDSLC8MR", GA4_VIA="gtm")
        self.assertEqual((c["ga"], c["gtm"], c["via"], c["noscript"]), ("", "GTM-W64LKZMV", "gtm", True))
        c = self.cfg(GA4_MEASUREMENT_ID="G-W5QDSLC8MR")
        self.assertEqual((c["ga"], c["gtm"]), ("G-W5QDSLC8MR", ""))
        self.assertFalse(self.cfg(GTM_CONTAINER_ID="GTM-ABCD12", GTM_NOSCRIPT="0")["noscript"])

    def test_inject_consent_default_first_and_removal(self):
        tmp = Path(tempfile.mkdtemp())
        try:
            (tmp / "x.html").write_text('<html><head><meta charset="utf-8"><title>t</title></head><body><p>x</p></body></html>')
            c = self.cfg(GTM_CONTAINER_ID="GTM-W64LKZMV", GA4_VIA="gtm")
            self.assertEqual(at.inject(tmp, c), 1)
            at.inject(tmp, c)  # idempotent
            t = (tmp / "x.html").read_text()
            self.assertEqual(t.count("GTAG:START"), 1)
            head = t.split("</head>")[0]
            self.assertLess(head.index("charset"), head.index("gtag('consent','default'"))
            self.assertNotIn('src="https://www.googletagmanager.com', head)  # Google script only after Accept
            self.assertIn("ns.html?id=GTM-W64LKZMV", t)
            js = (tmp / "consent.js").read_text()
            self.assertIn("gtm.js?id=", js)
            self.assertIn('analytics_storage: "granted"', js)
            self.assertNotIn("ad_storage: \"granted\"", js)
            at.inject(tmp, None)
            t = (tmp / "x.html").read_text()
            self.assertNotIn("googletagmanager", t)
            self.assertFalse((tmp / "consent.js").exists())
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_track_js_google_bridge_after_consent_without_duplicates(self):
        js = (ROOT / "deals-site" / "track.js").read_text()
        self.assertIn('window.gsConsent !== "granted"', js)
        self.assertIn('window.gtag("event", gname, params)', js)  # GA4 standard name (GA_NAME map), sent once
        self.assertIn('event: "gs_" + gname', js)  # GTM copy can't double-count in GA4
        self.assertNotIn("query:", js)


class TestSchedule(unittest.TestCase):
    def test_plist_valid_and_times(self):
        f = ROOT / "ops" / "com.goingsocial.seo-agent.plist"
        if sys.platform == "darwin":
            self.assertEqual(subprocess.run(["plutil", "-lint", str(f)], capture_output=True).returncode, 0)
        d = plistlib.loads(f.read_bytes())
        self.assertEqual([(x["Hour"], x["Minute"]) for x in d["StartCalendarInterval"]], [(8, 15), (14, 15), (20, 15)])
        self.assertIn("scripts/seo_agent.py", d["ProgramArguments"])
        self.assertEqual(sa.slot_for(dt.datetime(2026, 1, 1, 8, 15)), 1)
        self.assertEqual(sa.slot_for(dt.datetime(2026, 1, 1, 14, 15)), 2)
        self.assertEqual(sa.slot_for(dt.datetime(2026, 1, 1, 20, 15)), 3)


if __name__ == "__main__":
    unittest.main()
