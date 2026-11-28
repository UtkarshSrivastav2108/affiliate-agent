"""Regional (Tier 2/3) Instagram/Facebook plan: calendar, languages, cooldown, ads drafts, Meta mapping, report."""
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
import gs_common as gs  # noqa: E402
import content_engine as ce  # noqa: E402
import meta_publish as mp  # noqa: E402

DAY = dt.date(2026, 11, 29)
CONFIG = {"label": "test markets", "cooldown_days": 7,
          "clusters": [{"id": "north", "cities": []}, {"id": "east", "cities": ["Patna"], "languages": ["hinglish", "bn"]}],
          "languages": {"always": ["hinglish", "hi", "en"], "extra": ["bn"], "extra_enabled": False},
          "ads": {"objective": "OUTCOME_TRAFFIC", "radius_km": 25}}


def prod(asin, title, cat, **kw):
    p = {"asin": asin, "title": title, "category": cat, "blurb": f"{title} blurb.", "store": "amazon", "_stars": 4.4,
         "_available": True}
    p.update(kw)
    return p


PRODUCTS = [prod("B0KET00001", "Pigeon Electric Kettle 1.5 L", "Home & Kitchen", _price_inr=799),
            prod("B0MIX00001", "Prestige Mixer Grinder 750W", "Home & Kitchen"),
            prod("B0WAT00001", "Noise Smart Watch", "Electronics"),
            prod("B0PWR00001", "Ambrane Power Bank 10000mAh", "Electronics"),
            prod("B0SPK00001", "Portronics Bluetooth Speaker", "Electronics"),
            prod("B0SHV00001", "SAF Wooden Framed Lord Shiva Canvas Painting", "Shiva Paintings"),
            prod("B0SHV00002", "Sikhash Lord Shiva Canvas Painting", "Shiva Paintings"),
            prod("B0CON00001", "CELLO Kitchen Storage Containers Set", "Home & Kitchen")]


