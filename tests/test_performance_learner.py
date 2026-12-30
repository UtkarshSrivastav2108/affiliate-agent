"""Learning loop: signals -> category weights / product boosts, and the agents that read them."""
import datetime as dt
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import performance_learner as pl  # noqa: E402

PRODUCTS = [{"asin": "B000000001", "title": "Agarbatti", "category": "Devotional"},
            {"asin": "B000000002", "title": "Kettle", "category": "Home & Kitchen"},
            {"asin": "B000000003", "title": "Car idol", "category": "Car Dashboard Idols"}]


class SearchConsoleTotals(unittest.TestCase):
    def test_newest_report_with_data_is_used(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(pl.gs, "DATA", Path(d)):
            (Path(d) / "seo").mkdir()
            self.assertIsNone(pl.gsc_totals())
            (Path(d) / "seo" / "gsc-2026-12-29.json").write_text(json.dumps(
                {"status": "ok", "analysis": {"totals": {"clicks": 2, "impressions": 157}}}))
            (Path(d) / "seo" / "gsc-2026-12-30.json").write_text(json.dumps({"status": "error"}))
            self.assertEqual(pl.gsc_totals(), {"file": "gsc-2026-12-29.json", "impressions": 157, "clicks": 2})


class Learn(unittest.TestCase):
    def test_views_and_clicks_become_weights_and_boosts(self):
        import gs_common as gs
        k1 = gs.product_key(PRODUCTS[0])
        yt = {"vid1": (500, "t", "2026-11-30"), "vid2": (10, "t", "2026-11-29")}
        hist = {f"{k1}|hv": {"video_id": "vid1"}, f"{gs.product_key(PRODUCTS[2])}|hv": {"video_id": "vid2"}}
        tg = [("B000000002", 5, "2026-11-30"), (None, 3, "2026-11-30")]
        res = pl.learn(PRODUCTS, yt, tg, {"/p/b000000002.html": 1, "/car.html": 1}, hist, previous={})
        w = res["category_weight"]
        self.assertGreater(w["devotional.html"], w["home-kitchen.html"])
        self.assertEqual(next(iter(w)), "devotional.html")
        self.assertEqual(res["product_boost"][k1], 3.0)
        self.assertEqual(res["winners"][0]["product"], k1)

    def test_smoothing_keeps_part_of_yesterday(self):
        res = pl.learn(PRODUCTS, {}, [], {}, {}, previous={"category_weight": {"car.html": 1.0}})
        self.assertEqual(res["category_weight"]["car.html"], 0.4)

    def test_topic_category(self):
        self.assertEqual(pl.topic_category("shiv-parivar-murti"), "devotional.html")
        self.assertEqual(pl.topic_category("electric kettle"), "home-kitchen.html")
        self.assertEqual(pl.topic_category("christmas-decor"), "home-decor.html")
        self.assertIsNone(pl.topic_category("xyz"))

    def test_parsers(self):
        self.assertEqual(pl.parse_count("1.2K"), 1200)
        self.assertEqual(pl.parse_count("48"), 48)
        feed = ('<feed><entry><yt:videoId>abc</yt:videoId><title>T &amp; U</title><published>2026-11-30T10:00:00+00:00'
                '</published><media:statistics views="512"/></entry></feed>')
        page = ('<div class="tgme_widget_message_wrap"><a href="https://www.amazon.in/dp/B0BGM5VH4S?tag=x">x</a>'
                '<span class="tgme_widget_message_views">3</span><time datetime="2026-11-30T03:40:39+00:00"></time></div>')
        with mock.patch.object(pl, "fetch", side_effect=[feed, page]):
            self.assertEqual(pl.youtube_views(), {"abc": (512, "T & U", "2026-11-30")})
            self.assertEqual(pl.telegram_views(), [("B0BGM5VH4S", 3, "2026-11-30")])

    def test_run_without_network_writes_file_and_report(self):
        tmp = Path(tempfile.mkdtemp())
        with mock.patch.object(pl, "OUT", tmp / "learning.json"), mock.patch.object(pl.gs, "ROOT", tmp):
            rec = pl.run(network=False, today=dt.date(2026, 12, 1))
        self.assertTrue((tmp / "learning.json").exists())
        self.assertTrue((tmp / "reports" / "seo" / "2026-12-01" / "learning.md").exists())
        self.assertIn("category_weight", rec)


class Consumers(unittest.TestCase):
    def test_pin_schedule_follows_weights_and_stays_fixed(self):
        import pin_plan
        tmp = Path(tempfile.mkdtemp()) / "sched.json"
        cats = pin_plan.category_targets(schedule=tmp, save=True, weights={"home-kitchen.html": 0.9})
        first = min(cats, key=lambda t: t["release"])
        self.assertEqual(first["key"], "cat-home-kitchen")
        again = pin_plan.category_targets(schedule=tmp, save=True, weights={"car.html": 0.9})
        self.assertEqual({t["key"]: t["release"] for t in cats}, {t["key"]: t["release"] for t in again})

    def test_video_ranking_uses_learned_boost(self):
        import video_pipeline as vp
        import gs_common as gs
        # Home & Kitchen starts 2 points behind devotional (AUDIENCE); a winning kettle (boost 3) moves it to the top
        learning = {"product_boost": {gs.product_key(PRODUCTS[1]): 3.0}, "category_weight": {"home-kitchen.html": 0.5}}
        with mock.patch.object(pl, "load", return_value=learning), \
                mock.patch.object(vp.vs, "facts", return_value={"noun_en": "x"}), \
                mock.patch.object(vp.gs, "eligible_products", side_effect=lambda ps: (ps, [])):
            ranked, _ = vp.select(PRODUCTS, events=[], today=dt.date(2026, 12, 1), history=mock.Mock(items={}))
        self.assertEqual(ranked[0]["asin"], "B000000002")


if __name__ == "__main__":
    unittest.main()
