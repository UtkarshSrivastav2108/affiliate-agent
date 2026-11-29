"""Growth engine: content bundles, Meta publishing adapter, WhatsApp prep, influencers, IndexNow. No network."""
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
import content_engine as ce  # noqa: E402
import meta_publish as mp  # noqa: E402
import whatsapp_messages as wa  # noqa: E402
import influencer_discovery as inf  # noqa: E402
import indexnow  # noqa: E402

TAG = "formlessrealm-21"
DAY = dt.date(2026, 11, 29)


def prod(asin="B0KETTLE01", **kw):
    p = {"asin": asin, "title": "Pigeon Amaze Plus Electric Kettle 1.5 L, 1300W, Stainless Steel",
         "category": "Home & Kitchen", "blurb": "A 1.5-litre stainless steel electric kettle.", "store": "amazon",
         "_stars": 4.3, "_available": True}
    p.update(kw)
    return p


class Temp(unittest.TestCase):
    envs = {}

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.site = self.tmp / "deals-site"
        (self.site / "p").mkdir(parents=True)
        (self.site / "pins" / "p").mkdir(parents=True)
        (self.site / "home-kitchen.html").write_text("x")
        self.env = {"AMAZON_TRACKING_ID": TAG, **self.envs}
        self.p = [mock.patch.object(gs, "DATA", self.tmp / "data"), mock.patch.object(gs, "ROOT", self.tmp),
                  mock.patch.object(gs, "LOGS", self.tmp / "logs"),
                  mock.patch.object(gs, "env", lambda k, d="": self.env.get(k, d))]
        for x in self.p:
            x.start()

    def tearDown(self):
        for x in self.p:
            x.stop()
        shutil.rmtree(self.tmp, ignore_errors=True)


class TestBundles(Temp):
    def test_bundle_complete_with_utm_disclosure_and_own_page(self):
        (self.site / "p" / "b0kettle01.html").write_text("x")  # product pages are lowercase
        (self.site / "pins" / "p" / "B0KETTLE01.png").write_bytes(b"png")
        b = ce.bundle(prod(), DAY, site=self.site)
        self.assertEqual(ce.check_bundle(b), [])
        self.assertTrue(b["landing"].endswith("/p/b0kettle01.html"))
        self.assertIn("utm_source=facebook&utm_medium=post&utm_campaign=2026-11-29&utm_content=B0KETTLE01", b["facebook"]["link"])
        self.assertIn("Link in bio", b["instagram"]["reel_caption"])
        self.assertNotIn("http", b["instagram"]["reel_caption"])  # IG captions don't hyperlink
        self.assertEqual(b["pinterest"]["image"], "/pins/p/B0KETTLE01.png")
        for t in (b["instagram"]["reel_caption"], b["facebook"]["caption"], b["whatsapp"]["text"]):
            self.assertIn(ce.DISCLOSURE, t)

    def test_no_price_without_authorized_source(self):
        b = ce.bundle(prod(_price_inr=899), DAY, site=self.site)  # scraped internal price must never show
        self.assertNotIn("₹", json.dumps(b, ensure_ascii=False).replace(b["telegram"]["text"], ""))
        self.assertFalse(b["price_verified"])
        b2 = ce.bundle(prod(price_inr=899, price_source="pa-api"), DAY, site=self.site)
        self.assertTrue(b2["price_verified"])
        self.assertIn("₹899", b2["instagram"]["reel_caption"])

    def test_checks_catch_problems(self):
        b = ce.bundle(prod(), DAY, site=self.site)
        b["whatsapp"]["text"] = "no disclosure"
        b["images"]["pin"] = "https://m.media-amazon.com/images/x.jpg"
        probs = ce.check_bundle(b)
        self.assertIn("disclosure missing", probs)
        self.assertIn("Amazon image referenced", probs)

    def test_utm_keeps_fragment_and_query(self):
        self.assertEqual(ce.utm("https://x.in/a.html?x=1#B0K", "s", "m", "c", "k"),
                         "https://x.in/a.html?x=1&utm_source=s&utm_medium=m&utm_campaign=c&utm_content=k#B0K")


