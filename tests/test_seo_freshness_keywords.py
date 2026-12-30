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
import build_site  # noqa: E402
import gs_common as gs  # noqa: E402
import keyword_discover as kd  # noqa: E402


class ContentDate(unittest.TestCase):
    def test_date_moves_only_when_content_changes(self):
        with tempfile.TemporaryDirectory() as d:
            fake = Path(d) / "x" / "build_site.py"
            with mock.patch.object(build_site, "__file__", str(fake)):
                (Path(d) / "data" / "seo").mkdir(parents=True)
                a = build_site.content_date("k", {"t": 1}, today=dt.date(2026, 12, 1))
                b = build_site.content_date("k", {"t": 1}, today=dt.date(2026, 12, 9))
                c = build_site.content_date("k", {"t": 2}, today=dt.date(2026, 12, 9))
        self.assertEqual((a, b, c), ("2026-12-01", "2026-12-01", "2026-12-09"))


class LastmodPayload(unittest.TestCase):
    CARD = '<article class="pcard" id="A" data-key="%s" data-score="%d"><h3>%s</h3></article>'

    def page(self, text, key="B1", score=1, checked="23 Dec 2026"):
        return (f"<nav>99</nav><main><h1>{text}</h1><p>47 picks, updated 2026-12-29</p>"
                f"<dl><dt>Listing checked</dt><dd>{checked}</dd></dl>{self.CARD % (key, score, key)}</main>")

    def test_reshuffled_cards_and_dates_are_not_a_change(self):
        f = build_site.lastmod_payload
        a = self.page("Shivling guide")
        b = self.page("Shivling guide", "B2", 9, "30 Dec 2026").replace("47 picks", "53 picks").replace("-29", "-30")
        for p in ("guides/x.html", "p/x.html"):
            self.assertEqual(f(p, a), f(p, b))
        no_date = a.replace("<dt>Listing checked</dt><dd>23 Dec 2026</dd>", "")
        self.assertEqual(f("p/x.html", a), f("p/x.html", no_date))

    def test_new_words_or_new_products_on_a_listing_page_are_a_change(self):
        f = build_site.lastmod_payload
        self.assertNotEqual(f("guides/x.html", self.page("Old")), f("guides/x.html", self.page("New")))
        self.assertNotEqual(f("car.html", self.page("Car", "B1")), f("car.html", self.page("Car", "B2")))
        self.assertEqual(f("car.html", self.page("Car", "B1", 1)), f("car.html", self.page("Car", "B1", 5)))


class KeywordDiscover(unittest.TestCase):
    def test_filters_price_and_photo_queries_and_adds_cluster_with_evidence(self):
        self.assertFalse(kd.keep("room heater price"))
        self.assertFalse(kd.keep("ganesh ji ki murti photo"))
        self.assertFalse(kd.keep("heater under 2000"))
        self.assertTrue(kd.keep("room heater for bedroom"))
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "data" / "seo").mkdir(parents=True)
            ev = root / "data" / "seo" / "ev.json"
            ev.write_text(json.dumps({"suggestions": {}}))
            km = root / "data" / "seo" / "km.json"
            km.write_text(json.dumps({"evidence_file": "data/seo/ev.json", "clusters": []}))

            def opener(req, timeout=0):
                q = req.full_url
                return io.BytesIO(json.dumps(["q", ["room heater for bedroom", "room heater for baby", "room heater price",
                                                   "room heater for big room", "room heater for winter"]]).encode())
            with mock.patch.object(kd, "MAP", km), mock.patch.object(gs, "ROOT", root), \
                 mock.patch.object(kd, "SEEDS", [("room-heater", "high", ["room heater for"])]):
                out = kd.run(opener=lambda r, timeout=0: opener(r), sleep=lambda s: None, today=dt.date(2026, 12, 1))
            self.assertEqual(out["added_clusters"], ["room-heater"])
            c = json.loads(km.read_text())["clusters"][0]
            self.assertNotIn("room heater price", c["queries"])
            self.assertIn("room heater for bedroom", json.loads(ev.read_text())["suggestions"]["room heater for"])



class BuiltSiteSeoFiles(unittest.TestCase):
    """Checks on the committed build output (deals-site/)."""
    SITE = ROOT / "deals-site"

    def test_robots_allows_ai_answer_crawlers_and_lists_sitemap(self):
        r = (self.SITE / "robots.txt").read_text()
        for bot in ("OAI-SearchBot", "PerplexityBot", "ClaudeBot", "Bingbot", "Google-Extended"):
            self.assertIn(f"User-agent: {bot}", r)
        self.assertNotIn("Disallow: /\n", r)
        self.assertIn("Sitemap: https://goingsocial-deals.netlify.app/sitemap.xml", r)

    def test_llms_files_list_guides_without_prices(self):
        short = (self.SITE / "llms.txt").read_text()
        full = (self.SITE / "llms-full.txt").read_text()
        self.assertIn("/guides/", short)
        self.assertIn("URL: https://goingsocial-deals.netlify.app/guides/", full)
        # buying guides never state product prices (the fake-discount explainer uses worked ₹ examples, which is fine)
        for part in full.split("\n---\n"):
            if "URL: https://goingsocial-deals.netlify.app/guides/" in part:
                self.assertNotIn("₹", part, part[:120])
        self.assertNotIn("commission", full.lower())

    def test_sitemap_has_lastmod_and_guide_images(self):
        sm = (self.SITE / "sitemap.xml").read_text()
        self.assertEqual(sm.count("<url>"), sm.count("<lastmod>"))
        self.assertIn("<image:loc>https://goingsocial-deals.netlify.app/assets/og/guides/", sm)


if __name__ == "__main__":
    unittest.main()
