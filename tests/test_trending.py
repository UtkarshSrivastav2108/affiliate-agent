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