class TestMeta(Temp):
    envs = {"META_LONG_LIVED_TOKEN": "SECRETTOKEN", "META_PAGE_ID": "PAGE1", "META_IG_USER_ID": "IG1"}

    def item(self, **kw):
        it = {"key": "B0KETTLE01", "caption": "cap", "video_url": "https://site/media/v.mp4",
              "image_url": "https://site/media/B0KETTLE01.jpg", "campaign": "c"}
        it.update(kw)
        return it

    def test_disabled_by_default(self):
        with mock.patch.object(mp, "call") as call:
            r = mp.publish_item(self.item(), "instagram", "reel", DAY, gs.History("meta"))
        self.assertEqual(r["status"], "disabled")
        call.assert_not_called()

    def test_not_configured(self):
        self.env.update({"ENABLE_META": "1", "META_PUBLISH": "1", "META_IG_USER_ID": ""})
        r = mp.publish_item(self.item(), "instagram", "reel", DAY, gs.History("meta"))
        self.assertEqual(r["status"], gs.NOT_CONFIGURED)

    def test_reel_flow_then_cooldown(self):
        self.env.update({"ENABLE_META": "1", "META_PUBLISH": "1"})
        calls = []

        def fake(method, path, params=None, opener=None):
            calls.append((method, path, params))
            if path.endswith("content_publishing_limit"):
                return {"data": [{"quota_usage": 1, "config": {"quota_total": 100}}]}
            if path == "IG1/media":
                return {"id": "C1"}
            if path == "C1":
                return {"status_code": "FINISHED"}
            if path == "IG1/media_publish":
                return {"id": "M1"}
            if path == "M1":
                return {"permalink": "https://instagram.com/reel/x"}
            raise AssertionError(path)
        h = gs.History("meta")
        with mock.patch.object(mp, "call", fake):
            r = mp.publish_item(self.item(), "instagram", "reel", DAY, h, check_url=lambda u, o=None: True, sleep=lambda s: None)
        self.assertEqual((r["status"], r["id"], r["url"]), ("published", "M1", "https://instagram.com/reel/x"))
        container = next(c for c in calls if c[1] == "IG1/media")
        self.assertEqual(container[2]["media_type"], "REELS")
        with mock.patch.object(mp, "call") as call:
            r2 = mp.publish_item(self.item(), "instagram", "reel", DAY, h, check_url=lambda u, o=None: True)
        self.assertEqual(r2["status"], "skipped")
        call.assert_not_called()

    def test_rate_limit_and_media_not_public(self):
        self.env.update({"ENABLE_META": "1", "META_PUBLISH": "1"})
        h = gs.History("meta")
        with mock.patch.object(mp, "call") as call:
            r = mp.publish_item(self.item(), "facebook", "reel", DAY, h, check_url=lambda u, o=None: False)
        self.assertEqual((r["status"], r["stage"]), ("failed", "media"))
        call.assert_not_called()

        def limited(*a, **k):
            raise mp.MetaError("Graph 400 code=4: rate", code=4, rate_limited=True)
        with mock.patch.object(mp, "call", limited):
            r = mp.publish_item(self.item(key="B0OTHER001"), "facebook", "reel", DAY, h, check_url=lambda u, o=None: True)
        self.assertEqual(r["status"], "rate_limited")

    def test_carousel_children(self):
        self.env.update({"ENABLE_META": "1", "META_PUBLISH": "1"})
        made = []

        def fake(method, path, params=None, opener=None):
            if path.endswith("content_publishing_limit"):
                return {"data": [{"quota_usage": 0, "config": {"quota_total": 100}}]}
            if path == "IG1/media":
                made.append(params)
                return {"id": f"C{len(made)}"}
            if path.startswith("C"):
                return {"status_code": "FINISHED"}
            if path == "IG1/media_publish":
                return {"id": "M9"}
            return {}
        it = self.item(video_url=None, image_urls=["https://s/a.jpg", "https://s/b.jpg", "https://s/c.jpg"])
        with mock.patch.object(mp, "call", fake):
            r = mp.publish_item(it, "instagram", "carousel", DAY, gs.History("meta"), check_url=lambda u, o=None: True,
                                sleep=lambda s: None)
        self.assertEqual(r["status"], "published")
        self.assertEqual(sum(1 for p in made if p.get("is_carousel_item")), 3)
        self.assertEqual(made[-1]["media_type"], "CAROUSEL")
        self.assertEqual(made[-1]["children"], "C1,C2,C3")

    def test_call_scrubs_token_and_flags_rate_codes(self):
        body = json.dumps({"error": {"code": 32, "message": "limit for token SECRETTOKEN"}}).encode()

        def opener(req, timeout=None):
            raise urllib.error.HTTPError(req.full_url, 403, "x", {}, io.BytesIO(body))
        with self.assertRaises(mp.MetaError) as cm:
            mp.call("POST", "PAGE1/photos", {"url": "u"}, opener=opener)
        self.assertTrue(cm.exception.rate_limited)
        self.assertNotIn("SECRETTOKEN", str(cm.exception))


