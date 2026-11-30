"""Guide pins for Pinterest: licensed topic photos (checked), feed items, pin-activity check, community wording."""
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
import guide_photos as gp  # noqa: E402
import feed_check as fc  # noqa: E402
import community_common as cc  # noqa: E402


def result(i, **kw):
    r = {"id": f"id-{i}", "title": "Red wall clock in a kitchen", "license": "by", "license_version": "2.0",
         "url": f"https://live.staticflickr.com/{i}.jpg", "width": 1600, "height": 1200, "creator": "Someone",
         "foreign_landing_url": f"https://flickr.com/p/{i}", "license_url": "https://creativecommons.org/licenses/by/2.0/"}
    r.update(kw)
    return r


def jpeg_bytes(w=1200, h=900):
    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGB", (w, h), (200, 30, 30)).save(buf, "JPEG")
    return buf.getvalue()


class Photos(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.p = [mock.patch.object(gp, "DB", self.tmp / "db.json"), mock.patch.object(gp, "DIR", self.tmp / "photos"),
                  mock.patch.object(gp, "ROOT", self.tmp)]
        for x in self.p:
            x.start()

    def tearDown(self):
        for x in self.p:
            x.stop()

    def test_topic_from_slug_override_and_category(self):
        self.assertEqual(gp.topic_for({"slug": "wall-clock-for-living-room"})[2], "a wall clock")
        self.assertIn("Shiva", gp.topic_for({"slug": "shiv-ji-ki-painting-ghar-mein-kahan-lagaye"})[2])
        self.assertEqual(gp.topic_for({"slug": "xyz", "link_from": "home-kitchen.html"})[2], "a kitchen or kitchen utensils")
        self.assertEqual(gp.topic_for({"slug": "xyz"}, {"query": {"xyz": "brass diya"}})[0], ["brass diya"])
        self.assertEqual(gp.topic_for({"slug": "xyz"})[0], [])

    def test_acceptable_rules(self):
        must = ["clock"]
        self.assertTrue(gp.acceptable(result(1), must)[0])
        self.assertFalse(gp.acceptable(result(1, license="by-sa"), must)[0])
        self.assertFalse(gp.acceptable(result(1, license="by-nc"), must)[0])
        self.assertFalse(gp.acceptable(result(1, width=600), must)[0])
        self.assertFalse(gp.acceptable(result(1, title="Sunset"), must)[0])
        self.assertFalse(gp.acceptable(result(1, url="https://m.media-amazon.com/x.jpg"), must)[0])
        self.assertFalse(gp.acceptable(result(1, mature=True), must)[0])
        self.assertFalse(gp.acceptable(result(1), must, rejected={"id-1"})[0])

    def test_photo_check_no_is_rejected_and_yes_is_kept(self):
        d = gp.load()
        answers = iter([(False, "NO - star cluster"), (True, "YES - wall clock clearly shown")])
        entry, why = gp.find({"slug": "wall-clock-for-living-room"}, d, search_fn=lambda q: [result(1), result(2)],
                             fetch=lambda u: jpeg_bytes(), check=lambda path, subject: next(answers))
        self.assertEqual(entry["id"], "id-2")
        self.assertIn("id-1", d["reject"])
        self.assertTrue((self.tmp / entry["file"]).exists())
        self.assertTrue(entry["checked"].startswith("YES"))

    def test_no_check_available_stores_nothing(self):
        d = gp.load()
        entry, why = gp.find({"slug": "wall-clock-for-living-room"}, d, search_fn=lambda q: [result(1)],
                             fetch=lambda u: jpeg_bytes(), check=lambda path, subject: (None, "claude CLI not installed"))
        self.assertIsNone(entry)
        self.assertEqual(list((self.tmp / "photos").glob("*.jpg")), [])
        self.assertEqual(d["reject"], [])

    def test_text_only_and_unchecked_photos_are_not_used(self):
        d = gp.load()
        d["text_only"] = ["mahadev-keychains"]
        self.assertIsNone(gp.find({"slug": "mahadev-keychains"}, d, search_fn=lambda q: [result(1)])[0])
        f = self.tmp / "photos" / "a.jpg"
        f.parent.mkdir(parents=True)
        f.write_bytes(jpeg_bytes())
        d["photos"]["a"] = {"id": "x", "file": "photos/a.jpg"}
        self.assertIsNone(gp.photo("a", d))
        d["photos"]["a"]["checked"] = "YES - ok"
        self.assertIsNotNone(gp.photo("a", d))

    def test_run_remembers_misses(self):
        guides = [{"slug": "wall-clock-for-living-room"}]
        gp.run(limit=5, guides=guides, search_fn=lambda q: [], fetch=None, sleep=lambda s: None, check=None)
        d = gp.load()
        self.assertIn("wall-clock-for-living-room", d["misses"])
        calls = []
        gp.run(limit=5, guides=guides, search_fn=lambda q: calls.append(q) or [], sleep=lambda s: None)
        self.assertEqual(calls, [])  # not searched again within RETRY_DAYS

    def test_storing_a_guide_photo_keeps_its_variant_photos(self):
        a = gp.store(jpeg_bytes(), "wall-clock--v3", "aaaaaaaa-1")
        b = gp.store(jpeg_bytes(), "wall-clock", "bbbbbbbb-2")
        self.assertTrue(a.exists() and b.exists())
        c = gp.store(jpeg_bytes(), "wall-clock", "cccccccc-3")   # a new photo for the same key replaces only its own
        self.assertTrue(a.exists() and c.exists() and not b.exists())

    def test_credit_line(self):
        self.assertEqual(gp.credit({"title": "Clock", "creator": "Ann", "license": "by", "license_version": "2.0"}),
                         'Photo: "Clock" by Ann, CC BY 2.0')
        self.assertIn("CC0", gp.credit({"title": "Clock", "creator": "", "license": "cc0"}))


class FeedGuides(unittest.TestCase):
    def test_guide_items_are_valid_rss_items_with_credit(self):
        import build_feed as bf
        import guide_images
        tmp = Path(tempfile.mkdtemp())
        (tmp / "guides").mkdir()
        (tmp / "pins" / "g").mkdir(parents=True)
        (tmp / "guides" / "wall-clock-for-living-room.html").write_text("<html></html>")
        (tmp / "pins" / "g" / "wall-clock-for-living-room-abc.jpg").write_bytes(jpeg_bytes(100, 150))
        guide = {"slug": "wall-clock-for-living-room", "h1": "Wall clock for the living room", "desc": "How to pick one.",
                 "published": "2026-11-30", "lang": "en"}
        photo = {"id": "x", "title": "Clock", "creator": "Ann", "license": "by", "license_version": "2.0", "checked": "YES"}
        with mock.patch.object(bf, "SITE", tmp), mock.patch("guide_data.GUIDES", [guide]), \
                mock.patch.object(guide_images, "pin_for", return_value="/pins/g/wall-clock-for-living-room-abc.jpg"), \
                mock.patch.object(gp, "photo", return_value=photo):
            items, n_photo = bf.guide_items()
        self.assertEqual((len(items), n_photo), (1, 1))
        import xml.dom.minidom
        doc = xml.dom.minidom.parseString(f'<rss xmlns:media="http://search.yahoo.com/mrss/">{items[0]}</rss>')
        link = doc.getElementsByTagName("link")[0].firstChild.data
        self.assertTrue(link.startswith("https://goingsocial-deals.netlify.app/guides/wall-clock-for-living-room.html?utm_source=pinterest"))
        desc = doc.getElementsByTagName("description")[0].firstChild.data
        self.assertIn('Photo: "Clock" by Ann, CC BY 2.0', desc)
        self.assertNotRegex(desc.lower(), r"commission|₹")
        self.assertEqual(doc.getElementsByTagName("enclosure")[0].getAttribute("type"), "image/jpeg")


    def test_guide_without_photo_is_not_pinned(self):
        import build_feed as bf
        import guide_images
        tmp = Path(tempfile.mkdtemp())
        (tmp / "guides").mkdir()
        (tmp / "pins" / "g").mkdir(parents=True)
        (tmp / "guides" / "a.html").write_text("<html></html>")
        old = tmp / "pins" / "g" / "a-text.jpg"
        old.write_bytes(jpeg_bytes(100, 150))
        guide = {"slug": "a", "h1": "A", "desc": "d", "published": "2026-11-30"}
        with mock.patch.object(bf, "SITE", tmp), mock.patch("guide_data.GUIDES", [guide]), \
                mock.patch.object(guide_images, "pin_for", return_value="/pins/g/a-text.jpg"), \
                mock.patch.object(gp, "photo", return_value=None):
            items, n_photo = bf.guide_items()
        self.assertEqual(items, [])
        self.assertFalse(old.exists())


class PinPlan(unittest.TestCase):
    def test_guide_gets_three_pins_days_apart_and_categories_one_per_day(self):
        import pin_plan
        g = {"slug": "wall-clock-for-living-room", "h1": "Wall clock guide", "desc": "d", "published": "2026-12-02",
             "faq": [("Which size?", "Measure the wall."), ("Which wall?", "North or east."), ("Third?", "x")]}
        ts = pin_plan.guide_targets([g])
        self.assertEqual([t["key"] for t in ts], ["wall-clock-for-living-room", "wall-clock-for-living-room--v2",
                                                  "wall-clock-for-living-room--v3"])
        self.assertEqual([str(t["release"]) for t in ts], ["2026-12-02", "2026-12-05", "2026-12-08"])
        self.assertEqual(ts[1]["image_title"], "Which size?")
        self.assertTrue(all(t["path"] == "/guides/wall-clock-for-living-room.html" for t in ts))
        cats = pin_plan.category_targets()
        self.assertTrue(cats and cats[0]["key"] == "cat-shiv-ji-ki-painting-aur-murti" and cats[0]["lang"] == "hi")
        self.assertEqual(len({t["release"] for t in cats}), len(cats))   # one category pin per day

    def test_feed_holds_back_pins_until_their_day(self):
        import build_feed as bf
        import guide_images
        tmp = Path(tempfile.mkdtemp())
        (tmp / "guides").mkdir()
        (tmp / "pins" / "g").mkdir(parents=True)
        (tmp / "guides" / "a.html").write_text("<html></html>")

        def draw(k, *a, **kw):   # stands in for guide_images.pin_for: draws the pin file on demand
            f = tmp / "pins" / "g" / f"{k}-0123abcd.jpg"
            f.write_bytes(jpeg_bytes(100, 150))
            return f"/pins/g/{f.name}"
        guide = {"slug": "a", "h1": "A", "desc": "d", "published": "2026-12-01", "faq": [("Q1?", "A1")]}
        photo = {"id": "x", "title": "T", "creator": "", "license": "cc0", "checked": "YES"}
        with mock.patch.object(bf, "SITE", tmp), mock.patch("guide_data.GUIDES", [guide]), \
                mock.patch.object(guide_images, "pin_for", side_effect=draw), \
                mock.patch.object(gp, "photo", return_value=photo):
            early, _ = bf.guide_items(today=dt.date(2026, 12, 2))
            later, _ = bf.guide_items(today=dt.date(2026, 12, 4))
        self.assertEqual(len(early), 1)
        self.assertEqual(len(later), 2)
        self.assertIn("gs-pin-a--v2", later[0])
        self.assertIn("<title>Q1?</title>", later[0])


class FacebookPins(unittest.TestCase):
    def test_facebook_posts_are_photo_pins_with_disclosure_and_link(self):
        import meta_publish as mp
        items = mp.items_from_pins(dt.date(2026, 12, 1))
        self.assertTrue(items)
        for it in items:
            self.assertRegex(it["image_url"], r"^https://goingsocial-deals\.netlify\.app/pins/g/.+\.jpg$")
            self.assertIn("#ad · affiliate link", it["fb_caption"])
            self.assertIn("utm_source=facebook", it["fb_caption"])
            self.assertNotRegex(it["fb_caption"].lower(), r"commission|₹")
            self.assertFalse(it["ig_ok"])            # @formless.realm_ is posted by the owner, not by this adapter
        res = mp.publish_day(dt.date(2026, 12, 1), "pins")
        self.assertTrue(all(r["status"] in ("disabled", "skipped") for r in res))   # Meta switches are off


class NoTextOnlyVideos(unittest.TestCase):
    def test_branded_text_card_shorts_are_refused_even_when_unpaused(self):
        import auto_video_shorts as avs
        import gs_common as gs
        with mock.patch.object(gs, "shorts_paused", lambda env_fn=None: False), \
                mock.patch.object(avs, "ffmpeg_path", side_effect=AssertionError("must not render")):
            self.assertEqual(avs.main(["--mode", "branded", "--limit", "1", "--upload"]), 0)
        wf = (ROOT / ".github" / "workflows" / "summary.yml").read_text()
        self.assertNotIn("--mode branded", wf)


class PinActivity(unittest.TestCase):
    RSS = ("<rss><channel><item><title>Pin A</title><pubDate>Mon, 30 Nov 2026 13:45:38 GMT</pubDate></item>"
           "<item><title>Pin B</title><pubDate>Sun, 29 Nov 2026 10:00:00 GMT</pubDate></item></channel></rss>")

    def opener(self, body):
        class R(io.BytesIO):
            status = 200
            headers = {"Content-Type": "text/xml"}

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False
        return lambda req, timeout=30: R(body.encode())

    def test_counts_and_warns_when_feed_has_newer_items_but_no_new_pins(self):
        now = dt.datetime(2026, 12, 5, tzinfo=dt.timezone.utc)
        newer = [{"pubdate": dt.datetime(2026, 12, 2, tzinfo=dt.timezone.utc)}]
        out = fc.pinterest_activity(newer, opener=self.opener(self.RSS), now=now)
        self.assertEqual(out["pins_listed"], 2)
        self.assertEqual(out["latest_pin"], "2026-11-30T13:45:38+00:00")
        self.assertIn("warning", out)
        ok = fc.pinterest_activity([], opener=self.opener(self.RSS), now=dt.datetime(2026, 12, 1, tzinfo=dt.timezone.utc))
        self.assertNotIn("warning", ok)


class CommunityWording(unittest.TestCase):
    def test_commission_word_is_rejected_and_stored_drafts_are_clean(self):
        d = {"platform": "quora", "kind": None, "text": ("A practical answer about choosing a wall clock for a living room. "
             "Pick a size that suits the wall and a silent movement. We may earn a commission.") * 2}
        ok, why, _ = cc.validate_draft(d)
        self.assertFalse(ok)
        items = json.loads((ROOT / "data" / "community" / "items.json").read_text())
        for it in (items.values() if isinstance(items, dict) else items):
            self.assertNotRegex((it.get("draft") or "").lower(), "commission", it.get("id"))


if __name__ == "__main__":
    unittest.main()