class Temp(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        (self.tmp / "deals-site").mkdir()
        self.env = {"AMAZON_TRACKING_ID": "formlessrealm-21"}
        self.p = [mock.patch.object(gs, "DATA", self.tmp / "data"), mock.patch.object(gs, "ROOT", self.tmp),
                  mock.patch.object(gs, "LOGS", self.tmp / "logs"),
                  mock.patch.object(gs, "env", lambda k, d="": self.env.get(k, d))]
        for x in self.p:
            x.start()

    def tearDown(self):
        for x in self.p:
            x.stop()
        shutil.rmtree(self.tmp, ignore_errors=True)


class TestCalendar(Temp):
    def test_entries_utm_languages_and_honest_prices(self):
        cal = ce.build_regional(DAY, list(PRODUCTS), CONFIG)
        slots = [(e["slot"], e["format"]) for e in cal["entries"]]
        self.assertEqual(slots[0], ("primary", "reel"))
        self.assertIn(("story", "story"), slots)
        self.assertEqual(cal["languages"], ["hinglish", "hi", "en"])
        self.assertIn("under-299", cal["unavailable"])  # no authorized prices -> never invented
        self.assertIn("price-drops", cal["unavailable"])
        e = cal["entries"][0]
        self.assertEqual(e["utm_campaign"], f"{e['cluster']}-{e['category']}-{DAY}")
        self.assertIn(f"utm_source=instagram&utm_medium=reel&utm_campaign={e['utm_campaign']}", e["links"]["instagram"])
        blob = json.dumps(cal["entries"], ensure_ascii=False)
        self.assertNotIn("₹", blob)  # scraped _price_inr never shown
        self.assertIn("Price roz badalta hai", e["captions"]["hinglish"]["instagram"])
        self.assertIn("कीमत रोज़ बदलती है", e["captions"]["hi"]["instagram"])
        self.assertIn("#ad · affiliate link", e["captions"]["en"]["facebook"])
        self.assertIn("http", e["captions"]["en"]["facebook"])
        self.assertNotIn("http", e["captions"]["en"]["instagram"])
        self.assertTrue((gs.DATA / "regional" / f"calendar-{DAY}.json").exists())

    def test_extra_languages_need_native_qa(self):
        cfg = json.loads(json.dumps(CONFIG))
        cfg["languages"]["extra_enabled"] = True
        day = DAY if DAY.toordinal() % 2 == 1 else DAY + dt.timedelta(days=1)  # index 1 = east cluster
        cal = ce.build_regional(day, list(PRODUCTS), cfg)
        self.assertEqual(cal["cluster"], "east")
        self.assertIn("bn", cal["languages"])
        caps = cal["entries"][0]["captions"]["bn"]
        self.assertTrue(caps["needs_native_qa"])
        self.assertIn("দাম রোজ বদলায়", caps["instagram"])
        self.assertFalse(cal["entries"][0]["captions"]["hinglish"]["needs_native_qa"])

    def test_cooldown_avoids_recent_products(self):
        first = ce.build_regional(DAY, list(PRODUCTS), CONFIG)
        used = set(first["entries"][0]["products"])
        nxt = ce.build_regional(DAY + dt.timedelta(days=2), list(PRODUCTS), CONFIG)  # same cluster parity
        same_cat = [e for e in nxt["entries"] if e["slot"] == "primary" and e["category"] == first["entries"][0]["category"]]
        for e in same_cat:
            self.assertFalse(set(e["products"]) & used)

    def test_ads_drafts_only(self):
        ce.build_regional(DAY, list(PRODUCTS), CONFIG)
        ads = json.loads((gs.DATA / "regional" / f"ads-drafts-{DAY}.json").read_text())
        self.assertEqual(ads["status"], "DRAFT_ONLY")
        by = {d["cluster"]: d for d in ads["drafts"]}
        self.assertIsNone(by["north"]["budget_inr"])
        self.assertTrue(by["north"]["needs_cities"])
        self.assertEqual(by["east"]["locations"], [{"city": "Patna", "radius_km": 25}])


class TestMetaFromCalendar(Temp):
    def test_items_and_report(self):
        ce.build_regional(DAY, list(PRODUCTS), CONFIG)
        items = mp.items_from_calendar(DAY)
        kinds = [i["kind"] for i in items]
        self.assertEqual(kinds[0], "reel")
        car = [i for i in items if i["kind"] == "carousel"]
        if car:
            self.assertTrue(all(u.endswith(".jpg") for u in car[0]["image_urls"]))
        res = mp.publish_day(DAY, "calendar")
        self.assertTrue(all(r["status"] == "disabled" for r in res))  # flags off by default
        rep = mp.regional_report(DAY).read_text()
        self.assertIn("unavailable", rep)
        self.assertIn("never inferred", rep.replace("nothing is inferred", "never inferred"))


if __name__ == "__main__":
    unittest.main()


class TestInstagramAccountFilter(unittest.TestCase):
    """@formless.realm_ gets only devotional/decor/gift products; Facebook gets everything."""
    def test_filter_from_accounts_config(self):
        import json as _json, tempfile as _tf, shutil as _sh
        from pathlib import Path as _P
        from unittest import mock as _mock
        import gs_common as _gs, meta_publish as _m
        tmp = _P(_tf.mkdtemp())
        try:
            (tmp / "meta").mkdir()
            (tmp / "meta" / "accounts.json").write_text(_json.dumps({"instagram": {"allowed_categories": ["Shiva Paintings"]}}))
            with _mock.patch.object(_gs, "DATA", tmp):
                self.assertEqual(_m.instagram_categories(), {"Shiva Paintings"})
            with _mock.patch.object(_gs, "DATA", tmp / "missing"):
                self.assertIsNone(_m.instagram_categories())  # no config -> no filter
        finally:
            _sh.rmtree(tmp, ignore_errors=True)
