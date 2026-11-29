"""Revenue sprint: tracking IDs per channel, affiliate links, fee mapping, focus scoring, Associates import,
report labels, link audit. No network."""
import csv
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
import revenue_common as rc  # noqa: E402
import associates_import as ai  # noqa: E402
import focus_products as fp  # noqa: E402
import link_audit as la  # noqa: E402
import daily_pool  # noqa: E402

MAIN = "formlessrealm-21"
ENV = {"AMAZON_TRACKING_ID": MAIN, "AMAZON_TAG_TELEGRAM": "gstg-21", "AMAZON_TAG_INSTAGRAM": "gsig-21"}
fake_env = lambda vals: (lambda k, d="": vals.get(k, d))


def prod(asin, title="Prestige Iris 750W Mixer Grinder", cat="Home & Kitchen", **kw):
    return {"asin": asin, "title": title, "category": cat, "blurb": "x", "store": "amazon",
            "_stars": 4.2, "_reviews": 900, "_available": True, **kw}


class TestTrackingIds(unittest.TestCase):
    def setUp(self):  # isolate from the repo's data/tracking-ids.json (tested separately below)
        self._tf = mock.patch.object(gs, "tag_file", lambda: {})
        self._tf.start()

    def tearDown(self):
        self._tf.stop()

    def test_tag_file_gives_channel_ids_without_env(self):
        with mock.patch.object(gs, "tag_file", lambda: {"main": MAIN, "web": "gsweb-21", "telegram": "gstgf-21"}), \
                mock.patch.object(gs, "env", fake_env({})):
            self.assertEqual(gs.amazon_tag("web"), "gsweb-21")
            self.assertEqual(gs.amazon_tag("telegram"), "gstgf-21")
            self.assertEqual(gs.amazon_tag("facebook"), MAIN)     # not in file -> main
            self.assertEqual(gs.channel_of_tag("gsweb-21"), "web")
            self.assertIn("gstgf-21", gs.all_amazon_tags())
        with mock.patch.object(gs, "tag_file", lambda: {"telegram": "gstgf-21"}), \
                mock.patch.object(gs, "env", fake_env({"AMAZON_TAG_TELEGRAM": "envtg-21"})):
            self.assertEqual(gs.amazon_tag("telegram"), "envtg-21")  # .env overrides the file

    def test_channel_tags_and_fallback(self):
        with mock.patch.object(gs, "env", fake_env(ENV)):
            self.assertEqual(gs.amazon_tag("telegram"), "gstg-21")
            self.assertEqual(gs.amazon_tag("instagram"), "gsig-21")
            self.assertEqual(gs.amazon_tag("facebook"), MAIN)      # not created -> main Store ID
            self.assertEqual(gs.amazon_tag(), MAIN)
            self.assertEqual(gs.all_amazon_tags(), {MAIN, "gstg-21", "gsig-21"})
            self.assertEqual(gs.channel_of_tag("gsig-21"), "instagram")
            self.assertEqual(gs.channel_of_tag(MAIN), "main")
            self.assertIsNone(gs.channel_of_tag("someone-21"))

    def test_affiliate_link_uses_channel_tag_and_is_ours(self):
        with mock.patch.object(gs, "env", fake_env(ENV)):
            link = gs.affiliate_link(prod("B0TEST0001"), "instagram")
            self.assertEqual(link, "https://www.amazon.in/dp/B0TEST0001?tag=gsig-21")
            self.assertTrue(gs.is_our_link(link))
            self.assertFalse(gs.is_our_link("https://www.amazon.in/dp/B0TEST0001?tag=other-21"))


class TestFees(unittest.TestCase):
    def test_mapping_and_zero_rate(self):
        fs = rc.fee_schedule()
        self.assertEqual(rc.fee_for(prod("B0X", "Portronics Bluetooth Speaker", "Electronics", _price_inr=1499), fs)[1], 0.0)
        self.assertEqual(rc.fee_for(prod("B0X", "Portronics Bluetooth Speaker", "Electronics"), fs)[1], 0.0)  # unknown price -> safe 0
        cat, rate, conf, _ = rc.fee_for(prod("B0X", "Philips Beard Trimmer", "Personal Care"), fs)
        self.assertEqual((cat, rate), ("Personal Care Appliances", 3.78))
        self.assertEqual(rc.fee_for(prod("B0X", "SAF Shiva Canvas Painting", "Shiva Paintings"), fs)[:2], ("Home", 3.61))
        self.assertEqual(rc.fee_for(prod("B0X", "Thing", "Unknown Cat"), fs)[1], 5.0)
        self.assertIn("source_url", fs)

    def test_economics_labels_and_outlier(self):
        e = rc.economics(prod("B0X", _price_inr=2000), medians={"Home & Kitchen": 1500})
        self.assertEqual(e["price_inr"]["kind"], "estimate")
        self.assertEqual(e["est_commission_per_order"]["value"], 64.0)  # 2000 x 3.2%
        bad = rc.economics(prod("B0X", _price_inr=12000), medians={"Home & Kitchen": 1500})
        self.assertIsNone(bad["price_inr"]["value"])
        self.assertIn("looks wrong", bad["price_inr"]["note"])
        self.assertEqual(rc.fmt(bad["est_commission_per_order"]), "unavailable")


