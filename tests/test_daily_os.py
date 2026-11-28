"""Tests for the daily operating-system pieces: catalog states, Telegram queue, Shorts review
validation, feed check, daily summary. No network: the feed check uses a fake opener.
Run: python3 -m unittest discover -s tests -v
"""
import io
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
import catalog  # noqa: E402
import daily_summary  # noqa: E402
import feed_check  # noqa: E402
import shorts_review  # noqa: E402
import telegram_queue  # noqa: E402

TAG = "formlessrealm-21"


def env(values):
    return lambda key, default="": values.get(key, default)


def prod(asin, cat="Devotional", **kw):
    p = {"asin": asin, "title": f"Product {asin}", "category": cat, "blurb": "A thing.", "store": "amazon",
         "_stars": 4.2, "_available": True}
    p.update(kw)
    return p


class Temp(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        (self.tmp / "data" / "candidates").mkdir(parents=True)
        (self.tmp / "deals-site").mkdir()
        self.p = [mock.patch.object(gs, "DATA", self.tmp / "data"), mock.patch.object(gs, "ROOT", self.tmp),
                  mock.patch.object(gs, "LOGS", self.tmp / "logs"), mock.patch.object(gs, "env", env({"AMAZON_TRACKING_ID": TAG}))]
        for x in self.p:
            x.start()

    def tearDown(self):
        for x in self.p:
            x.stop()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def write(self, rel, obj):
        gs.save_json(self.tmp / rel, obj)


class TestCatalog(Temp):
    def test_migration_states_and_idempotency(self):
        self.write("data/products.json", [prod("B0AAAAAAA1"), prod("B0AAAAAAA2")])
        self.write("data/posted.json", ["B0AAAAAAA1", "B0ZZZZZZZ9"])               # Z9 posted unverified
        self.write("data/candidates/to-verify.json", [prod("B0ZZZZZZZ9"), prod("B0QQQQQQQ1")])
        self.write("data/candidates/x-rejected.json", [{"asin": "B0RRRRRRR1", "title": "t", "reason": "rating 3.0 (min 3.5)"},
                                                        {"asin": "B0RRRRRRR2", "title": "t", "reason": "currently unavailable"}])
        self.write("data/candidates/earnkaro-to-convert.json", [{"n": 1, "store": "meesho", "url": "https://www.meesho.com/x/p/1",
                                                                  "title": "Mahadev frame", "category": "Shiva Paintings"}])
        first = catalog.sync()
        self.assertGreater(first, 0)
        self.assertEqual(catalog.sync(), 0, "second sync must change nothing")
        cat = catalog.load()
        self.assertEqual(cat["B0AAAAAAA1"]["status"], "published")
        self.assertIn("telegram", cat["B0AAAAAAA1"]["channels"])
        self.assertEqual(cat["B0ZZZZZZZ9"]["status"], "pending_verification")
        self.assertTrue(cat["B0ZZZZZZZ9"]["published_unverified"])
        self.assertEqual(cat["B0RRRRRRR1"]["status"], "rejected")
        self.assertEqual(cat["B0RRRRRRR2"]["status"], "expired")
        self.assertEqual(cat["https://www.meesho.com/x/p/1"]["status"], "discovered")
        self.assertTrue(cat["https://www.meesho.com/x/p/1"]["awaiting_conversion"])
        s = catalog.summary(cat)
        self.assertEqual((s["published"], s["telegram_published_unverified"]), (2, 1))

    def test_no_backwards_transitions(self):
        cat = {}
        catalog.set_state(cat, "K", "published", "t")
        self.assertFalse(catalog.set_state(cat, "K", "discovered", "t"))
        self.assertTrue(catalog.set_state(cat, "K", "expired", "t"))
        self.assertEqual(cat["K"]["status"], "expired")


class TestTelegramQueue(Temp):
    def test_drafts_only_verified_unposted_and_not_sent(self):
        self.write("data/products.json", [prod("B0AAAAAAA1"), prod("B0AAAAAAA2", "Home Decor"),
                                          prod("B0AAAAAAA3", _stars=3.0),
                                          prod("B0AAAAAAA4", "Electronics", title="boAt Airdopes earbuds")])
        self.write("data/posted.json", ["B0AAAAAAA1"])
        with mock.patch("urllib.request.urlopen") as net:
            q = telegram_queue.build(count=10)
        net.assert_not_called()
        keys = [d["product"] for d in q["drafts"]]
        self.assertNotIn("B0AAAAAAA1", keys)   # already posted
        self.assertNotIn("B0AAAAAAA3", keys)   # below 3.5★
        self.assertIn("B0AAAAAAA2", keys)
        self.assertTrue(all(d["link_is_ours"] for d in q["drafts"]))
        self.assertEqual(q["status"], "prepared (not sent)")
        warn = next(d for d in q["drafts"] if d["product"] == "B0AAAAAAA4")["warning"]
        self.assertIn("0% commission", warn)
        self.assertTrue((self.tmp / "data" / "queues").glob("telegram-*.json"))


class TestShortsReview(Temp):
    def test_validation(self):
        f = self.tmp / "v.mp4"
        f.write_bytes(b"x" * 200_000)
        good = {"streams": [{"codec_type": "video", "codec_name": "h264", "width": 1080, "height": 1920},
                            {"codec_type": "audio", "codec_name": "aac"}], "format": {"duration": "15.0"}}
        self.assertEqual(shorts_review.validate(f, good), [])
        bad = {"streams": [{"codec_type": "video", "codec_name": "hevc", "width": 1920, "height": 1080}],
               "format": {"duration": "30"}}
        problems = " ".join(shorts_review.validate(f, bad))
        for s in ("1920x1080", "codec hevc", "no audio", "duration 30"):
            self.assertIn(s, problems)


class FakeResp(io.BytesIO):
    def __init__(self, body, ctype, status=200):
        super().__init__(body)
        self.status, self.headers = status, {"Content-Type": ctype}

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


FEED = b"""<?xml version="1.0"?><rss version="2.0" xmlns:media="http://search.yahoo.com/mrss/"><channel><title>x</title>
<item><title>A</title><link>https://goingsocial-deals.netlify.app/devotional.html#A</link><guid>a</guid>
<enclosure url="https://goingsocial-deals.netlify.app/pins/p/A.png" length="1" type="image/png"/></item>
%s</channel></rss>"""


class TestFeedCheck(Temp):
    def test_parse_flags_problems(self):
        items, problems = feed_check.parse(FEED % b"""<item><title>B</title><link>https://netlify.app/x</link><guid>a</guid>
<enclosure url="https://other.example/b.png" length="1" type="image/png"/></item>""")
        self.assertEqual(len(items), 2)
        joined = " ".join(problems)
        self.assertIn("link off-domain", joined)
        self.assertIn("image off-domain", joined)
        self.assertIn("duplicate guid", joined)

    def test_main_local_and_live_with_fake_network(self):
        (self.tmp / "deals-site" / "feed.xml").write_bytes(FEED % b"")

        def opener(req, timeout=30):
            return FakeResp(FEED % b"", "application/xml") if req.full_url.endswith("feed.xml") else FakeResp(b"png", "image/png")
        self.assertEqual(feed_check.main([], opener=opener), 0)
        st = gs.load_json(self.tmp / "data" / "state.json", {})["feed"]
        self.assertTrue(st["local"]["valid"] and st["live"]["valid"])
        self.assertEqual(st["live"]["sample_images_ok"], "1/1")


class TestSummary(Temp):
    def test_summary_separates_states_and_lists_conversions(self):
        self.write("data/products.json", [prod("B0AAAAAAA1")])
        self.write("data/posted.json", ["B0AAAAAAA1"])
        self.write("data/candidates/earnkaro-to-convert.json", [{"n": 1, "store": "meesho", "url": "https://www.meesho.com/x/p/1",
                                                                  "title": "Mahadev frame", "category": "Shiva Paintings"}])
        self.write("data/history/youtube.json", {"B0AAAAAAA1|h": {"status": "published", "privacy": "private",
                                                                  "url": "https://youtube.com/shorts/x"}})
        catalog.sync()
        out = daily_summary.build("2026-11-29")
        text = out.read_text()
        for s in ("| Component | Local | Tested | API verified | Deployed | Published |", "awaiting conversion (1)",
                  "Mahadev frame", "1 published (private https://youtube.com/shorts/x)", "Needs owner approval"):
            self.assertIn(s, text)


if __name__ == "__main__":
    unittest.main()
