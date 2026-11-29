"""Wishlink import: owner-supplied exports only, exact links kept, icons rejected, no duplicates. Offline."""
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import wishlink_import as wl  # noqa: E402

LINK1 = "https://www.wishlink.com/share/abc123?utm_source=ig&ref=Formless_Realm"
LINK2 = "https://wishlink.com/share/frame9/"
EXPORT = (
    "Product Name,Wishlink Link,Merchant URL,Affiliate Platform,Content Type,Image\n"
    f'"Brass Shiva Trishul with Damru, 6 inch",{LINK1},https://www.amazon.in/dp/B0TEST0001?th=1,Amazon,Instagram Reel,'
    "https://images.wishlink.com/alabaster/creator-master/insta_reel.png\n"
    f'"Lord Shiva Framed Canvas Painting",{LINK2},https://www.amazon.in/gp/product/B0TEST0002,Amazon,Instagram Story,'
    "https://images.wishlink.com/alabaster/creator-master/insta_story.png\n"
    '"Mystery gadget",https://www.wishlink.com/share/zzz,,Amazon,Post,\n'
    '"Not our link",https://www.amazon.in/dp/B0TEST0009,,Amazon,Post,\n'
)


class TestWishlinkImport(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.inbox = self.tmp / "inbox"
        self.inbox.mkdir()
        (self.inbox / "export.csv").write_text(EXPORT, encoding="utf-8")
        self.products = self.tmp / "products.json"
        self.products.write_text(json.dumps([{"asin": "B0EXIST001", "title": "Existing Shiva idol", "category": "Devotional",
                                              "blurb": "x", "store": "amazon"}]))
        self.seeds = self.tmp / "seeds.json"
        self.seeds.write_text("[]")
        self.registry = self.tmp / "registry.json"
        self.reports = self.tmp / "reports"

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def go(self, **kw):
        return wl.run(registry_path=self.registry, products_path=self.products, inbox=self.inbox, seeds=self.seeds,
                      reports=self.reports, today="2026-11-29", **kw)

    def prods(self):
        return json.loads(self.products.read_text())

    def test_import_publishes_valid_rows_with_exact_links(self):
        s = self.go()
        self.assertEqual((s["read"], s["published"], s["invalid"]), (4, 2, 2))
        new = [p for p in self.prods() if p.get("store") == "wishlink"]
        self.assertEqual([p["url"] for p in new], [LINK1, LINK2])        # byte-for-byte, params + trailing slash kept
        self.assertEqual([p["asin"] for p in new], ["B0TEST0001", "B0TEST0002"])  # from the amazon.in URL
        for p in new:
            self.assertEqual((p["network"], p["merchant"], p["source"]), ("wishlink", "amazon", "wishlink:formless.realm"))
            self.assertNotIn("amazon.in", p["url"])
            self.assertNotIn("image_url", p)
        self.assertTrue((self.reports / "2026-11-29.md").exists())

    def test_content_type_icons_are_never_product_images(self):
        self.go()
        reg = json.loads(self.registry.read_text())
        for rec in reg.values():
            if rec["image_url_reported"]:
                self.assertIsNone(rec["image_url"])
                self.assertIn("content-type icon", rec["image_status"])
        self.assertEqual(wl.image_decision("https://images.wishlink.com/alabaster/creator-master/insta_reel.png")[0], None)
        self.assertEqual(wl.image_decision("https://example.com/photo.jpg")[0], None)  # no reuse permission

    def test_invalid_rows_are_reported_not_published(self):
        self.go()
        reg = json.loads(self.registry.read_text())
        by_name = {r["name"]: r for r in reg.values()}
        self.assertIn("needs_asin", " ".join(by_name["Mystery gadget"]["reasons"]))
        self.assertIn("needs_category", " ".join(by_name["Mystery gadget"]["reasons"]))
        self.assertIn("not an https wishlink.com link", " ".join(by_name["Not our link"]["reasons"]))
        self.assertNotIn("B0TEST0009", [p.get("asin") for p in self.prods()])

    def test_dedupe_by_asin_keeps_existing_listing(self):
        (self.inbox / "export.csv").write_text(
            "Product Name,Wishlink Link,ASIN,Affiliate Platform\n"
            "Existing Shiva idol again,https://www.wishlink.com/share/dup1,B0EXIST001,Amazon\n", encoding="utf-8")
        s = self.go()
        self.assertEqual((s["published"], s["duplicate"]), (0, 1))
        self.assertEqual(len(self.prods()), 1)
        self.assertEqual(self.prods()[0]["store"], "amazon")

    def test_rerun_is_idempotent(self):
        self.go()
        before = self.products.read_text()
        s = self.go()
        self.assertEqual((s["published"], s["new"]), (0, 0))
        self.assertEqual(s["unchanged"], 2)
        self.assertEqual(self.products.read_text(), before)

    def test_dry_run_writes_nothing(self):
        s = self.go(dry_run=True)
        self.assertEqual(s["published"], 2)
        self.assertFalse(self.registry.exists())
        self.assertEqual(len(self.prods()), 1)

    def test_owner_seeds_are_a_source(self):
        (self.inbox / "export.csv").unlink()
        self.seeds.write_text(json.dumps([{"store": "wishlink", "asin": "B0SEED0001", "url": "https://www.wishlink.com/share/s1",
                                           "title": "SAF Shiva Paintings Set of Five with Frames", "category": "Shiva Paintings",
                                           "blurb": "A framed set."},
                                          {"store": "amazon", "asin": "B0SEED0002", "title": "ignored"}]))
        s = self.go()
        self.assertEqual(s["published"], 1)
        p = self.prods()[-1]
        self.assertEqual((p["url"], p["category"], p["blurb"]), ("https://www.wishlink.com/share/s1", "Shiva Paintings", "A framed set."))

    def test_category_mapping(self):
        self.assertEqual(wl.category_of("Ganesha Idol for Car Dashboard"), "Car Dashboard Idols")
        self.assertEqual(wl.category_of("Lord Shiva Canvas Painting with Frame"), "Shiva Paintings")
        self.assertEqual(wl.category_of("Radha Krishna Wall Painting"), "Deity Paintings")
        self.assertEqual(wl.category_of("Brass Trishul with Damru"), "Devotional")
        self.assertEqual(wl.category_of("Sandalwood Agarbatti 100 sticks"), "Devotional")
        self.assertEqual(wl.category_of("Mahadev Keychain"), "Keychains")
        self.assertEqual(wl.category_of("Bluetooth speaker"), "")              # never guessed
        self.assertEqual(wl.category_of("anything", "Home Decor"), "Home Decor")  # a valid given category wins

    def test_artwork_relevance(self):
        items = [{"title": "Brass Shiva Trishul"}, {"title": "SAF Lord Shiva Framed Painting"},
                 {"title": "Sandalwood Agarbatti"}, {"title": "Bluetooth speaker"}, {"title": "Ganesha car idol"}]
        names = lambda text: [p["title"] for p in wl.match_products(text, items)]  # noqa: E731
        self.assertEqual(names("Mahadev in meditation, AI art"), ["Brass Shiva Trishul", "SAF Lord Shiva Framed Painting"])
        self.assertEqual(names("Evening aarti with diya"), ["Sandalwood Agarbatti"])
        self.assertEqual(names("Sunset over the sea"), [])                    # nothing unrelated is attached

    def test_link_key_normalises_only_for_dedupe(self):
        self.assertEqual(wl.link_key("https://www.wishlink.com/share/abc/"), wl.link_key("https://wishlink.com/share/abc"))
        self.assertNotEqual(wl.link_key("https://wishlink.com/share/abc?x=1"), wl.link_key("https://wishlink.com/share/abc"))


if __name__ == "__main__":
    unittest.main()
