"""Final growth system: central Telegram cap, Shorts pause, /ig.html, GA4 Data API client, private data bundle."""
import datetime as dt
import json
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import gs_common as gs  # noqa: E402
import telegram_cap as tc  # noqa: E402
import ga4_report as ga4  # noqa: E402

DAY = dt.date(2026, 12, 1)


def env(vals):
    return lambda k, d="": vals.get(k, d)


class TestTelegramCap(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.path = self.tmp / "telegram-daily.json"

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_cap_shared_across_products_coupons_and_promo(self):
        e = env({"TELEGRAM_DAILY_CAP": "5"})
        for i in range(3):
            tc.claim("product", f"p{i}", DAY, self.path, e)
        tc.claim("coupon", "c1", DAY, self.path, e)
        tc.claim("promo", "d1", DAY, self.path, e)
        with self.assertRaises(tc.CapReached):
            tc.claim("product", "p9", DAY, self.path, e)
        self.assertEqual(tc.remaining(DAY, self.path, e), 0)
        self.assertEqual(tc.kinds_today(DAY, self.path), {"product": 3, "coupon": 1, "promo": 1})
        self.assertEqual(tc.remaining(DAY + dt.timedelta(days=1), self.path, e), 5)   # new day

    def test_failed_send_gives_the_slot_back(self):
        e = env({"TELEGRAM_DAILY_CAP": "1"})
        tc.claim("product", "p1", DAY, self.path, e)
        tc.release("product", "p1", DAY, self.path)
        tc.claim("product", "p2", DAY, self.path, e)
        self.assertEqual(tc.count(DAY, self.path), 1)

    def test_guarded_send_releases_on_api_error(self):
        import telegram_post as tp
        with mock.patch.object(tc, "ledger_path", lambda: self.path), mock.patch.object(gs, "env", env({"TELEGRAM_DAILY_CAP": "2"})), \
                mock.patch.object(tp, "send", side_effect=OSError("network")):
            with self.assertRaises(OSError):
                tp.guarded_send("t", "@c", "hi", kind="product", key_="p1", today=DAY)
        self.assertEqual(tc.count(DAY, self.path), 0)
        with mock.patch.object(tc, "ledger_path", lambda: self.path), mock.patch.object(gs, "env", env({"TELEGRAM_DAILY_CAP": "1"})), \
                mock.patch.object(tp, "send", return_value={"ok": True, "result": {"message_id": 1}}):
            tp.guarded_send("t", "@c", "hi", kind="product", key_="p1", today=DAY)
            with self.assertRaises(tc.CapReached):
                tp.guarded_send("t", "@c", "hi2", kind="coupon", key_="c1", today=DAY)

    def test_workflow_posts_one_product_per_run(self):
        wf = (ROOT / ".github" / "workflows" / "telegram.yml").read_text()
        self.assertIn("telegram_post.py --count 1", wf)
        self.assertLess(wf.index("coupon_distribute.py telegram"), wf.index("telegram_post.py --count 1"))


class TestShortsPause(unittest.TestCase):
    def test_paused_by_config_and_env_override(self):
        with mock.patch.object(gs, "automation", lambda k, d=None: True if k == "shorts_paused" else d):
            self.assertTrue(gs.shorts_paused(env({})))
            self.assertFalse(gs.shorts_paused(env({"SHORTS_PAUSED": "0"})))
        self.assertTrue(json.loads((ROOT / "data" / "automation.json").read_text())["shorts_paused"])

    def test_paused_script_renders_and_uploads_nothing(self):
        import auto_video_shorts as v
        with mock.patch.object(gs, "shorts_paused", lambda env_fn=None: True), \
                mock.patch.object(v, "ffmpeg_path", side_effect=AssertionError("must not render")), \
                mock.patch.object(v, "yt_upload", side_effect=AssertionError("must not upload")):
            self.assertEqual(v.main(["--mode", "branded", "--limit", "1", "--upload"]), 0)


class TestIgPage(unittest.TestCase):
    def test_sections_use_devotional_products_once_and_instagram_tag(self):
        import build_site as bs
        prods = [{"asin": "B0SHIVA001", "title": "Lord Shiva Canvas Painting", "category": "Shiva Paintings", "blurb": "x"},
                 {"asin": "B0IDOL0001", "title": "Ganesha Car Dashboard Idol", "category": "Car Dashboard Idols", "blurb": "x"},
                 {"asin": "B0POOJA001", "title": "Agarbatti Incense Sticks for Pooja", "category": "Devotional", "blurb": "x"},
                 {"asin": "B0KETTLE01", "title": "Electric Kettle 1.5 L", "category": "Home & Kitchen", "blurb": "x"}]
        with mock.patch.object(bs, "image_for", lambda p: {"image_url": "/img/p/x.svg", "kind": "tile", "fallbacks": []}):
            secs = bs.ig_sections(prods)
            keys = [p["asin"] for _, _, items in secs for p in items]
            self.assertEqual(sorted(keys), ["B0IDOL0001", "B0POOJA001", "B0SHIVA001"])   # kettle excluded
            self.assertEqual(len(keys), len(set(keys)))
            with mock.patch.object(gs, "amazon_tag", lambda ch=None: "goingsocialig-21" if ch == "instagram" else "web-21"):
                html = bs.ig_page(prods, {"cats": [], "collections": [], "total": 0})
        self.assertIn("tag=goingsocialig-21", html)
        self.assertNotIn("tag=web-21", html)
        self.assertIn('content="noindex, follow', html)
        self.assertIn('data-ig-landing="1"', html)
        self.assertIn("As an Amazon Associate", html)
        self.assertIn('data-ig-cat="shiva"', html)
        self.assertNotIn("formless.realm_", html)   # old handle; the live account is @bholenath.ki.katha

    def test_bio_page_shows_only_live_products_and_has_no_bars(self):
        import build_site as bs
        import ig_landing
        prods = json.loads((ROOT / "data" / "products.json").read_text())
        live = {str(p.get("asin")) for p in prods}
        html = bs.ig_page(prods)
        for asin in re.findall(r"/dp/([A-Z0-9]{10})", html):
            self.assertIn(asin, live)
        gone = ig_landing.REEL[0][0]
        self.assertNotIn(gone, bs.ig_page([p for p in prods if p.get("asin") != gone]))
        self.assertNotIn("₹", html)
        self.assertNotIn("cta.js", bs.snippet_for("ig.html", ""))
        buttons = re.findall(r'<a class="it" href="([^"]+)".*?<span class="go">(\w+) पर देखें', html)
        self.assertGreater(len(buttons), 10)
        for url, store in buttons:   # a button names the store it really opens (30 Dec 2026: two said Amazon but went to Wishlink)
            self.assertIn({"Amazon": "https://www.amazon.in/", "Wishlink": "wishlink.com/"}.get(store, "https://"), url)

    def test_reel_products_come_first_then_app_then_the_rest(self):
        import build_site as bs
        import ig_landing
        html = bs.ig_page(json.loads((ROOT / "data" / "products.json").read_text()))
        ids = re.findall(r'<li id="p-([A-Z0-9]{10})">', html)
        want = [a for a, _, _ in ig_landing.REEL + ig_landing.TOP]
        self.assertEqual(ids[:len(want)], want)
        self.assertEqual(len(ids), len(set(ids)))
        for a in ("B0DPVCGGXJ", "B0FN6BPW8J", "B07LF3PQYF"):   # two room heaters and a Buddha: not for this page
            self.assertNotIn(a, ids)
        self.assertEqual(html[:html.index('id="free"')].count('<li id="p-'), ig_landing.BEFORE_APP)
        self.assertIn("#ad · affiliate link", html[html.index('id="reel"'):html.index('id="free"')])

    def test_every_product_has_its_own_anchor_and_the_app_is_separate(self):
        import build_site as bs
        html = bs.ig_page(json.loads((ROOT / "data" / "products.json").read_text()))
        self.assertEqual(html.count('<li id="p-'), html.count('<a class="it"'))
        for a, b in re.findall(r'<li id="p-([A-Z0-9]{10})"><a class="it" href="https://www\.amazon\.in/dp/([A-Z0-9]{10})', html):
            self.assertEqual(a, b)
        self.assertEqual(html.count("play.google.com"), 1)
        self.assertIn("referrer=utm_source%3Dinstagram%26utm_medium%3Dbio%26utm_campaign%3Dshivoham_ig", html)

    def test_instagram_tag_configured(self):
        self.assertEqual(json.loads((ROOT / "data" / "tracking-ids.json").read_text()).get("instagram"), "goingsocialig-21")


class TestGa4(unittest.TestCase):
    def test_not_connected_message(self):
        with self.assertRaises(ga4.NotConnected) as cm:
            ga4.access_token(env=env({"YT_CLIENT_ID": "x", "YT_CLIENT_SECRET": "y"}))
        self.assertIn("ga4_oauth_setup.py", str(cm.exception))

    def test_run_report_request_and_parsing(self):
        calls = []
        def http(method, url, headers=None, body=None, timeout=None):
            calls.append((method, url, json.loads(body) if body else None))
            return {"rows": [{"dimensionValues": [{"value": "instagram"}, {"value": "social"}, {"value": "Organic Social"}],
                              "metricValues": [{"value": "12"}, {"value": "10"}, {"value": "30"}]}]}
        rows = ga4.run_report("tok", "2026-11-23", "2026-11-29", ["sessionSource", "sessionMedium", "sessionDefaultChannelGroup"],
                              ["sessions", "activeUsers", "screenPageViews"], http=http, env=env({"GA4_PROPERTY_ID": "566100170"}))
        self.assertEqual(calls[0][1], "https://analyticsdata.googleapis.com/v1beta/properties/566100170:runReport")
        self.assertEqual(calls[0][2]["dateRanges"], [{"startDate": "2026-11-23", "endDate": "2026-11-29"}])
        self.assertEqual(rows[0]["sessions"], 12)

    def test_channel_mapping(self):
        self.assertEqual(ga4.channel_of("instagram", "social"), "Instagram")
        self.assertEqual(ga4.channel_of("t.me", "referral"), "Telegram")
        self.assertEqual(ga4.channel_of("google", "organic"), "Google organic")
        self.assertEqual(ga4.channel_of("(direct)", "(none)"), "Direct")
        self.assertEqual(ga4.channel_of("example.com", "referral"), "Other referral")

    def test_week_windows(self):
        (s, e), (ps, pe) = ga4.last_two_weeks(dt.date(2026, 12, 8))
        self.assertEqual((str(s), str(e), str(ps), str(pe)), ("2026-12-01", "2026-12-07", "2026-11-24", "2026-11-30"))


@unittest.skipUnless(gs.tool_path("node"), "node not installed")
class TestPrivateBundle(unittest.TestCase):
    def test_roundtrip_and_wrong_key(self):
        import private_store as ps
        tmp = Path(tempfile.mkdtemp())
        try:
            with mock.patch.object(gs, "DATA", tmp):
                (tmp / "private").mkdir()
                (tmp / "private" / "earnings-log.csv").write_text("month,commission\n2026-12,123\n")
                self.assertIn("1 file(s) encrypted", ps.sync(env({"PRIVATE_DATA_KEY": "a-long-secret-key"})))
                self.assertNotIn("123", (tmp / "secure" / "private-bundle.enc").read_text())
                (tmp / "private" / "earnings-log.csv").unlink()
                self.assertIn("could not decrypt", ps.restore(env({"PRIVATE_DATA_KEY": "wrong-key-123456"})))
                self.assertIn("1 file(s) restored", ps.restore(env({"PRIVATE_DATA_KEY": "a-long-secret-key"})))
                self.assertIn("123", (tmp / "private" / "earnings-log.csv").read_text())
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_revenue_paths_are_private_and_gitignored(self):
        self.assertEqual(gs.private_path("x").parent.name, "private")
        gi = (ROOT / ".gitignore").read_text()
        for pat in ("data/private/", "reports/private/", "data/revenue/imports/"):
            self.assertIn(pat, gi)
