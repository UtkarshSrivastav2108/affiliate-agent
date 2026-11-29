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
                  mock.patch.object(lib, "INBOX", self.tmp / "owner-photos"),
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
        lib.OWNER_DIR.mkdir(parents=True)
        phone_photo(lib.OWNER_DIR / "B0TESTKET1.jpg")   # legacy drop straight into the site folder still works
        s = lib.acquire([KETTLE], search=lambda q, o=None: self.fail("no search when the owner has a photo"),
                        site=self.site, sleep=lambda s: None)
        self.assertEqual(s["owner"], 1)
        e = lib.entry_for("B0TESTKET1", self.site)
        self.assertEqual((e["source"], e["exact"]), ("owner", True))
        self.assertFalse((lib.OWNER_DIR / "B0TESTKET1.jpg").exists())   # uncleaned original moved out of the site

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


def phone_photo(path, w=1200, h=900, gps=True):
    """A 'phone' photo: landscape pixels with EXIF orientation 6 (display rotated) and a GPS block."""
    from PIL import Image
    im = Image.new("RGB", (w, h))
    im.putdata([((x * 3) % 256, (y * 2) % 256, 90) for y in range(h) for x in range(w)])
    exif = im.getexif()
    exif[0x0112] = 6                      # orientation: rotate 90 CW for display
    exif[0x010E] = "my home address"      # ImageDescription
    if gps:
        exif[0x8825] = {1: "N", 2: (28.0, 36.0, 50.0), 3: "E", 4: (77.0, 12.0, 30.0)}
    im.save(path, "JPEG", exif=exif)


class TestOwnerPhotos(Base):
    def setUp(self):
        super().setUp()
        self.inbox = self.tmp / "owner-photos"
        self.inbox.mkdir()
        self.media = self.tmp / "media-owner"

    def run_import(self, products=(KETTLE,)):
        return lib.import_owner_photos(list(products), inbox=self.inbox, site=self.site, media_dir=self.media)

    def test_photo_is_cleaned_rotated_and_becomes_the_exact_image(self):
        db = {}
        lib.acquire_one(KETTLE, db, self.site, search=lambda q, o=None: [ov("3", "Electric Kettle")], download=fake_download())
        lib.save(db)
        rep_file = self.site / db["B0TESTKET1"]["path"].lstrip("/")
        phone_photo(self.inbox / "b0testket1.JPG")                       # any case works
        out = self.run_import()
        self.assertEqual(out["imported"], ["B0TESTKET1"])
        e = lib.entry_for("B0TESTKET1", self.site)
        self.assertEqual((e["source"], e["exact"], e["metadata_stripped"]), ("owner", True, True))
        from PIL import Image
        with Image.open(self.site / e["path"].lstrip("/")) as im:
            self.assertEqual(len(im.getexif()), 0)                       # no EXIF at all (GPS, description gone)
            self.assertLess(im.size[0], im.size[1])                      # turned upright (portrait after orientation 6)
            self.assertLessEqual(max(im.size), lib.MAX_SIDE)
        vids = list((self.media / "B0TESTKET1").glob("photo-*.jpg"))
        self.assertEqual(len(vids), 1)
        with Image.open(vids[0]) as im:
            self.assertEqual(len(im.getexif()), 0)
            self.assertEqual(max(im.size), 1200)                        # video copy keeps more pixels (<= 1600)
        self.assertFalse(rep_file.exists())                             # similar-item photo replaced
        self.assertTrue((self.inbox / "processed" / "b0testket1.JPG").exists())
        entry, _ = pi.resolve(KETTLE, site=self.site, write=True)
        self.assertEqual((entry["kind"], entry["image_status"], entry["image_source"]), ("photo", "verified_exact", "owner"))
        self.assertTrue(pi.has_exact_photo(KETTLE, self.site))

    def test_bad_files_are_reported_not_imported(self):
        phone_photo(self.inbox / "kettle.jpg")                           # not an ASIN name
        phone_photo(self.inbox / "B0UNKNOWN1.jpg")                       # not a product on the site
        phone_photo(self.inbox / "B0TESTKET1.jpg", 300, 200, gps=False)  # too small
        out = self.run_import()
        reasons = dict(out["skipped"])
        self.assertIn("not an ASIN", reasons["kettle.jpg"])
        self.assertIn("not a product", reasons["B0UNKNOWN1.jpg"])
        self.assertIn("too small", reasons["B0TESTKET1.jpg"])
        self.assertEqual(out["imported"], [])
        self.assertIsNone(lib.entry_for("B0TESTKET1", self.site))
        self.assertTrue((self.inbox / "kettle.jpg").exists())             # rejected files stay for the owner to fix

    def test_blank_photo_rejected_and_reimport_is_idempotent(self):
        from PIL import Image
        Image.new("RGB", (900, 900), (240, 240, 240)).save(self.inbox / "B0TESTKET1.jpg")
        self.assertIn("blank", dict(self.run_import()["skipped"])["B0TESTKET1.jpg"])
        (self.inbox / "B0TESTKET1.jpg").unlink()
        phone_photo(self.inbox / "B0TESTKET1.jpg")
        self.assertEqual(self.run_import()["imported"], ["B0TESTKET1"])
        first = lib.entry_for("B0TESTKET1", self.site)["sha256"]
        shutil.copy(self.inbox / "processed" / "B0TESTKET1.jpg", self.inbox / "B0TESTKET1.jpg")
        self.run_import()
        self.assertEqual(lib.entry_for("B0TESTKET1", self.site)["sha256"], first)
        self.assertEqual(len(list((self.site / "assets" / "products" / "owner").glob("B0TESTKET1-*.jpg"))), 1)


class TestVideoAssetsAdd(TestOwnerPhotos):
    def test_photo_and_clip_are_stored_without_metadata(self):
        import subprocess
        import video_assets as va
        import video_render as vr
        (self.tmp / "products.json").write_text(json.dumps([KETTLE]))
        phone_photo(self.tmp / "shot.jpg")
        code, lines = va.add("B0TESTKET1", [str(self.tmp / "shot.jpg")], owner_dir=self.media, site=self.site)
        self.assertEqual(code, 0, lines)
        from PIL import Image
        vid = next((self.media / "B0TESTKET1").glob("photo-*.jpg"))
        with Image.open(vid) as im:
            self.assertEqual(len(im.getexif()), 0)
        self.assertEqual(lib.entry_for("B0TESTKET1", self.site)["source"], "owner")   # website gets it too
        ff = vr.tool("ffmpeg")
        if not ff:
            self.skipTest("ffmpeg not installed")
        clip = self.tmp / "clip.mp4"
        subprocess.run([ff, "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=size=640x480:rate=10", "-t", "1.5",
                        "-metadata", "location=+28.6139+077.2090/", "-pix_fmt", "yuv420p", str(clip)], check=True)
        code, lines = va.add("B0TESTKET1", [str(clip)], owner_dir=self.media, site=self.site)
        self.assertEqual(code, 0, lines)
        probe = subprocess.run([ff.replace("ffmpeg", "ffprobe"), "-v", "error", "-show_entries", "format_tags",
                                "-of", "json", str(self.media / "B0TESTKET1" / "clip.mp4")], capture_output=True, text=True)
        self.assertNotIn("28.6139", probe.stdout)                 # GPS location gone

    def test_unknown_product_rejected(self):
        import video_assets as va
        (self.tmp / "products.json").write_text(json.dumps([KETTLE]))
        code, lines = va.add("B0NOTHERE1", ["x.jpg"], owner_dir=self.media, site=self.site)
        self.assertEqual(code, 1)


if __name__ == "__main__":
    unittest.main()