class TestFocus(unittest.TestCase):
    def test_scoring_deterministic_with_reasons(self):
        today = dt.date(2026, 12, 5)
        p = prod("B0FOCUS001", _price_inr=2500)
        a = fp.score(p, today, set(), {})
        b = fp.score(p, today, set(), {})
        self.assertEqual(a, b)
        total, factors, why = a
        self.assertIsNone(why)
        for k in ("demand", "social_proof", "commission", "category_rate", "usefulness", "video_fit", "season"):
            self.assertIn(k, factors)
            self.assertTrue(factors[k][1])  # every factor has a reason
        self.assertAlmostEqual(total, sum(v[0] for v in factors.values()), places=1)

    def test_zero_commission_excluded_and_diversity(self):
        prods = [prod(f"B0MIX0000{i}", _price_inr=2500 + i) for i in range(5)] + \
                [prod("B0SPK00001", "Mini Bluetooth Speaker", "Electronics", _price_inr=999)]
        with mock.patch.object(gs, "env", fake_env({"AMAZON_TRACKING_ID": MAIN})):
            picked, excluded = fp.select(prods, dt.date(2026, 12, 5))
        self.assertLessEqual(sum(1 for x in picked if x["category"] == "Home & Kitchen"), fp.PER_CATEGORY)
        self.assertTrue(any(x["key"] == "B0SPK00001" for x in excluded))

    def test_daily_pool_focus_boost(self):
        prods = [prod("B0POOL0001"), prod("B0POOL0002")]
        with mock.patch.object(gs, "env", fake_env({"AMAZON_TRACKING_ID": MAIN})):
            pool = daily_pool.build(prods, dt.date(2026, 12, 5), set(), {}, size=5, focus={"B0POOL0002"})
        rows = {r["key"]: r for r in pool}
        self.assertTrue(rows["B0POOL0002"]["focus"])
        self.assertAlmostEqual(rows["B0POOL0002"]["final"] - rows["B0POOL0001"]["final"], daily_pool.FOCUS_BOOST, delta=0.2)


ORDERS_CSV = """Fee-Orders reports from 11/01/2026 to 11/28/2026
Category,Name,ASIN,Date,Qty,Price(Rs.),Link Type,Tag,Indirect Sales,Device Type Group
Home,Prestige Mixer,B0756K5DYZ,11/20/2026,1,"2,499.00",Text,formlessrealm-21,No,PHONE
Home,Shiva Painting,B0CHWFS59C,2026-11-21,2,899,Text,gstg-21,No,PHONE
Total,,,,3,,,,,
"""
EARN_CSV = """Category,Name,ASIN,Seller,Tracking ID,Date Shipped,Price(Rs.),Items Shipped,Returns,Revenue(Rs.),Ad Fees(Rs.),Device Type Group
Home,Prestige Mixer,B0756K5DYZ,Amazon,formlessrealm-21,22-11-2026,2499,1,0,2499,79.97,PHONE
"""
CLICKS_TSV = "Tracking Id\tClicks\tItems Ordered\tAd Fees\nformlessrealm-21\t40\t1\t0\ngstg-21\t25\t2\t0\n"


