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
            self.assertIn("Product photo not shown here", svg)  # honest unavailable state, never a fake photo
        self.assertEqual(kinds, {"B0KETTLE01": "kettle", "B0WATCH001": "watch", "B0BUDDHA01": "buddha"})

    def test_authorized_photo_wins_and_tile_is_fallback(self):
        (self.site / "pins" / "p" / "B0KETTLE01.png").write_bytes(PNG)
        p = prod("B0KETTLE01", image_url="https://m.media-amazon.com/images/I/x.jpg", image_source="creators-api")
        e, _ = pi.resolve(p, site=self.site)
        self.assertEqual(e["kind"], "photo")
        self.assertEqual(e["fallbacks"], [])  # on a load error the compact "Photo on <store>" panel (HTML) is shown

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
    def test_card_without_photo_shows_compact_panel_and_keeps_cta(self):
        e, _ = pi.resolve(prod("B0KETTLE01"), site=self.site)
        with mock.patch.dict(build_site.IMAGES, {"B0KETTLE01": e}, clear=True):
            html = build_site.card(prod("B0KETTLE01"), "formlessrealm-21")
        # no photo -> compact theme-aware panel in HTML (no <img>, so never a broken-image icon); title + CTA stay
        self.assertRegex(html, r'<div class="media noimg" data-note="Photo on Amazon"')
        self.assertNotIn("<img", html)
        self.assertIn("amazon.in/dp/B0KETTLE01", html)

    def test_photo_has_lazy_image_with_load_error_fallback(self):
        e = {"asin": "B0KETTLE01", "image_url": "https://m.media-amazon.com/images/I/x.jpg", "image_source": "creators-api",
             "kind": "photo", "fallbacks": []}
        html = pi.media_html(e, "Kettle", note="Photo on Amazon")
        img = re.search(r'<img ([^>]*)>', html).group(1)
        self.assertIn('loading="lazy"', img)
        self.assertIn("onerror=", img)
        # load error -> image removed (no broken icon), the same "Photo on Amazon" panel is shown
        self.assertIn("classList.add('noimg')", img)
        self.assertIn("this.remove()", img)
        self.assertIn("Photo on Amazon", img)
        self.assertNotIn("closest('article').hidden", img)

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



class TestExactImageRules(Base):
    """Exact-product image rules: source priority, brand permission + match, statuses, honest illustrations."""
    def brand(self, rows):
        f = self.site / "brand.json"
        f.write_text(json.dumps(rows))
        return mock.patch.object(pi, "BRAND_IMAGES", f)

    def test_priority_api_photo_then_brand_then_illustration(self):
        api = prod("B0PRIO0001", image_url="https://m.media-amazon.com/images/I/x.jpg", image_source="creators-api")
        ok_brand = {"B0PRIO0001": {"image_url": "https://brand.example/p.jpg", "source_page": "https://brand.example/p",
                                   "license_note": "brand media kit, reuse allowed", "match": "exact"}}
        with self.brand(ok_brand):
            e, _ = pi.resolve(api, site=self.site)
            self.assertEqual((e["kind"], e["image_status"]), ("photo", "verified_exact"))
            e, _ = pi.resolve(prod("B0PRIO0001"), site=self.site)
            self.assertEqual((e["kind"], e["image_status"], e["image_product_match"]), ("brand", "verified_exact", "exact"))
        e, _ = pi.resolve(prod("B0PRIO0001"), site=self.site)
        self.assertEqual((e["kind"], e["image_status"], e["image_fallback_type"]), ("tile", "unavailable", "photo_unavailable_panel"))

    def test_brand_image_needs_permission_page_match_and_no_amazon_host(self):
        base = {"image_url": "https://brand.example/p.jpg", "source_page": "https://brand.example/p",
                "license_note": "permission by email", "match": "exact"}
        cases = {"no licence": {**base, "license_note": ""}, "no page": {**base, "source_page": ""},
                 "no match": {**base, "match": ""}, "variant w/o note": {**base, "match": "variant"},
                 "amazon host": {**base, "image_url": "https://m.media-amazon.com/images/I/x.jpg"},
                 "not an image": {**base, "image_url": "https://brand.example/page.html"}}
        for name, row in cases.items():
            with self.brand({"B0BRND0001": row}):
                e, tried = pi.resolve(prod("B0BRND0001"), site=self.site)
            self.assertEqual(e["kind"], "tile", name)
            self.assertTrue(any("brand" in t for t in tried), name)
        with self.brand({"B0BRND0001": {**base, "match": "variant", "variant_note": "black, 1.5 L"}}):
            e, _ = pi.resolve(prod("B0BRND0001"), site=self.site)
        self.assertEqual((e["image_status"], e["image_variant"]), ("verified_variant", "black, 1.5 L"))

    def test_brand_image_for_other_asin_is_never_used(self):
        row = {"image_url": "https://brand.example/p.jpg", "source_page": "https://brand.example/p",
               "license_note": "ok", "match": "exact"}
        with self.brand({"B0OTHER001": row}):
            e, _ = pi.resolve(prod("B0MINE0001"), site=self.site)
        self.assertEqual(e["kind"], "tile")

    def test_unavailable_panel_never_imitates_the_product(self):
        a = pi.tile_svg(prod("B0IDOL0001", "Gold Plated Ganesha Car Dashboard Idol", "Car Dashboard Idols"))
        b = pi.tile_svg(prod("B0IDOL0002", "U&U Lord Shiva Car Dashboard Idol, Double Sided Acrylic", "Car Dashboard Idols"))
        body = lambda svg: re.sub(r"<title>.*?</title>|data-asin=\"[^\"]+\"", "", svg)
        self.assertEqual(body(a), body(b))                 # same neutral panel: no product-specific artwork
        for svg in (a, b):
            self.assertIn("Product photo not shown here", svg)
            self.assertIn("See the actual product photos on Amazon", svg)
            self.assertNotIn("<image", svg)
            self.assertNotIn(pi.ICONS["idol"][:40], svg)   # no idol artwork
            self.assertNotIn(">Gold Plated", svg)          # product name only in <title> (accessibility), not drawn

    def test_no_amazon_image_is_copied_into_the_site(self):
        api = prod("B0COPY0001", image_url="https://m.media-amazon.com/images/I/x.jpg", image_source="creators-api")
        with mock.patch("urllib.request.urlopen", side_effect=AssertionError("must not download")):
            e, _ = pi.resolve(api, site=self.site)
        self.assertTrue(e["image_url"].startswith("https://m.media-amazon.com/"))  # linked, not stored
        files = [f for f in self.site.rglob("*") if f.is_file() and f.suffix in (".jpg", ".jpeg", ".png", ".webp")
                 and "pins" not in f.parts]
        self.assertEqual(files, [])

    def test_report_lists_every_product_still_needing_a_photo(self):
        products = [prod("B0REP00001", "Brass Diya"), prod("B0REP00002", "Wall Clock")]
        with mock.patch.object(pi, "ROOT", self.site):
            (self.site / "data").mkdir()
            (self.site / "data" / "products.json").write_text(json.dumps(products))
            pi.resolve_all(products, site=self.site)
        rep = (self.site / "missing.md").read_text()
        self.assertIn("Real-photo coverage: 0%", rep)
        self.assertIn("Products still needing an exact photo (2)", rep)
        self.assertIn("B0REP00001 Brass Diya", rep)


if __name__ == "__main__":
    unittest.main()
