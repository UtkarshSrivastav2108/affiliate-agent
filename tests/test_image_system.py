"""Product image system: local library (owner + licensed representative), Creators API 24 h cache, resolver order,
compact fallback HTML. No network."""
import datetime as dt
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import amazon_creators as ac  # noqa: E402
import gs_common as gs  # noqa: E402
import image_library as lib  # noqa: E402
import product_images as pi  # noqa: E402

KETTLE = {"asin": "B0TESTKET1", "title": "Pigeon Electric Kettle 1.5 Litre Stainless Steel", "category": "Home & Kitchen",
          "store": "amazon", "blurb": "x"}


def ov(rid, title, lic="by", tags=("kettle", "electric kettle"), w=1200, h=900):
    return {"id": rid, "title": title, "license": lic, "license_version": "2.0", "url": f"https://live.staticflickr.com/{rid}.jpg",
            "width": w, "height": h, "creator": "someone", "foreign_landing_url": f"https://www.flickr.com/photos/x/{rid}",
            "license_url": "https://creativecommons.org/licenses/by/2.0/", "tags": [{"name": t} for t in tags], "source": "flickr"}


def fake_download(color=(200, 120, 40)):
    def dl(url, dest, opener=None):
        from PIL import Image
        im = Image.new("RGB", (1200, 900), color)
        im.putdata([((x * 7) % 256, (y * 5) % 256, color[2]) for y in range(900) for x in range(1200)])
        im.save(dest, "JPEG")
    return dl


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.site = self.tmp / "site"
        self.site.mkdir()
        self.p = [mock.patch.object(lib, "DB", self.tmp / "image-library.json"),
                  mock.patch.object(lib, "OWNER_DIR", self.site / "assets" / "products" / "owner"),
                  mock.patch.object(gs, "DATA", self.tmp),
                  mock.patch.object(ac, "CACHE", self.tmp / "amazon-image-cache.json")]
        for x in self.p:
            x.start()

    def tearDown(self):
        for x in self.p:
            x.stop()
        shutil.rmtree(self.tmp, ignore_errors=True)


class TestLibrary(Base):
    def test_phrase_rule(self):
        self.assertTrue(lib.phrase_in("Prestige Mixer Grinder 750W", "mixer grinder"))
        self.assertFalse(lib.phrase_in("Steam Engine Cement Mixer", "mixer grinder"))
        self.assertFalse(lib.phrase_in("Fresh Nectarines Price Chopper", "vegetable chopper"))
        self.assertTrue(lib.phrase_in("Samsung Gear Fit smartwatch", "smart watch"))

    def test_licensed_relevant_photo_is_stored_with_provenance(self):
        results = [ov("1", "Old toaster", tags=("toaster",)), ov("2", "Kettle", lic="by-sa"), ov("3", "Electric Kettle on a stove")]
        db = {}
        e, why = lib.acquire_one(KETTLE, db, self.site, search=lambda q, o=None: results, download=fake_download())
        self.assertEqual(why, "ok")
        self.assertEqual((e["source"], e["exact"], e["license"], e["openverse_id"]), ("openverse", False, "by", "3"))
        f = self.site / e["path"].lstrip("/")
        self.assertTrue(f.is_file())
        self.assertRegex(f.name, r"^B0TESTKET1-[0-9a-f]{8}\.jpg$")              # deterministic, cache-busting name
        self.assertEqual(lib.sha256(f), e["sha256"])
        for k in ("merchant", "network", "permission", "acquired_at", "validated_at", "attribution", "store_local"):
            self.assertIn(k, e)
        self.assertIn("CC BY", e["attribution"])
        from PIL import Image
        with Image.open(f) as im:
            self.assertLessEqual(max(im.size), lib.MAX_SIDE)

    def test_other_brand_photos_rejected(self):
        self.assertEqual(lib.other_brand("Samsung Galaxy with Gear Fit smartwatch", "Noise ColorFit Smartwatch"), "samsung")
        self.assertEqual(lib.other_brand("Bitcoin Keychain", "Aura Trishul Om Mahadev Keychain"), "bitcoin")
        self.assertEqual(lib.other_brand("Electric Kettle", "Pigeon Electric Kettle"), "")
        r, probs = lib.find_representative(KETTLE, search=lambda q, o=None: [ov("1", "Sunbeam Electric Kettle")])
        self.assertIsNone(r)
        self.assertIn("another brand", probs[-1])

    def test_audit_rejected_photos_are_never_used_again(self):
        (self.tmp / "image-rejects.json").write_text(json.dumps({"rejected": {"1": {"reason": "design mismatch"}}}))
        res = [ov("1", "Electric Kettle"), ov("2", "Electric Kettle on a stove")]
        r, probs = lib.find_representative(KETTLE, search=lambda q, o=None: res)
        self.assertEqual(r["id"], "2")
        self.assertIn("rejected earlier", probs[0])

    def test_prefers_a_photo_not_already_used_reuses_only_as_last_resort(self):
        res = [ov("1", "Electric Kettle"), ov("2", "Electric Kettle on a stove")]
        r, _ = lib.find_representative(KETTLE, search=lambda q, o=None: res, used={"1": "B0OTHER001"})
        self.assertEqual(r["id"], "2")
        r, probs = lib.find_representative(KETTLE, search=lambda q, o=None: res[:1], used={"1": "B0OTHER001"})
        self.assertEqual(r["id"], "1")
        self.assertIn("reusing", probs[-1])

    def test_no_relevant_licensed_photo_is_remembered_not_retried_daily(self):
        bad = [ov("1", "Kettle", lic="by-nc"), ov("2", "Cement mixer", tags=("mixer",))]
        prods = [KETTLE]
        calls = []
        search = lambda q, o=None: calls.append(q) or bad
        s1 = lib.acquire(prods, search=search, download=fake_download(), site=self.site, sleep=lambda s: None)
        s2 = lib.acquire(prods, search=search, download=fake_download(), site=self.site, sleep=lambda s: None)
        self.assertEqual((s1["none"], s2["skipped_recent"], len(calls)), (1, 1, 1))
        self.assertIsNone(lib.entry_for("B0TESTKET1", self.site))

    def test_owner_photo_wins_and_is_exact(self):
        src = self.tmp / "mine.jpg"
        from PIL import Image
        Image.new("RGB", (900, 900), (10, 10, 10)).save(src)
        lib.OWNER_DIR.mkdir(parents=True)
        shutil.copy(src, lib.OWNER_DIR / "B0TESTKET1.jpg")
        s = lib.acquire([KETTLE], search=lambda q, o=None: self.fail("no search when the owner has a photo"),
                        site=self.site, sleep=lambda s: None)
        self.assertEqual(s["owner"], 1)
        e = lib.entry_for("B0TESTKET1", self.site)
        self.assertEqual((e["source"], e["exact"]), ("owner", True))

    def test_tampered_file_is_not_served(self):
        db = {}
        e, _ = lib.acquire_one(KETTLE, db, self.site, search=lambda q, o=None: [ov("3", "Electric Kettle")], download=fake_download())
        lib.save(db)
        (self.site / e["path"].lstrip("/")).write_bytes(b"not the same image")
        self.assertIsNone(lib.entry_for("B0TESTKET1", self.site))
        self.assertTrue(any("checksum" in x for x in lib.validate(self.site)))


