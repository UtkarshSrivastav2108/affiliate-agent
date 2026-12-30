import json
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import build_site  # noqa: E402
import guide_data  # noqa: E402
import site_layout as L  # noqa: E402

PRODUCTS = json.loads((ROOT / "data" / "products.json").read_text())
BANNED = re.compile(r"₹|\bRs\.?\b|commission|\bcheapest\b|\bbest price\b|\b\d(\.\d)? ?stars?\b|\breviews?\b|guarantee", re.I)


class CatalogGuides(unittest.TestCase):
    def test_every_guide_has_valid_fields(self):
        slugs = [g["slug"] for g in guide_data.GUIDES]
        self.assertEqual(len(slugs), len(set(slugs)))
        for g in guide_data.GUIDES:
            with self.subTest(g["slug"]):
                self.assertRegex(g["slug"], r"^[a-z0-9-]+$")
                self.assertLessEqual(len(f"{g['title']} | {L.NAME}"), 60)
                self.assertTrue(70 <= len(g["desc"]) <= 155, len(g["desc"]))
                self.assertGreaterEqual(len(g["picks"]), guide_data.MIN_PICKS)
                self.assertGreaterEqual(len(g["faq"]), 3)
                self.assertGreaterEqual(len(g["choose"]), 3)
                self.assertRegex(g["published"], r"^\d{4}-\d\d-\d\d$")
                for page in g["link_from"]:
                    self.assertIn((f"/guides/{g['slug']}.html", g["link_label"]), build_site.CATEGORY_GUIDES[page])

    def test_no_prices_ratings_or_commission_wording(self):
        for g in guide_data.GUIDES:
            text = json.dumps({k: v for k, v in g.items() if k != "slug"}, ensure_ascii=False)
            import guide_writer
            text = guide_writer.NEGATED.sub(" ", text)  # "not guaranteed" disclaimers are allowed
            # the cash-gift FAQ names customary shagun amounts in words ("rupees"); no product price anywhere
            with self.subTest(g["slug"]):
                self.assertIsNone(BANNED.search(text), BANNED.search(text))

    def test_picks_are_in_the_live_catalogue_today(self):
        live = {build_site.pkey(p) for p in PRODUCTS}
        for g in guide_data.GUIDES:
            listed = [a for a, *_ in g["picks"] if a in live]
            with self.subTest(g["slug"]):
                self.assertGreaterEqual(len(listed), guide_data.MIN_PICKS)

    def test_written_only_with_enough_products_and_removed_otherwise(self):
        g = guide_data.GUIDES[0]
        want = [a for a, *_ in g["picks"]]
        prods = [p for p in PRODUCTS if build_site.pkey(p) in want]
        with tempfile.TemporaryDirectory() as d:
            site = Path(d)
            nav = build_site.build_nav(prods)
            path = build_site.catalog_guide(g, prods, "tag-21", nav, site=site)
            self.assertEqual(path, f"/guides/{g['slug']}.html")
            page = (site / "guides" / f"{g['slug']}.html").read_text()
            self.assertIn(f"<title>{g['title']}", page.replace("&amp;", "&"))
            self.assertEqual(page.count("<h1"), 1)
            self.assertIn('"@type": "FAQPage"', page.replace('"@type":"FAQPage"', '"@type": "FAQPage"'))
            self.assertEqual(len(re.findall(r'<tr><th scope="row"><a href="#p-[A-Z0-9]{10}">', page)), len(prods))
            self.assertIn("tag=tag-21", page)
            self.assertNotIn("commission", page.split("<footer")[0].lower())
            self.assertIsNone(build_site.catalog_guide(g, prods[:guide_data.MIN_PICKS - 1], "tag-21", nav, site=site))
            self.assertFalse((site / "guides" / f"{g['slug']}.html").exists())


    def test_paired_guides_carry_the_same_hreflang_set(self):
        site = Path(tempfile.mkdtemp())
        try:
            (site / "guides").mkdir()
            en, hi = "car-dashboard-idols", "car-dashboard-par-bhagwan-ki-murti"
            (site / "guides" / f"{en}.html").write_text("x")
            self.assertEqual(build_site.guide_alternates(en, "en", site), "")      # the other page does not exist yet
            (site / "guides" / f"{hi}.html").write_text("x")
            tags = build_site.guide_alternates(en, "en", site)
            self.assertEqual(tags, build_site.guide_alternates(hi, "hi", site))    # one-sided hreflang is ignored
            self.assertIn(f'hreflang="en-IN" href="{L.SITE_URL}/guides/{en}.html"', tags)
            self.assertIn(f'hreflang="hi-IN" href="{L.SITE_URL}/guides/{hi}.html"', tags)
        finally:
            shutil.rmtree(site, ignore_errors=True)

    def test_hindi_guide_marks_page_language(self):
        g = next(x for x in guide_data.GUIDES if x.get("lang") == "hi")
        want = [a for a, *_ in g["picks"]]
        prods = [p for p in PRODUCTS if build_site.pkey(p) in want]
        with tempfile.TemporaryDirectory() as d:
            build_site.catalog_guide(g, prods, "tag-21", build_site.build_nav(prods), site=Path(d))
            page = (Path(d) / "guides" / f"{g['slug']}.html").read_text()
            self.assertIn('<html lang="hi-IN">', page)
            self.assertIn('"inLanguage": "hi-IN"', page.replace('"inLanguage":"hi-IN"', '"inLanguage": "hi-IN"'))
            self.assertIn("अक्सर पूछे जाने वाले सवाल", page)


if __name__ == "__main__":
    unittest.main()
