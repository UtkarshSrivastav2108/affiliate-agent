"""Tests for trending discovery, the daily pool and pool-aware Telegram selection. No network, no agent."""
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
import discover_trending as dtg  # noqa: E402
import daily_pool  # noqa: E402
import telegram_post  # noqa: E402

TAG = "formlessrealm-21"
env = lambda vals: (lambda k, d="": vals.get(k, d))


def prod(asin, cat="Home Decor", **kw):
    p = {"asin": asin, "title": f"Product {asin}", "category": cat, "blurb": "x", "store": "amazon",
         "_stars": 4.3, "_available": True}
    p.update(kw)
    return p


class Temp(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        (self.tmp / "data" / "candidates").mkdir(parents=True)
        self.p = [mock.patch.object(gs, "DATA", self.tmp / "data"), mock.patch.object(gs, "ROOT", self.tmp),
                  mock.patch.object(gs, "LOGS", self.tmp / "logs"), mock.patch.object(gs, "env", env({"AMAZON_TRACKING_ID": TAG}))]
        for x in self.p:
            x.start()

    def tearDown(self):
        for x in self.p:
            x.stop()
        shutil.rmtree(self.tmp, ignore_errors=True)


class TestAgentOutput(Temp):
    def test_parse_validates_and_dedupes(self):
        text = """noise BEGIN_JSON [
          {"asin":"B0AAAAAAA1","title":"Good","category":"Home Decor","trend":{"source":"bestseller","detail":"#3","evidence_url":"https://www.amazon.in/gp/bestsellers"}},
          {"asin":"B0AAAAAAA1","title":"Dup","category":"Home Decor"},
          {"asin":"bad","title":"Bad asin","category":"Home Decor"},
          {"asin":"B0EXCLUDED","title":"Known","category":"Home Decor"},
          {"asin":"B0AAAAAAA2","title":"","category":"Home Decor"},
          {"asin":"b0aaaaaaa3","title":"Lowercase ok","category":"Beauty"}
        ] END_JSON"""
        out, err = dtg.parse_agent_output(text, {"B0EXCLUDED"}, 50)
        self.assertIsNone(err)
        self.assertEqual([p["asin"] for p in out], ["B0AAAAAAA1", "B0AAAAAAA3"])
        self.assertEqual(out[0]["trend"]["source"], "bestseller")
        self.assertEqual(out[1]["trend"]["source"], "")  # no signal recorded -> no trend claimed

    def test_no_json_is_an_error(self):
        out, err = dtg.parse_agent_output("I could not find anything", set(), 50)
        self.assertEqual(out, [])
        self.assertIn("no JSON", err)

    def test_preflight_rejects_extra_tools(self):
        ok, tools = dtg.preflight(run=lambda p, t: (0, "TOOL: WebSearch\nTOOL: WebFetch"))
        self.assertTrue(ok)
        ok, tools = dtg.preflight(run=lambda p, t: (0, "TOOL: WebSearch\nTOOL: Read"))
        self.assertFalse(ok)
        ok, tools = dtg.preflight(run=lambda p, t: (1, "Not logged in"))
        self.assertFalse(ok)

    def test_isolation_flags(self):
        flags = " ".join(dtg.ISOLATION)
        for f in ('--tools WebSearch,WebFetch', '--allowedTools WebSearch,WebFetch', "--strict-mcp-config",
                  '--setting-sources', "--no-session-persistence", "Read,Write,Edit,Bash"):
            self.assertIn(f, flags)

    def test_safe_env_drops_credentials(self):
        with mock.patch.dict("os.environ", {"TELEGRAM_BOT_TOKEN": "x", "MY_API_KEY": "y", "HOME": "/h", "LANG": "en"}, clear=True):
            e = dtg._safe_env()
        self.assertNotIn("TELEGRAM_BOT_TOKEN", e)
        self.assertNotIn("MY_API_KEY", e)
        self.assertEqual(e["HOME"], "/h")

    def test_main_queues_new_candidates_first(self):
        gs.save_json(gs.DATA / "candidates" / "to-verify.json", [{"asin": "B0OLD00001", "title": "old", "category": "Home Decor"}])
        gs.save_json(gs.DATA / "products.json", [prod("B0HAVE0001")])
        (gs.ROOT / "agents").mkdir()
        (gs.ROOT / "agents" / "trending-discovery.md").write_text("prompt")
        fake = lambda prompt: ('BEGIN_JSON [{"asin":"B0NEW00001","title":"New","category":"Beauty",'
                               '"trend":{"source":"season","detail":"winter"}},'
                               '{"asin":"B0HAVE0001","title":"Have","category":"Home Decor"}] END_JSON')
        self.assertEqual(dtg.main([], agent=fake, trends=lambda: [{"topic": "x", "traffic": "100+"}]), 0)
        q = gs.load_json(gs.DATA / "candidates" / "to-verify.json", [])
        self.assertEqual([x["asin"] for x in q], ["B0NEW00001", "B0OLD00001"])

    def test_switch_off_skips_agent(self):
        called = []
        with mock.patch.object(dtg, "run_agent", side_effect=lambda p: called.append(p)):
            self.assertEqual(dtg.main(["--no-agent"], trends=lambda: []), 0)
        self.assertEqual(called, [])


class TestPool(Temp):
    def test_balance_cooldown_and_scores(self):
        today = dt.date(2026, 11, 29)
        products = [prod(f"B0DECOR{i:03d}", "Home Decor") for i in range(8)] + \
                   [prod(f"B0SHIVA{i:03d}", "Shiva Paintings") for i in range(3)] + \
                   [prod("B0TREND0001", "Beauty", trend={"source": "bestseller"}, discovered_at="2026-11-29T08:30")]
        pool = daily_pool.build(products, today, {"B0SHIVA000"}, {}, size=10)
        cats = [r["category"] for r in pool]
        self.assertLessEqual(cats.count("Home Decor"), daily_pool.PER_CATEGORY)
        self.assertNotIn("B0SHIVA000", [r["key"] for r in pool])  # cooldown
        trend = next(r for r in pool if r["key"] == "B0TREND0001")
        self.assertEqual(trend["kind"], "trending")
        self.assertEqual(trend["deal_score"], 0)  # trending is not a deal without verified prices
        self.assertGreater(trend["trend_score"], 0)

    def test_trend_score_decays(self):
        p = prod("B0X", trend={"source": "bestseller"}, discovered_at="2026-11-20")
        self.assertEqual(daily_pool.trend_score(p, dt.date(2026, 11, 29)), 0)


class TestTelegramPool(unittest.TestCase):
    def test_new_first_then_14_day_reposts(self):
        tmp = Path(tempfile.mkdtemp())
        try:
            (tmp / "data" / "pool").mkdir(parents=True)
            today = dt.date(2026, 12, 20)
            (tmp / "data" / "pool" / f"{today}.json").write_text(json.dumps({"items": [
                {"key": "B0RECENT01"}, {"key": "B0OLDPOST1"}, {"key": "B0NEVER001"}, {"key": "B0GONE0001"}]}))
            products = [prod("B0RECENT01"), prod("B0OLDPOST1"), prod("B0NEVER001")]
            history = ["B0RECENT01", "B0OLDPOST1"]
            times = {"B0RECENT01": {"at": "2026-12-18T08:00"}, "B0OLDPOST1": {"at": "2026-11-29T08:00"}}
            with mock.patch.object(telegram_post, "ROOT", tmp):
                q = telegram_post.pool_queue(products, history, times, 5, today=today)
            self.assertEqual([p["asin"] for p in q], ["B0NEVER001", "B0OLDPOST1"])
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_scheduled_post_respects_auto_commit(self):
        sh = (ROOT / "scripts" / "run_scheduled_post.sh").read_text()
        self.assertIn('if [ "$AUTO_COMMIT" != "1" ]', sh)


if __name__ == "__main__":
    unittest.main()


class TestDiscoveryOutcomes(Temp):
    """Auth missing/failed, invalid JSON, empty list, timeouts: clear status, nothing queued, no false success."""
    def setUp(self):
        super().setUp()
        (gs.ROOT / "agents").mkdir()
        (gs.ROOT / "agents" / "trending-discovery.md").write_text("prompt")
        gs.save_json(gs.DATA / "candidates" / "to-verify.json", [])

    def status(self):
        import datetime as _dt
        return gs.load_json(gs.DATA / "trends" / f"{_dt.date.today()}-status.json", {})

    def run_main(self, agent):
        return dtg.main([], agent=agent, trends=lambda: [])

    def test_cloud_without_token_is_auth_missing(self):
        with mock.patch.dict("os.environ", {"GS_CLOUD": "1"}, clear=False), \
                mock.patch.object(gs, "env", env({"ENABLE_TRENDING": "1"})):
            import os
            os.environ.pop("CLAUDE_CODE_OAUTH_TOKEN", None)
            with mock.patch.object(dtg, "_claude", side_effect=AssertionError("agent must not run")):
                self.assertEqual(dtg.main([], trends=lambda: []), dtg.EXIT_AUTH)
        self.assertEqual(self.status()["status"], "auth_missing")
        self.assertEqual(gs.load_json(gs.DATA / "candidates" / "to-verify.json", []), [])

    def test_auth_failure_reported(self):
        def bad(prompt):
            raise dtg.AgentAuthError("Invalid API key · Please run /login")
        self.assertEqual(self.run_main(bad), dtg.EXIT_AUTH)
        self.assertEqual(self.status()["status"], "auth_failed")

    def test_preflight_detects_login_problem(self):
        info = {}
        ok, _ = dtg.preflight(lambda prompt, timeout: (1, "Invalid API key · Please run /login"), info)
        self.assertFalse(ok)
        self.assertIn("login", info["auth"])
        with mock.patch.object(dtg, "_claude", return_value=(1, "Invalid API key · Please run /login")):
            with self.assertRaises(dtg.AgentAuthError):
                dtg.run_agent("x")

    def test_invalid_json_is_unusable(self):
        self.assertEqual(self.run_main(lambda p: "BEGIN_JSON [{oops] END_JSON"), dtg.EXIT_UNUSABLE)
        self.assertEqual(self.status()["status"], "unusable")

    def test_empty_list_is_no_candidates_not_success(self):
        self.assertEqual(self.run_main(lambda p: "BEGIN_JSON [] END_JSON"), dtg.EXIT_OK)
        st = self.status()
        self.assertEqual((st["status"], st["queued"]), ("no_candidates", 0))

    def test_agent_error_and_timeout(self):
        def boom(prompt):
            raise dtg.AgentError("agent timed out after 1500s")
        self.assertEqual(self.run_main(boom), dtg.EXIT_ERROR)
        self.assertEqual(self.status()["status"], "error")
        import subprocess as sp
        with mock.patch.object(dtg, "preflight", return_value=(True, ["WebFetch", "WebSearch"])), \
                mock.patch.object(dtg, "_claude", side_effect=sp.TimeoutExpired("claude", 1)):
            with self.assertRaises(dtg.AgentError):
                dtg.run_agent("x", timeout=1)

    def test_valid_response_queues_for_manual_review(self):
        ok = 'BEGIN_JSON [{"asin":"B0VALID001","title":"Lamp","category":"Home Decor"},{"asin":"bad","title":"x","category":"y"}] END_JSON'
        self.assertEqual(self.run_main(lambda p: ok), dtg.EXIT_OK)
        self.assertEqual([p["asin"] for p in gs.load_json(gs.DATA / "candidates" / "to-verify.json", [])], ["B0VALID001"])
        self.assertEqual(self.status()["status"], "ok")


class TestNoAmazonScraping(Temp):
    def test_verify_asins_refuses_by_default_and_in_cloud(self):
        import verify_asins
        src = self.tmp / "in.json"
        src.write_text('[{"asin":"B0TEST0001","title":"t"}]')
        with mock.patch("urllib.request.urlopen", side_effect=AssertionError("must not fetch Amazon")):
            for envs in ({}, {"GS_CLOUD": "1", "AMAZON_PAGE_CHECKS": "manual-local"}):
                with mock.patch.dict("os.environ", envs, clear=False):
                    import os
                    if not envs:
                        os.environ.pop("AMAZON_PAGE_CHECKS", None)
                    self.assertEqual(verify_asins.main(str(src), str(self.tmp / "out.json")), 0)
        self.assertFalse((self.tmp / "out.json").exists())

    def test_daily_verify_step_never_fetches(self):
        import daily_run
        gs.save_json(gs.DATA / "candidates" / "to-verify.json", [{"asin": "B0TEST0001"}])
        with mock.patch.object(daily_run, "DATA", gs.DATA), mock.patch.object(daily_run, "run", side_effect=AssertionError("no subprocess")):
            msg = daily_run.step_verify({}, {})
        self.assertIn("disabled", msg)
        self.assertIn("1 candidates await manual review", msg)


class TestMergeAndReview(Temp):
    def test_merge_rejects_invalid_duplicates_and_rejected_files(self):
        import daily_run
        gs.save_json(gs.DATA / "products.json", [prod("B0HAVE0001")])
        gs.save_json(gs.DATA / "candidates" / "verified-manual-2026-12-01.json", [
            prod("B0GOOD0001"), prod("B0HAVE0001"), {"asin": "B0NOTITLE1", "category": "x", "_stars": 4.5},
            {"asin": "bad", "title": "t", "category": "c", "_stars": 4.5}, prod("B0LOW00001", _stars=3.0)])
        gs.save_json(gs.DATA / "candidates" / "verified-manual-2026-12-01-rejected.json", [prod("B0REJ00001")])
        with mock.patch.object(daily_run, "DATA", gs.DATA):
            ctx = {}
            msg = daily_run.step_merge({}, ctx)
        self.assertEqual([p["asin"] for p in gs.load_json(gs.DATA / "products.json", [])], ["B0HAVE0001", "B0GOOD0001"])
        self.assertIn("added 1, rejected 4", msg)
        self.assertTrue(any("invalid data" in r for r in ctx["rejections"]))

    def test_trending_step_reports_auth_failure_as_error(self):
        import daily_run
        fake = mock.Mock(returncode=2, stdout="[trending] AUTH_FAILED: Claude login failed: Please run /login\n", stderr="")
        with mock.patch.object(daily_run, "env", lambda k, d="": {"ENABLE_TRENDING": "1"}.get(k, d)), \
                mock.patch.object(daily_run, "agent_login_missing", lambda: False), \
                mock.patch.object(daily_run, "LOG", self.tmp / "log.txt"), \
                mock.patch("subprocess.run", return_value=fake):
            with self.assertRaisesRegex(RuntimeError, "authentication"):
                daily_run.step_trending({}, {})
        fake0 = mock.Mock(returncode=0, stdout="[trending] NO_CANDIDATES: agent listed 5 products, 0 new\n", stderr="")
        with mock.patch.object(daily_run, "env", lambda k, d="": {"ENABLE_TRENDING": "1"}.get(k, d)), \
                mock.patch.object(daily_run, "agent_login_missing", lambda: False), \
                mock.patch.object(daily_run, "LOG", self.tmp / "log.txt"), \
                mock.patch("subprocess.run", return_value=fake0):
            self.assertIn("NO_CANDIDATES", daily_run.step_trending({}, {}))

    def test_manual_review_approve_reject_and_audio_guard(self):
        import candidate_review as cr
        gs.save_json(gs.DATA / "candidates" / "to-verify.json", [
            {"asin": "B0LAMP0001", "title": "Lamp", "category": "Home Decor"},
            {"asin": "B0BUDS0001", "title": "TWS Earbuds", "category": "Electronics"},
            {"asin": "B0JUNK0001", "title": "Junk", "category": "Home Decor"}])
        self.assertEqual(cr.cmd_approve("B0LAMP0001", 4.2, "2026-12-01"), 0)
        self.assertEqual(cr.cmd_approve("B0BUDS0001", 4.5, "2026-12-01"), 2)   # audio refused
        self.assertEqual(cr.cmd_approve("B0JUNK0001", 3.0, "2026-12-01"), 2)   # below 3.5: must reject
        self.assertEqual(cr.cmd_reject("B0JUNK0001", "low quality", "2026-12-01"), 0)
        ok = gs.load_json(gs.DATA / "candidates" / "verified-manual-2026-12-01.json", [])
        self.assertEqual([(p["asin"], p["_stars"], p["_verified_by"][:5]) for p in ok], [("B0LAMP0001", 4.2, "owner")])
        rej = {p["asin"] for p in gs.load_json(gs.DATA / "candidates" / "verified-manual-2026-12-01-rejected.json", [])}
        self.assertEqual(rej, {"B0BUDS0001", "B0JUNK0001"})
        self.assertEqual(gs.load_json(gs.DATA / "candidates" / "to-verify.json", []), [])