class TestWhatsApp(Temp):
    def test_ready_to_post_file(self):
        d = gs.DATA / "content" / str(DAY)
        for i, cat in enumerate(["Home & Kitchen", "Electronics", "Home Decor", "Fashion"]):
            b = ce.bundle(prod(asin=f"B0WA{i:06d}", category=cat), DAY, site=self.site)
            b["checks"] = {"ok": True}
            gs.save_json(d / f"{b['key']}.json", b)
        gs.save_json(d / "collections.json", [])
        out, n = wa.build(DAY, 3)
        text = out.read_text()
        self.assertEqual(n, 3)
        self.assertIn("utm_source=whatsapp", text)
        self.assertIn(ce.DISCLOSURE, text)
        self.assertIn("Nothing is sent automatically", text)


class TestInfluencers(Temp):
    SAMPLE = """BEGIN_JSON [
      {"name": "Asha Home", "handle": "@ashahome", "platform": "instagram", "profile_url": "https://instagram.com/ashahome",
       "niches": ["home decor", "amazon finds"], "language": "hi",
       "followers": {"count": 24000, "source_url": "https://instagram.com/ashahome", "seen_at": "2026-11-29"},
       "business_contact": {"type": "email", "value": "collab@x.in", "source_url": "https://instagram.com/ashahome"},
       "content_signals": ["weekly decor hauls", "kitchen organisation reels"]},
      {"name": "No url", "platform": "instagram", "niches": ["gadgets"]},
      {"name": "Guess", "handle": "@guess", "platform": "youtube", "profile_url": "https://youtube.com/@guess",
       "niches": ["gadgets"], "followers": {"count": 5000}}
    ] END_JSON"""

    def test_parse_score_and_drafts_no_send(self):
        gs.save_json(gs.DATA / "products.json", [prod(), prod("B0DECOR001", category="Home Decor")])
        found, err = inf.parse(self.SAMPLE)
        self.assertIsNone(err)
        self.assertEqual([c["key"] for c in found], ["instagram:ashahome", "youtube:guess"])
        self.assertIsNone(found[1]["followers"])  # unsourced count -> unknown, never used
        total, parts, _ = inf.score(found[1], {"Electronics"})
        self.assertEqual(parts["audience"], 0)
        with mock.patch("urllib.request.urlopen", side_effect=AssertionError("no network")):
            new, reg = inf.update_registry(found)
        self.assertEqual(reg["instagram:ashahome"]["status"], "qualified")
        drafts = list((gs.DATA / "influencers" / "drafts").glob("*.md"))
        self.assertEqual(len(drafts), 1)
        self.assertIn("can't offer paid fees", drafts[0].read_text())

    def test_switch_off_skips_agent(self):
        self.assertEqual(inf.main([]), 0)
        self.assertFalse((gs.DATA / "influencers" / "registry.json").exists())


class TestIndexNow(Temp):
    def test_payload_diff_and_not_configured(self):
        self.assertIn("NOT_CONFIGURED", indexnow.submit())
        key, f = indexnow.ensure_key()
        self.assertEqual(f.read_text(), key)
        sm = self.tmp / "sitemap.xml"
        sm.write_text(f"<urlset><url><loc>{gs.SITE_URL}/</loc><lastmod>2026-11-29</lastmod></url>"
                      f"<url><loc>{gs.SITE_URL}/picks.html</loc><lastmod>2026-11-28</lastmod></url></urlset>")
        urls = indexnow.sitemap_urls(sm)
        self.assertEqual(indexnow.changed(urls, {f"{gs.SITE_URL}/picks.html": "2026-11-28"}), [f"{gs.SITE_URL}/"])
        p = indexnow.payload(key, [f"{gs.SITE_URL}/"])
        self.assertEqual(p["host"], "goingsocial-deals.netlify.app")
        self.assertEqual(p["keyLocation"], f"{gs.SITE_URL}/{key}.txt")
        self.env["ENABLE_INDEXNOW"] = "1"
        with mock.patch.object(indexnow, "key_live", return_value=False):
            self.assertIn("not live", indexnow.submit(sitemap=sm))
        with mock.patch.object(indexnow, "key_live", return_value=True), \
                mock.patch.object(gs, "http_json", return_value={}) as post:
            self.assertEqual(indexnow.submit(sitemap=sm), "submitted 2 URLs")
            self.assertEqual(indexnow.submit(sitemap=sm), "nothing changed since the last submission")
        self.assertEqual(post.call_count, 1)


if __name__ == "__main__":
    unittest.main()
