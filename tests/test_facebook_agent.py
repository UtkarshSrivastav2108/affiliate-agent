"""Facebook Page agent (owner, 1 Dec 2026): Telegram invite + photo pins with tagged Amazon links, Hindi Short as a
Facebook Reel, 6 spaced posts a day. Every call to Meta is faked here."""
import datetime as dt
import io
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import gs_common as gs  # noqa: E402
import meta_publish as mp  # noqa: E402

DAY = dt.date(2026, 12, 1)
PRODUCTS = [{"asin": f"B0TESTFB0{i}", "title": f"Test devotional idol number {i} for home and car dashboard puja", "store": "amazon",
             "category": "Devotional", "url": f"https://www.amazon.in/dp/B0TESTFB0{i}"} for i in range(1, 6)]
ON = {"ENABLE_META": "1", "META_PUBLISH": "1", "META_PAGE_ID": "123", "META_LONG_LIVED_TOKEN": "tok-secret"}


class FakeHistory:
    def __init__(self):
        self.items = {}

    def record(self, key, **kw):
        self.items[key] = {"at": f"{DAY}T10:00:00", **kw}


class Resp(io.BytesIO):
    status = 200

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def env_on(extra=None):
    d = {**ON, **(extra or {})}
    return lambda k, default=None: d.get(k, default)


