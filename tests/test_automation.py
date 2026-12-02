"""Tests for Going Social automation. No real network calls: every external API is mocked.
Run: python3 -m unittest discover -s tests -v
"""
import datetime as dt
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import gs_common as gs  # noqa: E402
import auto_pinterest  # noqa: E402
import auto_syndicate  # noqa: E402
import auto_video_shorts  # noqa: E402
import cuelinks_sync  # noqa: E402
import price_drop_watcher as pw  # noqa: E402

TAG = "formlessrealm-21"


def fake_env(values):
    return lambda key, default="": values.get(key, default)


def product(**kw):
    p = {"asin": "B0TEST0001", "title": "Brass Trishul Stand", "category": "Devotional",
         "blurb": "A brass trishul on a stand.", "store": "amazon", "_stars": 4.4, "_available": True}
    p.update(kw)
    return p


class TempData(unittest.TestCase):
    """Redirect all data/ writes to a temp dir."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.patches = [mock.patch.object(gs, "DATA", self.tmp), mock.patch.object(gs, "LOGS", self.tmp / "logs"),
                        mock.patch.object(pw, "HISTORY", self.tmp / "price-history.json"),
                        mock.patch.object(pw, "DROPS", self.tmp / "price-drops.json"),
                        mock.patch.object(auto_syndicate, "QUEUE", self.tmp / "syndication-queue.json")]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()
        shutil.rmtree(self.tmp, ignore_errors=True)


class TestEligibility(TempData):
    def test_invalid_and_duplicate_records(self):
        with mock.patch.object(gs, "env", fake_env({"AMAZON_TRACKING_ID": TAG})):
            ok, rej = gs.eligible_products([
                product(), product(),                               # duplicate
                product(asin="B0TEST0002", title=""),               # missing title
                product(asin="B0TEST0003", _stars=3.1),             # low rating
                product(asin="B0TEST0004", _available=False),       # unavailable
                product(asin="B0TEST0005", category="Electronics", _commission_note="0% (Amazon: earphones under ₹3,000)"),
            ])
        self.assertEqual(len(ok), 1)
        reasons = [r for _, r in rej]
        self.assertIn("duplicate", reasons)
        self.assertIn("missing title/category", reasons)
        self.assertTrue(any("rating" in r for r in reasons))
        self.assertIn("unavailable", reasons)
        self.assertTrue(any("0%" in r for r in reasons))

    def test_missing_image_and_invalid_price(self):
        with mock.patch.object(gs, "env", fake_env({"AMAZON_TRACKING_ID": TAG})):
            ok, rej = gs.eligible_products([
                product(),                                                     # no image
                product(asin="B0TEST0006", image_url="https://x/y.jpg", image_source="scraped"),
                product(asin="B0TEST0007", image_url="https://x/y.jpg", image_source="pa-api", price_inr=0, price_source="pa-api"),
                product(asin="B0TEST0008", image_url="https://x/y.jpg", image_source="pa-api", price_inr=499, price_source="page"),
                product(asin="B0TEST0009", image_url="https://x/y.jpg", image_source="pa-api", price_inr=499, price_source="pa-api"),
            ], need_image=True, need_price=True)
        self.assertEqual([p["asin"] for p in ok], ["B0TEST0009"])
        self.assertEqual(sum("licensed image" in r for _, r in rej), 2)
        self.assertEqual(sum("verified price" in r for _, r in rej), 2)

    def test_affiliate_link_validation(self):
        with mock.patch.object(gs, "env", fake_env({"AMAZON_TRACKING_ID": TAG})):
            self.assertTrue(gs.is_our_link(f"https://www.amazon.in/dp/B0X?tag={TAG}"))
            self.assertFalse(gs.is_our_link("https://www.amazon.in/dp/B0X?tag=someoneelse-21"))
            self.assertFalse(gs.is_our_link("https://www.amazon.in/dp/B0X"))
            self.assertTrue(gs.is_our_link("https://fktr.in/g9nmrhb"))
            self.assertFalse(gs.is_our_link("https://www.flipkart.com/"))


class TestHttpRetries(unittest.TestCase):
    def test_rate_limit_then_success(self):
        calls = {"n": 0}

        def opener(req, timeout=30):
            calls["n"] += 1
            if calls["n"] < 3:
                raise urllib.error.HTTPError(req.full_url, 429, "Too Many", {"Retry-After": "1"}, io.BytesIO(b"slow down"))
            return io.BytesIO(b'{"ok": true}')

        sleeps = []
        res = gs.http_json("GET", "https://api.example/x", opener=opener, sleep=sleeps.append)
        self.assertEqual(res, {"ok": True})
        self.assertEqual(calls["n"], 3)
        self.assertEqual(len(sleeps), 2)

    def test_client_error_not_retried(self):
        def opener(req, timeout=30):
            raise urllib.error.HTTPError(req.full_url, 403, "Forbidden", {}, io.BytesIO(b"no"))
        with self.assertRaises(gs.HttpError) as cm:
            gs.http_json("POST", "https://api.example/x", body={"a": 1}, opener=opener, sleep=lambda s: None)
        self.assertEqual(cm.exception.status, 403)


class TestPinterest(TempData):
    def setUp(self):
        super().setUp()
        gs.save_json(self.tmp / "products.json", [product(), product(asin="B0TEST0002", title="Shiva Canvas", category="Shiva Paintings")])

    def test_missing_credentials_runs_dry(self):
        with mock.patch.object(gs, "env", fake_env({"AMAZON_TRACKING_ID": TAG})), \
                mock.patch.object(auto_pinterest, "publish") as pub:
            auto_pinterest.main([])
        pub.assert_not_called()
        self.assertFalse((self.tmp / "history" / "pinterest.json").exists())

    def test_live_publish_is_idempotent(self):
        e = fake_env({"AMAZON_TRACKING_ID": TAG, "PINTEREST_ACCESS_TOKEN": "t", "PINTEREST_BOARD_ID": "123", "PINTEREST_PUBLISH": "1"})
        with mock.patch.object(gs, "env", e), \
                mock.patch.object(auto_pinterest, "publish", return_value={"id": "pin1"}) as pub:
            auto_pinterest.main(["--limit", "3"])
            first = pub.call_count
            auto_pinterest.main(["--limit", "3"])
        self.assertEqual(first, 2)
        self.assertEqual(pub.call_count, 2, "second run must not republish the same products")
        pin = pub.call_args_list[0][0][0]
        self.assertTrue(pin["link"].startswith(gs.SITE_URL))
        self.assertIn("utm_source=pinterest", pin["link"])


class TestPriceDrops(TempData):
    now = dt.datetime(2026, 11, 29, 9, 30)

    def hist(self, price, days=0):
        return [{"at": (self.now - dt.timedelta(days=days)).isoformat(), "price": price}]

    def test_detection_rules(self):
        d, _ = pw.evaluate("A", self.hist(1000), 800, self.now, 10)
        self.assertEqual(d["pct"], 20)
        self.assertIsNone(pw.evaluate("A", self.hist(1000), 950, self.now, 10)[0])
        self.assertIn("suspicious", pw.evaluate("A", self.hist(1000), 200, self.now, 10)[1])
        self.assertIn("stale", pw.evaluate("A", self.hist(1000, days=5), 800, self.now, 10)[1])
        self.assertIn("invalid", pw.evaluate("A", self.hist(1000), 0, self.now, 10)[1])
        self.assertIn("no previous", pw.evaluate("A", [], 800, self.now, 10)[1])

    def test_not_configured_does_nothing(self):
        with mock.patch.object(gs, "env", fake_env({})):
            self.assertEqual(pw.main([]), 0)
        self.assertFalse(pw.HISTORY.exists())

    def test_alert_once_and_badge_expiry(self):
        gs.save_json(self.tmp / "products.json", [product()])
        gs.save_json(pw.HISTORY, {"B0TEST0001": self.hist(1000)})
        sent = []
        e = fake_env({"AMAZON_TRACKING_ID": TAG, "PRICE_ALERTS": "1", "TELEGRAM_CHANNEL": "@x"})
        with mock.patch.object(gs, "env", e):
            pw.main([], fetch=lambda asins: {"B0TEST0001": {"price": 799, "image": "https://m.media-amazon.com/x.jpg"}},
                    send=lambda t: sent.append(t) or {"result": {"message_id": 7}}, now=self.now)
            pw.main([], fetch=lambda asins: {"B0TEST0001": {"price": 799}},
                    send=lambda t: sent.append(t) or {}, now=self.now + dt.timedelta(hours=12))
        self.assertEqual(len(sent), 1, "same drop event must alert once")
        self.assertIn("B0TEST0001", gs.load_json(pw.DROPS, {}))
        p = gs.load_json(self.tmp / "products.json", [])[0]
        self.assertEqual(p["price_source"], "pa-api")
        with mock.patch.object(gs, "env", e):
            pw.main([], fetch=lambda asins: {"B0TEST0001": {"price": 1000}}, send=lambda t: {}, now=self.now + dt.timedelta(days=1))
        self.assertNotIn("B0TEST0001", gs.load_json(pw.DROPS, {}), "badge must be removed when the drop ends")

    def test_alert_format(self):
        with mock.patch.object(gs, "env", fake_env({"AMAZON_TRACKING_ID": TAG})):
            t = pw.alert_text(product(), {"old": 1299, "new": 999, "pct": 23, "at": "2026-11-29T09:30"}, "https://www.amazon.in/dp/B0TEST0001?tag=" + TAG)
        for s in ("₹1,299", "₹999", "23% lower", "Price as of 2026-11-29 09:30", "#ad", "tag=" + TAG):
            self.assertIn(s, t)

    def test_sigv4_header_shape(self):
        h = pw.sigv4_headers('{"a":1}', "AKIDEXAMPLE", "secret", now=dt.datetime(2026, 1, 1, tzinfo=dt.timezone.utc))
        self.assertTrue(h["Authorization"].startswith("AWS4-HMAC-SHA256 Credential=AKIDEXAMPLE/20260101/eu-west-1/ProductAdvertisingAPI/aws4_request"))
        self.assertEqual(h["x-amz-target"], pw.TARGET)


class TestBadgeBuild(unittest.TestCase):
    def test_homepage_badge_generated_and_removed(self):
        tmp = Path(tempfile.mkdtemp())
        try:
            for d in ("scripts", "deals-site", "data"):
                shutil.copytree(ROOT / d, tmp / d, ignore=shutil.ignore_patterns("candidates", "history", "*.lock*"))
            products = json.loads((tmp / "data" / "products.json").read_text())
            target = next(p for p in products if p["category"] == "Car Dashboard Idols")
            target.update(price_inr=799, price_source="pa-api")
            (tmp / "data" / "products.json").write_text(json.dumps(products))
            (tmp / "data" / "price-drops.json").write_text(json.dumps({target["asin"]: {"old": 1000, "new": 799, "pct": 20}}))
            envv = {**os.environ, "AMAZON_TRACKING_ID": TAG}
            subprocess.run([sys.executable, str(tmp / "scripts" / "build_site.py")], check=True, env=envv, capture_output=True)
            self.assertIn("🔥 Price Drop · 20% lower", (tmp / "deals-site" / "index.html").read_text())
            (tmp / "data" / "price-drops.json").write_text("{}")
            subprocess.run([sys.executable, str(tmp / "scripts" / "build_site.py")], check=True, env=envv, capture_output=True)
            self.assertNotIn("🔥 Price Drop", (tmp / "deals-site" / "index.html").read_text())
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


class TestVideo(TempData):
    def test_command_generation(self):
        cmd = auto_video_shorts.build_ffmpeg_cmd("ffmpeg", "img.jpg", "out.mp4", "overlay.png")
        s = " ".join(cmd)
        for part in ("zoompan", "s=1080x1920", "-t 15", "overlay=0:0", "overlay.png", "libx264", "+faststart"):
            self.assertIn(part, s)

    def test_no_eligible_products_without_licensed_media(self):
        gs.save_json(self.tmp / "products.json", [product()])
        with mock.patch.object(gs, "env", fake_env({"AMAZON_TRACKING_ID": TAG})), \
                mock.patch("subprocess.run") as run:
            auto_video_shorts.main(["--limit", "1"])
        run.assert_not_called()

    @unittest.skipUnless(auto_video_shorts.ffmpeg_path(), "ffmpeg not installed")
    def test_real_render_is_vertical_15s(self):
        ff = auto_video_shorts.ffmpeg_path()
        img, out = self.tmp / "img.png", self.tmp / "out.mp4"
        subprocess.run([ff, "-y", "-f", "lavfi", "-i", "color=c=0x8844aa:s=1200x1200", "-frames:v", "1", str(img)],
                       check=True, capture_output=True)
        overlay = auto_video_shorts.make_overlay(self.tmp / "overlay.png", "Brass Trishul Stand", "₹799", "A brass trishul on a stand.")
        r = subprocess.run(auto_video_shorts.build_ffmpeg_cmd(ff, img, out, overlay), capture_output=True, text=True)
        shutil.copy(out, ROOT / "data" / "videos-test-sample.mp4") if os.environ.get("KEEP_SAMPLE") else None
        self.assertEqual(r.returncode, 0, r.stderr[-500:])
        probe = subprocess.run([ff.replace("ffmpeg", "ffprobe"), "-v", "error", "-select_streams", "v:0",
                                "-show_entries", "stream=width,height:format=duration", "-of", "json", str(out)],
                               capture_output=True, text=True)
        info = json.loads(probe.stdout)
        self.assertEqual((info["streams"][0]["width"], info["streams"][0]["height"]), (1080, 1920))
        self.assertAlmostEqual(float(info["format"]["duration"]), 15.0, delta=0.3)

    def test_youtube_oauth_requires_config(self):
        with mock.patch.object(gs, "env", fake_env({"YT_CLIENT_ID": "x"})):
            with self.assertRaises(RuntimeError) as cm:
                auto_video_shorts.yt_access_token()
        self.assertIn("NOT_CONFIGURED", str(cm.exception))
        self.assertIn("YT_REFRESH_TOKEN", str(cm.exception))


class TestSyndicationAndCuelinks(TempData):
    def test_syndicate_dry_run_keeps_queue_and_summary_links_back(self):
        guide = "deals-site/guides/shiva-paintings-for-home.html"
        s = auto_syndicate.summarize(ROOT / guide)
        self.assertIn(gs.SITE_URL + "/guides/shiva-paintings-for-home.html", s["html"])
        self.assertIn("Originally published at", s["html"])
        self.assertLess(len(s["html"]), len((ROOT / guide).read_text()) / 3, "summary, not a full copy")
        with mock.patch.object(gs, "env", fake_env({})), mock.patch.object(gs, "ROOT", ROOT):
            auto_syndicate.main(["--dry-run", "--guide-path", guide])
        self.assertFalse(auto_syndicate.QUEUE.exists(), "dry run must not write the queue")

    def test_syndicate_hindi_labels_and_one_per_run(self):
        hi = "deals-site/guides/buddha-ki-murti-ghar-mein-kahan-rakhe.html"
        s = auto_syndicate.summarize(ROOT / hi)
        self.assertTrue(s["hi"])
        self.assertIn("पूरी गाइड", s["html"])
        self.assertNotRegex(s["html"].lower(), "commission|कमीशन")
        guides = [hi, "deals-site/guides/shiva-paintings-for-home.html"]
        gs.save_json(auto_syndicate.QUEUE, guides)
        env = fake_env({"BLOGGER_BLOG_ID": "1", "BLOGGER_CLIENT_ID": "c", "BLOGGER_CLIENT_SECRET": "s",
                        "BLOGGER_REFRESH_TOKEN": "r", "BLOGGER_PUBLISH": "1"})
        posted = []
        with mock.patch.object(gs, "env", env), mock.patch.object(gs, "ROOT", ROOT), \
                mock.patch.dict(auto_syndicate.PLATFORMS, {"blogger": auto_syndicate.PLATFORMS["blogger"][:2]
                                                           + (lambda s: posted.append(s["url"]) or "https://b/1",)}):
            auto_syndicate.main(["--max", "1"])
        self.assertEqual(len(posted), 1, "one guide a day, never a burst")
        self.assertEqual(len(gs.load_json(auto_syndicate.QUEUE, [])), 2, "medium unconfigured -> both stay queued")

    def test_cuelinks_not_configured_and_normalize(self):
        with mock.patch.object(gs, "env", fake_env({})):
            self.assertEqual(cuelinks_sync.main([]), 0)
            ok, _ = cuelinks_sync.normalize({"url": "https://www.flipkart.com/x/p/itm123", "title": "Wallet",
                                             "affiliate_url": "https://linksredirect.com/?url=x"}, "flipkart")
            bad, why = cuelinks_sync.normalize({"url": "https://www.flipkart.com/", "title": "Home",
                                                "affiliate_url": "https://linksredirect.com/?url=x"}, "flipkart")
            fake, why2 = cuelinks_sync.normalize({"url": "https://www.flipkart.com/x/p/itm1", "title": "W",
                                                  "affiliate_url": "https://evil.example/x"}, "flipkart")
        self.assertIsNotNone(ok)
        self.assertIsNone(bad)
        self.assertIn("product-specific", why)
        self.assertIsNone(fake)


class TestLaunchd(unittest.TestCase):
    @unittest.skipUnless(sys.platform == "darwin", "plutil exists only on macOS")
    def test_plists_valid_and_secret_free(self):
        plists = sorted((ROOT / "ops").glob("*.plist"))
        self.assertGreaterEqual(len(plists), 7)
        for p in plists:
            r = subprocess.run(["plutil", "-lint", str(p)], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stdout)
            text = p.read_text()
            for secret in ("TOKEN", "SECRET", "API_KEY", "pina_", "AAF"):
                self.assertNotIn(secret + "=", text)


if __name__ == "__main__":
    unittest.main()
