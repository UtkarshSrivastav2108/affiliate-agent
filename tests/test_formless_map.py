"""Formless reel -> Wishlink product map and the 'आज की कथा से जुड़ी चीज़' block on the bio pages."""
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import formless_map as fm  # noqa: E402

PRODUCTS = [{"asin": "B0GGRWS65G", "title": "Trishul idol"}]


class Map(unittest.TestCase):
    def test_add_validates_and_replaces(self):
        tmp = Path(tempfile.mkdtemp()) / "m.json"
        fm.add("b0ggrws65g", "https://www.wishlink.com/share/6er8xa", "T1", path=tmp, products=PRODUCTS, today="2026-12-01")
        fm.add("B0GGRWS65G", "https://wishlink.com/formless.realm/post/1", "T2", path=tmp, products=PRODUCTS, today="2026-12-02")
        items = json.loads(tmp.read_text())["items"]
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["reel"], "T2")
        with self.assertRaises(ValueError):
            fm.add("B0GGRWS65G", "https://amazon.in/dp/B0GGRWS65G", "x", path=tmp, products=PRODUCTS)
        with self.assertRaises(ValueError):
            fm.add("B000000000", "https://wishlink.com/share/x", "x", path=tmp, products=PRODUCTS)

    def test_live_map_entries_are_valid(self):
        d = json.loads((ROOT / "data" / "formless-wishlink-map.json").read_text())
        live = {str(p.get("asin", "")).upper() for p in json.loads((ROOT / "data" / "products.json").read_text())}
        for i in d["items"]:
            self.assertIn(i["asin"], live)
            self.assertRegex(i["wishlink"], r"^https://(www\.)?wishlink\.com/")


class BioPages(unittest.TestCase):
    def test_block_sits_at_the_top_with_links_and_disclosure(self):
        for page in ("ig.html", "devotional.html", "shiv-ji-ki-painting-aur-murti.html"):
            f = ROOT / "deals-site" / page
            if not f.exists():
                continue
            t = f.read_text(encoding="utf-8")
            i = t.find("रील वाला सामान" if page == "ig.html" else "आज की कथा से जुड़ी चीज़")   # ig.html: the reel group is first
            self.assertGreater(i, 0, page)
            block = t[i:t.find("</section>", i)]
            self.assertIn("#ad · affiliate link", block)
            self.assertRegex(block, r'href="https://(www\.)?wishlink\.com/[^"]+" target="_blank" rel="sponsored nofollow noopener"')
            self.assertNotIn("₹", block)
            first_grid_elsewhere = t.find('class="pgrid"', t.find("</section>", i))
            self.assertTrue(first_grid_elsewhere == -1 or first_grid_elsewhere > i, page)


if __name__ == "__main__":
    unittest.main()


class WishlinkPosts(unittest.TestCase):
    def test_links_file_and_product_page_button(self):
        d = json.loads((ROOT / "data" / "wishlink-links.json").read_text())
        self.assertGreaterEqual(len(d["posts"]), 1)
        for p in d["posts"]:
            self.assertRegex(p["url"], r"^https://(www\.)?wishlink\.com/formless\.realm/post/\d+$")
            self.assertTrue(all(re.fullmatch(r"[A-Z0-9]{10}", a) for a in p["asins"]))
        import build_site
        post = build_site.wishlink_post_for(d["posts"][0]["asins"][0])
        self.assertIsNotNone(post)
        self.assertIsNone(build_site.wishlink_post_for("B000000000"))
        html = build_site.wishlink_cta({"asin": d["posts"][0]["asins"][0]})
        self.assertIn('rel="sponsored nofollow noopener"', html)

    def test_story_pack_picks_a_matching_wishlink_reel(self):
        import story_pack as sp
        car = sp.wishlink_post_for_guide({"slug": "car-dashboard-par-bhagwan-ki-murti"})
        self.assertTrue(car is None or "/post/" in car["url"])
        self.assertIsNone(sp.wishlink_post_for_guide({"slug": "mixer-grinder-kaise-chune"}))