class TestImport(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        (self.tmp / "revenue" / "imports").mkdir(parents=True)
        with open(self.tmp / "earnings-log.csv", "w") as f:
            f.write("month,network,channel_tag,clicks,orders,gross_sales_inr,commission_pending_inr,commission_approved_inr,"
                    "commission_paid_inr,notes,campaign\n2026-11,amazon,formlessrealm-21,16,0,0,0,0,0,baseline,\n")
        self.p = [mock.patch.object(gs, "DATA", self.tmp), mock.patch.object(gs, "env", fake_env(ENV)),
                  mock.patch.object(gs, "LOGS", self.tmp / "logs")]
        for x in self.p:
            x.start()

    def tearDown(self):
        for x in self.p:
            x.stop()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_parse_odd_headers_and_dedupe(self):
        imp = self.tmp / "revenue" / "imports"
        (imp / "orders.csv").write_text(ORDERS_CSV)
        (imp / "earnings.csv").write_text(EARN_CSV)
        (imp / "clicks.txt").write_text(CLICKS_TSV)
        (imp / "report.xlsx").write_bytes(b"PK")
        added, skipped = ai.run()
        self.assertEqual(added, 3)
        self.assertTrue(any("save as CSV" in s for s in skipped))
        data = json.loads((self.tmp / "private" / "associates.json").read_text())  # private: public repo
        self.assertEqual(sorted(r["asin"] for r in data["orders"]), ["B0756K5DYZ", "B0CHWFS59C"])  # total row skipped
        self.assertEqual(data["orders"][0]["date"], "2026-11-20")
        self.assertEqual(data["earnings"][0]["ad_fees"], 79.97)
        self.assertEqual(data["earnings"][0]["date"], "2026-11-22")
        self.assertEqual(sum(r["clicks"] for r in data["clicks"]), 65)
        self.assertEqual(ai.run()[0], 0)  # same files: nothing re-imported
        rows = list(csv.DictReader(open(self.tmp / "private" / "earnings-log.csv")))
        self.assertTrue(any(r["notes"] == "baseline" for r in rows))  # manual rows kept (moved from the legacy log)
        imported = [r for r in rows if r["notes"].startswith("import:")]
        self.assertTrue(imported)
        by_asin = rc.actuals_by_asin(data)
        self.assertEqual(by_asin["B0756K5DYZ"]["shipped"], 1)
        self.assertEqual(by_asin["B0CHWFS59C"]["ordered"], 2)
        by_tag = rc.actuals_by_tag(data)
        self.assertEqual(by_tag["gstg-21"]["clicks"], 25)


class TestReportLabels(unittest.TestCase):
    def test_revenue_section_only_actual_or_unavailable(self):
        import revenue_daily_report as rdr
        r = rdr.build(dt.date(2026, 12, 1))
        for k, v in r["revenue"].items():
            self.assertIn(v["kind"], ("actual", "missing"), k)
        txt = rdr.render(r)
        rev = txt.split("## Revenue (actual only)")[1].split("## Products")[0]
        self.assertNotIn("estimate", rev)
        self.assertIn("28 Feb 2027", txt)
        self.assertEqual(len(r["actions"]), 3)

    def test_model_requirements_and_labels(self):
        import revenue_model as rm
        req = rm.requirements(30.0, dt.date(2026, 11, 29), rc.TARGET_DATE)
        self.assertEqual(req["days_left"], 91)
        self.assertEqual(req["base"]["orders_per_day"]["kind"], "estimate")
        self.assertEqual(req["base"]["inputs"]["click_to_order"]["kind"], "assumption")
        self.assertGreater(req["conservative"]["visitors_per_day"]["value"], req["optimistic"]["visitors_per_day"]["value"])


class TestLinkAudit(unittest.TestCase):
    def setUp(self):
        self.p = mock.patch.object(gs, "env", fake_env(ENV))
        self.p.start()

    def tearDown(self):
        self.p.stop()

    def levels(self, url, ch="telegram"):
        return [lvl for lvl, _ in la.check_url(url, ch)]

    def test_url_rules(self):
        self.assertEqual(self.levels("https://www.amazon.in/dp/B0756K5DYZ?tag=gstg-21"), [])
        self.assertEqual(self.levels("https://www.amazon.in/dp/B0756K5DYZ"), ["error"])                      # untagged
        self.assertIn("error", self.levels("https://www.amazon.in/dp/B0756K5DYZ?tag=gstg-21&tag=gstg-21"))  # duplicate
        self.assertIn("error", self.levels("https://www.amazon.in/dp/B0756K5DYZ?tag=stranger-21"))           # not ours
        self.assertEqual(self.levels("https://www.amazon.in/dp/B0756K5DYZ?tag=formlessrealm-21"), ["warn"])  # ours, wrong channel
        self.assertEqual(self.levels("https://amzn.to/abc"), ["warn"])
        self.assertIn("error", self.levels("https://www.amazon.in/dp/B07?tag=gstg-21"))                      # malformed ASIN
        self.assertEqual(self.levels("https://www.amazon.in/dp/B0756K5DYZ?tag=gsig-21", "instagram"), [])

    def test_text_rules(self):
        f = []
        la.audit_text("Buy https://www.amazon.in/dp/B0756K5DYZ?tag=gstg-21", "telegram", "t", f)
        self.assertEqual([x[2] for x in f], ["affiliate links without a disclosure"])
        f = []
        la.audit_text("See https://www.amazon.in/dp/B0756K5DYZ?tag=formlessrealm-21 (affiliate link)", "quora", "q", f,
                      forbid_amazon=True)
        self.assertTrue(f and "not allowed" in f[0][2])
        f = []
        la.audit_text('{"t": "x https://www.amazon.in/dp/B0756K5DYZ?tag=gstg-21\\" #ad"}', "telegram", "j", f)
        self.assertEqual(f, [])  # JSON escape backslash is not part of the URL


if __name__ == "__main__":
    unittest.main()