class TestCreatorsApi(Base):
    def test_not_configured_makes_no_calls(self):
        with mock.patch.object(gs, "env", lambda k, d="": ""):
            r = ac.refresh([KETTLE], http=lambda *a, **k: self.fail("no network without credentials"))
        self.assertEqual(r["status"], "NOT_CONFIGURED")

    def test_urls_cached_24h_then_expire(self):
        now = dt.datetime(2026, 11, 29, 10, 0, tzinfo=dt.timezone.utc)
        resp = {"itemsResult": {"items": [{"asin": "B0TESTKET1", "images": {"primary": {"large": {
            "url": "https://m.media-amazon.com/images/I/abc._SL500_.jpg", "width": 500, "height": 500}}}}]}}
        calls = []

        def http(method, url, headers=None, body=None, timeout=None):
            calls.append(url)
            return {"access_token": "t"} if "token" in url else resp
        envs = {"AMAZON_CREATORS_CLIENT_ID": "id", "AMAZON_CREATORS_CLIENT_SECRET": "s", "AMAZON_TRACKING_ID": "tag-21"}
        with mock.patch.object(gs, "env", lambda k, d="": envs.get(k, d)):
            r = ac.refresh([KETTLE], http=http, now=now, sleep=lambda s: None)
        self.assertEqual(r["fetched"], 1)
        self.assertTrue(any("creatorsapi.amazon/catalog/v1/getItems" in u for u in calls))
        self.assertTrue(ac.cached_image("B0TESTKET1", now=now + dt.timedelta(hours=23)))
        self.assertIsNone(ac.cached_image("B0TESTKET1", now=now + dt.timedelta(hours=25)))   # expired URLs never served

    def test_non_amazon_image_urls_ignored(self):
        bad = {"items": [{"asin": "B0TESTKET1", "images": {"primary": {"large": {"url": "https://evil.example/x.jpg"}}}}]}
        self.assertEqual(ac.get_items(["B0TESTKET1"], "t", http=lambda *a, **k: bad, tag="t-21"), {})


class TestResolverAndHtml(Base):
    def test_fallback_is_compact_html_panel_not_an_image(self):
        with mock.patch.object(pi, "SITE", self.site):
            entry, _ = pi.resolve(KETTLE, site=self.site, write=True)
        self.assertEqual(entry["kind"], "tile")
        h = pi.media_html(entry, KETTLE["title"], note=pi.store_note("Amazon"))
        self.assertIn('class="media noimg"', h)
        self.assertIn('data-note="Photo on Amazon"', h)
        self.assertNotIn("<img", h)

    def test_representative_beats_panel_and_is_labelled(self):
        db = {}
        lib.acquire_one(KETTLE, db, self.site, search=lambda q, o=None: [ov("3", "Electric Kettle")], download=fake_download())
        lib.save(db)
        entry, _ = pi.resolve(KETTLE, site=self.site, write=True)
        self.assertEqual((entry["kind"], entry["image_status"]), ("representative", "representative"))
        h = pi.media_html(entry, KETTLE["title"])
        self.assertIn('<span class="media__tag">Similar item</span>', h)
        self.assertIn("not the exact product", h)
        self.assertIn("CC BY", h)                                       # attribution in the title attribute

    def test_static_card_regex_is_idempotent_for_panels(self):
        page = self.site / "g.html"
        pi.resolve(KETTLE, site=self.site, write=True)  # the tile record exists on the real site
        page.write_text('<style></style><article class="card" id="p-B0TESTKET1">\n<h3>x</h3></article>')
        for _ in range(2):
            pi.inject_static(self.site, products=[KETTLE])
        self.assertEqual(page.read_text().count('class="media'), 1)


if __name__ == "__main__":
    unittest.main()
