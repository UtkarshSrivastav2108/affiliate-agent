"""Product image resolver + card rendering: missing/invalid images, wrong mappings, broken paths,
load-failure fallbacks, and products excluded when no valid image exists. No network."""
import json
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import product_images as pi  # noqa: E402
import build_site  # noqa: E402

PNG = b"\x89PNG\r\n\x1a\n" + b"\0" * 2000


def prod(asin, title="Pigeon Amaze Plus Electric Kettle 1.5 L", cat="Home & Kitchen", **kw):
    return {"asin": asin, "title": title, "category": cat, "blurb": "x", "store": "amazon", **kw}


class Base(unittest.TestCase):
    def setUp(self):
        self.site = Path(tempfile.mkdtemp())
        (self.site / "pins" / "p").mkdir(parents=True)
        self.p = [mock.patch.object(pi, "MAP", self.site / "map.json"), mock.patch.object(pi, "REPORT", self.site / "missing.md")]
        for x in self.p:
            x.start()

    def tearDown(self):
        for x in self.p:
            x.stop()
        shutil.rmtree(self.site, ignore_errors=True)


class TestValidation(Base):
    def test_missing_and_invalid_urls(self):
        self.assertEqual(pi.validate({}, "B0X"), "no image")
        self.assertEqual(pi.validate({"image_url": ""}, "B0X"), "no image")
        self.assertIn("https", pi.validate({"image_url": "http://m.media-amazon.com/a.jpg", "image_source": "pa-api"}, "B0X"))
        self.assertIn("not authorized", pi.validate({"image_url": "https://m.media-amazon.com/a.jpg", "image_source": "scraped"}, "B0X"))
        self.assertIn("host not allowed", pi.validate({"image_url": "https://example.com/a.jpg", "image_source": "network-feed"}, "B0X"))
        self.assertIn("Amazon images only", pi.validate({"image_url": "https://m.media-amazon.com/a.jpg", "image_source": "network-feed"}, "B0X"))
        self.assertIsNone(pi.validate({"image_url": "https://m.media-amazon.com/a.jpg", "image_source": "creators-api"}, "B0X"))

    def test_broken_local_paths(self):
        self.assertIn("missing", pi.validate({"image_url": "/img/p/NOPE.svg"}, "NOPE", self.site))
        self.assertIn("missing", pi.validate({"image_url": "/../etc/passwd"}, "B0X", self.site))
        (self.site / "bad.png").write_bytes(b"not a png")
        self.assertIn("corrupt", pi.validate({"image_url": "/bad.png"}, "B0X", self.site))
        (self.site / "bad.svg").write_text("<svg><broken")
        self.assertEqual(pi.validate({"image_url": "/bad.svg"}, "B0X", self.site), "invalid SVG")
        (self.site / "ok.png").write_bytes(PNG)
        self.assertIsNone(pi.validate({"image_url": "/ok.png"}, "B0X", self.site))

    def test_incorrect_mapping_is_rejected(self):
        self.assertIn("mapping is for", pi.validate({"asin": "B0OTHER001", "image_url": "/x.svg"}, "B0KETTLE01"))
        tile = pi.source_tile(prod("B0OTHER001"), self.site)
        self.assertIn("belongs to B0OTHER001", pi.validate({"image_url": tile["image_url"]}, "B0KETTLE01", self.site))


