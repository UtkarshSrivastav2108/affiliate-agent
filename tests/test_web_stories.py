import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import guide_data  # noqa: E402
import site_layout as L  # noqa: E402
import web_stories as ws  # noqa: E402

GUIDE = {"lang": "hi", "slug": "test-guide", "h1": "शिव जी की पेंटिंग कहाँ लगाएं: दिशा और साइज़", "title": "शिव जी की पेंटिंग कहाँ लगाएं",
         "desc": "टेस्ट गाइड।", "published": "2026-12-01",
         "intro": "महादेव की पेंटिंग घर में सबसे ज़्यादा लगाई जाने वाली तस्वीरों में से एक है। सही दीवार चुनें। " * 3,
         "choose": [["पहले दीवार नापें।", "सोफे के ऊपर पेंटिंग उसकी चौड़ाई की दो-तिहाई हो।"], ["ऊँचाई।", "बीच वाला हिस्सा 150 सेमी पर।"],
                    ["तीसरी टिप।", "यह स्टोरी में नहीं आएगी।"]],
         "faq": [["किस दिशा में लगाएं?", "वास्तु की किताबें उत्तर या उत्तर-पूर्व बताती हैं। यह परंपरा है, नियम नहीं।"],
                 ["बेडरूम में लगा सकते हैं?", "कई परिवार लगाते हैं, कई नहीं।"]]}


class FakePhotos:
    def __init__(self, file, n=2):
        self.d = {"photos": {k: {"id": f"id-{i}", "file": str(file), "checked": "YES", "license": "by", "license_version": "2.0",
                                 "license_url": "https://creativecommons.org/licenses/by/2.0/", "creator": "someone",
                                 "landing": "https://example.org/p", "title": "A photo", "subject": "a Shiva painting"}
                             for i, k in enumerate(["test-guide", "test-guide--v2"][:n])}}

    def load(self):
        return self.d

    def photo(self, key, d):
        return d["photos"].get(key)


class WebStoriesTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        from PIL import Image
        self.photo = self.tmp / "photo.jpg"
        Image.new("RGB", (1000, 1400), (120, 90, 60)).save(self.photo)
        self.site = self.tmp / "site"

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_pages_are_short_and_informative(self):
        pages = ws.pages_for(GUIDE)
        kinds = [k for k, _, _ in pages]
        self.assertEqual(kinds, ["cover", "text", "tip", "tip", "faq", "faq", "end"])   # only 2 tips, 2 FAQs
        for k, a, b in pages:
            self.assertLessEqual(len(a) + len(b) if k == "faq" else len(b), ws.PAGE_MAX, (k, b))
        self.assertTrue(pages[1][2].endswith("।"))           # whole sentences, not a mid-word cut
        self.assertIn("परंपरा है, नियम नहीं", pages[4][2])   # honest note survives the length limit

    def test_short_cuts_long_sentence_at_word(self):
        s = ws.short("word " * 80, 50)
        self.assertLessEqual(len(s), 50)
        self.assertTrue(s.endswith("…"))

    def test_story_is_amp_without_store_links_and_credits_photos(self):
        path = ws.write(GUIDE, self.site, gp=FakePhotos(self.photo))
        self.assertEqual(path, "/stories/test-guide.html")
        t = (self.site / "stories" / "test-guide.html").read_text()
        self.assertTrue(ws.is_amp(t))
        self.assertIn(f'<link rel="canonical" href="{L.SITE_URL}/stories/test-guide.html">', t)
        self.assertIn('publisher-logo-src="', t)
        self.assertIn('poster-portrait-src="', t)
        self.assertNotRegex(t, r"amazon\.|wishlink|amzn\.|₹")          # not overly commercial: no store links, no prices
        self.assertNotIn("<script>", t)                                  # AMP: no custom scripts
        self.assertIn('<amp-story-page-outlink layout="nodisplay"><a href="/guides/test-guide.html">', t)
        self.assertIn("CC BY 2.0", t)
        self.assertEqual(t.count("<amp-story-page "), 7)
        imgs = sorted(p.name for p in (self.site / "stories" / "img").glob("*.jpg"))
        self.assertEqual(len(imgs), 3)                                   # 2 backgrounds + 1 poster (first photo)
        from PIL import Image
        bg = [p for p in imgs if not p.endswith("-poster.jpg")][0]
        self.assertEqual(Image.open(self.site / "stories" / "img" / bg).size, (ws.W, ws.H))
        poster = [p for p in imgs if p.endswith("-poster.jpg")][0]
        w, h = Image.open(self.site / "stories" / "img" / poster).size
        self.assertEqual((w * 4, h * 3), (w * 4, w * 4))                   # 3:4
        self.assertGreaterEqual(w, 640)

    def test_small_photo_is_never_stretched(self):
        from PIL import Image
        small = self.tmp / "small.jpg"
        Image.new("RGB", (400, 200), (255, 0, 0)).save(small)
        ws.write(GUIDE, self.site, gp=FakePhotos(small, n=1))
        bg = [p for p in (self.site / "stories" / "img").glob("*.jpg") if not p.name.endswith("-poster.jpg")][0]
        im = Image.open(bg).convert("RGB")
        red = sum(1 for x in range(0, ws.W, 4) if im.getpixel((x, 300))[0] > 200 and im.getpixel((x, 300))[1] < 60)
        self.assertLessEqual(red * 4, 400 * ws.MAX_UPSCALE + 8)          # drawn at most 1.25x wide

    def test_no_photo_no_story_and_cleanup(self):
        ws.write(GUIDE, self.site, gp=FakePhotos(self.photo))
        self.assertIsNone(ws.write(GUIDE, self.site, gp=SimpleNamespace(load=lambda: {"photos": {}}, photo=lambda k, d: None)))
        self.assertFalse((self.site / "stories" / "test-guide.html").exists())
        gone = ws.cleanup(self.site, keep=set())
        self.assertEqual(list((self.site / "stories" / "img").glob("*.jpg")), [])
        self.assertTrue(gone)

    def test_layout_and_analytics_injectors_leave_stories_alone(self):
        import analytics_tags
        ws.write(GUIDE, self.site, gp=FakePhotos(self.photo))
        f = self.site / "stories" / "test-guide.html"
        before = f.read_text()
        L.inject_layout(self.site, [("Home", "/")])
        analytics_tags.inject(self.site, analytics_tags.config(lambda k: {"GA4_MEASUREMENT_ID": "G-TEST123"}.get(k, "")))
        import build_site
        build_site.inject_snippets(self.site)
        self.assertEqual(f.read_text(), before)

    def test_link_from_guide_only_when_story_exists(self):
        self.assertEqual(ws.link_html(GUIDE, self.site), "")
        ws.write(GUIDE, self.site, gp=FakePhotos(self.photo))
        self.assertIn('href="/stories/test-guide.html"', ws.link_html(GUIDE, self.site))

    def test_real_guides_build_text(self):
        for g in guide_data.GUIDES:
            pages = ws.pages_for(g)
            self.assertEqual(pages[0][0], "cover")
            self.assertLess(len(g.get("title") or g["h1"]), 90)            # Google: titles under 90 characters
            over = sum(1 for k, a, b in pages if len(b) + (len(a) if k == "faq" else 0) > ws.PAGE_MAX)
            self.assertEqual(over, 0, g["slug"])


if __name__ == "__main__":
    unittest.main()


class SeoAgentLeavesStoriesAlone(unittest.TestCase):
    """1 Dec 2026: the SEO agent shortened story titles to equal their guides' and blocked the deploy gate."""

    def test_overrides_never_touch_amp_pages(self):
        import json
        import seo_overrides
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: shutil.rmtree(tmp, ignore_errors=True))
        (tmp / "stories").mkdir()
        amp = '<!doctype html>\n<html ⚡ lang="en">\n<head><title>Guide – Web Story</title></head><body></body></html>\n'
        (tmp / "stories" / "g.html").write_text(amp)
        ov = tmp / "overrides.json"
        ov.write_text(json.dumps({"pages": {"stories/g.html": {"title": "Guide | Going Social Deals"}}, "img_alt": {"x": "y"}}))
        self.assertEqual(seo_overrides.apply(tmp, ov), {})
        self.assertEqual((tmp / "stories" / "g.html").read_text(), amp)

    def test_site_audit_findings_on_stories_are_dropped(self):
        import json
        import seo_agent
        findings = {"findings": [
            {"severity": "warning", "page": "stories/a.html", "check": "title", "detail": "title 69 chars"},
            {"severity": "error", "page": "guides/a.html, stories/a.html", "check": "duplicate-title", "detail": "same"},
            {"severity": "warning", "page": "guides/b.html", "check": "title", "detail": "title 70 chars"}]}
        runner = lambda cmd: SimpleNamespace(returncode=0, stderr="", stdout=json.dumps(findings) if "site_audit" in " ".join(map(str, cmd)) else "{}")
        pages = [i["page"] for i in seo_agent.site_issues(runner) if i["source"] == "site_audit"]
        self.assertNotIn("stories/a.html", " ".join(pages))
        self.assertIn("guides/b.html", pages)
        self.assertIn("guides/a.html", pages)