class FacebookAgent(unittest.TestCase):
    def test_invite_post_has_banner_telegram_tagged_links_and_disclosure(self):
        with mock.patch.object(gs, "eligible_products", lambda ps: (ps, [])):
            items = mp.items_telegram_invite(DAY, products=PRODUCTS)
        self.assertEqual(len(items), 1)
        it = items[0]
        self.assertRegex(it["image_url"], r"/assets/hero/.+-1200\.jpg$")            # the owner's own banner, not a text card
        self.assertTrue((ROOT / "deals-site" / "assets" / "hero" / it["image_url"].rsplit("/", 1)[-1]).is_file())
        cap = it["fb_caption"]
        self.assertIn("https://t.me/goingsocial", cap)
        self.assertEqual(cap.count("https://www.amazon.in/dp/"), 3)
        tag = gs.amazon_tag("facebook")
        self.assertEqual(cap.count(f"?tag={tag}"), 3)
        self.assertIn("#ad · affiliate link", cap)
        self.assertNotRegex(cap.lower(), r"commission|कमीशन|₹")
        self.assertIn("wishlink.com/formless.realm", cap)

    def test_invite_rotates_products_daily(self):
        with mock.patch.object(gs, "eligible_products", lambda ps: (ps, [])):
            a = mp.top_products(DAY, 3, PRODUCTS)
            b = mp.top_products(DAY + dt.timedelta(days=1), 3, PRODUCTS)
        self.assertNotEqual([p["asin"] for p in a], [p["asin"] for p in b])

    def test_pin_posts_carry_guide_amazon_links_and_telegram(self):
        items = mp.items_from_pins(DAY)
        guide_items = [i for i in items if not i["key"].startswith("pin-cat-")]
        self.assertTrue(guide_items)
        with_links = [i for i in guide_items if "https://www.amazon.in/dp/" in i["fb_caption"]]
        self.assertTrue(with_links)
        for it in items:
            self.assertIn("https://t.me/goingsocial", it["fb_caption"])
            self.assertNotRegex(it["fb_caption"].lower(), r"commission|कमीशन|₹")

    def run_day(self, hist, items, day=DAY, runs=20, env_extra=None, answer=None):
        posted = []

        def fake_call(method, path, params=None, opener=None):
            if answer:
                answer(posted)
            posted.append((path, dict(params or {})))
            return {"post_id": f"123_{len(posted)}"}
        first = self.first if hasattr(self, "first") else None
        with mock.patch.object(gs, "env", env_on(env_extra)), mock.patch.object(gs, "production_enabled", lambda f: True), \
                mock.patch.object(gs, "History", lambda name: hist), mock.patch.object(mp, "call", fake_call), \
                mock.patch.object(mp, "paused", lambda d: False), mock.patch.object(mp, "first_fb_day", lambda h: first):
            for _ in range(runs):
                mp.publish_facebook(day, max_posts=2, items=items, check_url=lambda u, o=None: True)
        return posted

    def test_ramp_two_per_run_and_link_posts(self):
        items = [{"key": f"k{i}", "kind": "link", "fb_caption": "c", "link": f"https://www.amazon.in/dp/B0{i}?tag=t",
                  "cooldown_days": 7} for i in range(60)]
        hist = FakeHistory()
        posted = self.run_day(hist, items)                           # first day of a new Page
        self.assertEqual(len(posted), 12)
        self.assertTrue(all(p == "123/feed" and q["link"].startswith("https://www.amazon.in/") for p, q in posted))
        for k, v in hist.items.items():                              # pretend those went out 15 days ago
            v["at"] = f"{DAY - dt.timedelta(days=15)}T10:00:00"
        self.first = DAY - dt.timedelta(days=15)
        posted = self.run_day(hist, items, runs=30)
        self.assertEqual(len(posted), 25)                            # owner target after the ramp
        self.assertEqual(mp.daily_cap("facebook"), 25)
        posted = self.run_day(FakeHistory(), items, env_extra={"META_DAILY_CAP_FB": "5"})
        self.assertEqual(len(posted), 5)                             # explicit override wins

    def test_first_post_day_survives_repeats(self):
        tmp = ROOT / "data" / "meta" / "fb-first-test.json"
        self.addCleanup(lambda: tmp.unlink(missing_ok=True))
        hist = FakeHistory()
        hist.items["facebook:link:a"] = {"status": "published", "at": "2026-11-20T09:00:00"}
        with mock.patch.object(mp, "first_post_path", lambda: tmp):
            self.assertEqual(mp.first_fb_day(hist), dt.date(2026, 11, 20))
            hist.items["facebook:link:a"]["at"] = "2026-12-01T09:00:00"   # repeated after its cooldown
            self.assertEqual(mp.first_fb_day(hist), dt.date(2026, 11, 20))
            self.assertEqual(mp.daily_cap("facebook", hist, DAY), 18)      # day 11 of the ramp

    def test_policy_block_pauses_facebook(self):
        tmp = ROOT / "data" / "meta" / "fb-pause-test.json"
        self.addCleanup(lambda: tmp.unlink(missing_ok=True))
        hist, calls = FakeHistory(), []

        def fake_call(method, path, params=None, opener=None):
            calls.append(path)
            raise mp.MetaError("Graph 400 code=368: It looks like you were misusing this feature", code=368)
        items = [{"key": f"k{i}", "kind": "link", "fb_caption": "c", "link": "https://wishlink.com/x"} for i in range(5)]
        with mock.patch.object(gs, "env", env_on()), mock.patch.object(gs, "production_enabled", lambda f: True), \
                mock.patch.object(gs, "History", lambda name: hist), mock.patch.object(mp, "call", fake_call), \
                mock.patch.object(mp, "pause_path", lambda: tmp):
            mp.publish_facebook(DAY, max_posts=2, items=items)
            self.assertEqual(len(calls), 1)                          # stopped at the first block
            self.assertTrue(mp.paused(DAY))
            res = mp.publish_facebook(DAY, max_posts=2, items=items)
        self.assertEqual(len(calls), 1)
        self.assertIn("paused", res[0]["reason"])

    def test_daily_mix_interleaves_and_has_enough_posts(self):
        day = DAY + dt.timedelta(days=1)
        q = {"invite": mp.items_telegram_invite(day), "wishlink": mp.items_wishlink_posts(day),
             "amazon": mp.items_amazon_links(day), "pin": mp.items_from_pins(day)}
        mix = mp.daily_mix(day, q)
        self.assertGreaterEqual(len(mix), 60)                         # 25/day with 7-day cooldowns needs a deep pool
        self.assertTrue(mix[0]["key"].startswith("tg-invite-"))
        first = [m["key"].split("-")[0] for m in mix[:10]]
        self.assertIn("wl", first)
        self.assertIn("pin", first)
        run = max(len(list(g)) for _, g in __import__("itertools").groupby(first))
        self.assertLessEqual(run, 2)                                  # never a long row of the same kind
        for m in mix:
            self.assertIn("#ad · affiliate link", m["fb_caption"])
            self.assertIn("https://t.me/goingsocial", m["fb_caption"])
            self.assertNotRegex(m["fb_caption"].lower(), r"commission|कमीशन|₹")
            if m["kind"] == "link":
                self.assertRegex(m["link"], r"^https://(www\.amazon\.in/dp/\w+\?tag=|wishlink\.com/formless\.realm/post/)")

    def test_silent_without_switches_or_token(self):
        res = mp.publish_facebook(DAY, max_posts=2, items=[{"key": "a", "kind": "image", "fb_caption": "c", "image_url": "https://x/a.jpg"}])
        self.assertIn(res[0]["status"], ("disabled", gs.NOT_CONFIGURED))
        self.assertEqual(len(res), 1)                                 # stops at the first "can't post" answer

    def test_reel_upload_three_phases_token_never_logged(self):
        tmp = ROOT / "data" / "tmp-test-reel.mp4"
        tmp.write_bytes(b"\x00" * 1000)
        self.addCleanup(lambda: tmp.unlink(missing_ok=True))
        calls, uploads = [], []

        def fake_call(method, path, params=None, opener=None):
            calls.append((path, dict(params or {})))
            if params.get("upload_phase") == "start":
                return {"video_id": "999", "upload_url": "https://rupload.facebook.com/video-upload/v26.0/999"}
            return {"success": True}

        def opener(req, timeout=None):
            uploads.append((req.full_url, dict(req.header_items()), len(req.data)))
            return Resp(json.dumps({"success": True}).encode())
        hist = FakeHistory()
        with mock.patch.object(gs, "env", env_on()), mock.patch.object(gs, "production_enabled", lambda f: True), \
                mock.patch.object(mp, "call", fake_call), mock.patch.object(mp, "paused", lambda d: False):
            res = mp.publish_fb_reel("hv-B0X", tmp, "हिंदी विवरण", DAY, history=hist, opener=opener)
            again = mp.publish_fb_reel("hv-B0X", tmp, "x", DAY, history=hist, opener=opener)
        self.assertEqual(res["status"], "published")
        self.assertEqual([c[1]["upload_phase"] for c in calls], ["start", "finish"])
        self.assertEqual(calls[1][1]["video_state"], "PUBLISHED")
        self.assertEqual(uploads[0][2], 1000)
        self.assertEqual(uploads[0][1].get("File_size"), "1000")
        self.assertNotIn("tok-secret", json.dumps(hist.items))
        self.assertEqual(again["status"], "skipped")                 # cooldown: one reel per product

    def test_video_pipeline_reel_caption(self):
        import video_pipeline as vp
        seen = {}

        def fake(key, path, desc, day):
            seen.update(key=key, desc=desc)
            return {"status": "published", "url": "https://www.facebook.com/reel/1"}
        m = {"caption": "अगरबत्ती ढूंढ रहे हैं?\nयह Amazon पर है।\n#ad #goingsocialdeals", "file": "x.mp4"}
        with mock.patch.object(mp, "catalogue", lambda: PRODUCTS):
            st, info = vp.facebook_reel(m, "B0TESTFB01", DAY, publish=fake)
        self.assertEqual(st, "published")
        self.assertEqual(seen["key"], "hv-B0TESTFB01")
        self.assertIn("https://www.amazon.in/dp/B0TESTFB01?tag=", seen["desc"])
        self.assertIn("https://t.me/goingsocial", seen["desc"])
        self.assertIn("#ad · affiliate link", seen["desc"])

    def test_workflow_posts_to_facebook_every_hour(self):
        wf = (ROOT / ".github" / "workflows" / "facebook.yml").read_text()
        self.assertIn("meta_publish.py publish --source facebook --max 2", wf)
        hours = __import__("re").search(r'cron: "30 ([\d,]+) \* \* \*"', wf).group(1).split(",")
        self.assertIn("6", hours)                                    # 06:30 UTC = 12:00 IST (owner, 30 Dec 2026)
        self.assertGreaterEqual(len(hours) * 2, 25)                  # enough runs for 25 posts/day


if __name__ == "__main__":
    unittest.main()