class TestResolver(Base):
    def test_each_product_gets_its_own_type_image(self):
        kettle, watch, buddha = prod("B0KETTLE01"), prod("B0WATCH001", "Noise ColorFit Pulse 3 Smart Watch", "Electronics"), \
            prod("B0BUDDHA01", "ESPLANADE Resin Meditating Buddha Showpiece", "Home Decor")
        kinds = {}
        for p in (kettle, watch, buddha):
            e, _ = pi.resolve(p, site=self.site)
            svg = (self.site / e["image_url"].lstrip("/")).read_text()
            self.assertIn(f'data-asin="{p["asin"]}"', svg)
            kinds[p["asin"]] = re.search(r'data-kind="([^"]+)"', svg).group(1)
            self.assertIn("Illustration", svg)  # never presented as a real photo
        self.assertEqual(kinds, {"B0KETTLE01": "kettle", "B0WATCH001": "watch", "B0BUDDHA01": "buddha"})

    def test_authorized_photo_wins_and_tile_is_fallback(self):
        (self.site / "pins" / "p" / "B0KETTLE01.png").write_bytes(PNG)
        p = prod("B0KETTLE01", image_url="https://m.media-amazon.com/images/I/x.jpg", image_source="creators-api")
        e, _ = pi.resolve(p, site=self.site)
        self.assertEqual(e["kind"], "photo")
        self.assertEqual(e["fallbacks"], ["/img/p/B0KETTLE01.svg", "/pins/p/B0KETTLE01.png"])

    def test_unauthorized_photo_falls_back_to_tile(self):
        e, tried = pi.resolve(prod("B0KETTLE01", image_url="https://m.media-amazon.com/x.jpg", image_source="scraped"), site=self.site)
        self.assertEqual(e["kind"], "tile")
        self.assertTrue(any("not authorized" in t for t in tried))

    def test_products_without_any_valid_image_are_excluded_and_reported(self):
        ok_p, bad_p = prod("B0KETTLE01"), prod("B0NOIMG001")
        pi.source_tile(ok_p, self.site)  # only this product has a tile on disk
        shown, missing, mapping = pi.resolve_all([ok_p, bad_p], site=self.site, write=False)
        self.assertEqual([p["asin"] for p in shown], ["B0KETTLE01"])
        self.assertEqual([p["asin"] for p, _ in missing], ["B0NOIMG001"])
        self.assertIn("B0NOIMG001", (self.site / "missing.md").read_text())
        self.assertEqual(json.loads((self.site / "map.json").read_text())["B0KETTLE01"]["verified"], True)


class TestRendering(Base):
    def test_card_has_image_with_load_error_fallback(self):
        (self.site / "pins" / "p" / "B0KETTLE01.png").write_bytes(PNG)
        e, _ = pi.resolve(prod("B0KETTLE01"), site=self.site)
        with mock.patch.dict(build_site.IMAGES, {"B0KETTLE01": e}, clear=True):
            html = build_site.card(prod("B0KETTLE01"), "formlessrealm-21")
        img = re.search(r'<div class="media"><img ([^>]*)>', html).group(1)
        self.assertIn('src="/img/p/B0KETTLE01.svg"', img)
        self.assertIn('data-fb="/pins/p/B0KETTLE01.png"', img)
        self.assertIn('loading="lazy"', img)
        self.assertIn("onerror=", img)
        self.assertIn("closest('article').hidden=true", img)  # all fallbacks failed -> hide card, no broken icon

    def test_card_not_rendered_without_image(self):
        with mock.patch.dict(build_site.IMAGES, {}, clear=True), \
                mock.patch.object(pi, "resolve", return_value=(None, ["no image"])):
            self.assertEqual(build_site.card(prod("B0NOIMG001"), "formlessrealm-21"), "")

    def test_static_pages_get_images_idempotently_and_drop_imageless_cards(self):
        page = self.site / "guide.html"
        page.write_text('<style>.x{}</style><div class="grid">\n    <article class="card" id="p-B0KETTLE01">\n      <h3>K</h3>\n    </article>'
                        '\n    <article class="card" id="p-B0NOIMG001">\n      <h3>N</h3>\n    </article></div>')
        pi.source_tile(prod("B0KETTLE01"), self.site)
        prods = [prod("B0KETTLE01"), prod("B0NOIMG001")]
        with mock.patch.object(pi, "source_tile", lambda p, site=None, write=True: (
                {"image_url": f"/img/p/{p['asin']}.svg", "image_source": "goingsocial-tile", "kind": "tile"}
                if (self.site / "img" / "p" / f"{p['asin']}.svg").exists() else None)):
            pi.inject_static(self.site, {}, prods)
            once = page.read_text()
            pi.inject_static(self.site, {}, prods)
        self.assertEqual(once, page.read_text())
        self.assertEqual(once.count('class="media'), 1)
        self.assertNotIn("B0NOIMG001", once)
        self.assertIn(".media {", once)


if __name__ == "__main__":
    unittest.main()
