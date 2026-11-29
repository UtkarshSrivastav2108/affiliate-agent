"""Coupon platform: model/publish rules, expiry, verify, admin CLI, /go/ redirects (no open redirect), pages
(thresholds, noindex, empty state), offer sync (never auto-publish), conversions CSV import, revenue report.
Fixtures only; no network."""
import csv
import datetime as dt
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import coupons_lib as cl  # noqa: E402
import coupon_admin  # noqa: E402
import coupon_pages  # noqa: E402
import coupon_sync  # noqa: E402
import conversions_import as ci  # noqa: E402
import coupon_report as cr  # noqa: E402
import affiliate_networks as nets  # noqa: E402

TODAY = dt.date(2026, 12, 10)
NAV = {"cats": [], "collections": [], "total": 0}


def db_fixture():
    return {
        "brands": [{"slug": "plum", "name": "Plum", "website_url": "https://plumgoodness.com", "categories": ["beauty-grooming"],
                    "allowed_hosts": ["plumgoodness.com"], "active": True},
                   {"slug": "wow", "name": "WOW Skin", "website_url": "https://buywow.in", "categories": ["beauty-grooming"],
                    "allowed_hosts": ["buywow.in"], "active": True}],
        "networks": [{"id": "admitad", "name": "Admitad", "api_status": "awaiting_credentials"},
                     {"id": "cuelinks", "name": "Cuelinks", "api_status": "awaiting_credentials"}],
        "campaigns": [{"id": "ad-plum", "network": "admitad", "external_id": "111", "brand": "plum", "coupon_policy": "allowed",
                       "tracking_hosts": ["ad.admitad.com"], "status": "active"},
                      {"id": "cl-wow", "network": "cuelinks", "external_id": "222", "brand": "wow", "coupon_policy": "allowed",
                       "tracking_hosts": ["linksredirect.com"], "status": "active"},
                      {"id": "cl-noc", "network": "cuelinks", "external_id": "333", "brand": "wow", "coupon_policy": "not_allowed",
                       "tracking_hosts": ["linksredirect.com"], "status": "active"}],
        "coupons": [],
        "tracking_codes": [{"id": "plum-gsd", "code": "GOINGSOCIAL", "brand": "plum", "network": "admitad",
                            "campaign": "ad-plum", "approval": "approved"},
                           {"id": "plum-pend", "code": "GSPENDING", "brand": "plum", "network": "admitad", "approval": "pending"}],
    }


def coupon(**kw):
    c = {"id": "plum-15", "brand": "plum", "campaign": "ad-plum", "network": "admitad", "type": "code", "code": "PLUM15",
         "title": "15% off sitewide", "category": "beauty-grooming", "discount_type": "percent", "discount_value": 15,
         "currency": "INR", "min_order_paise": 49900, "expiry_date": "2026-12-31",
         "tracking_url": "https://ad.admitad.com/g/abc123/?i=5", "status": "active", "published": True,
         "verified_at": "2026-12-09T10:00:00", "verified_by": "owner", "verification_note": "checked"}
    c.update(kw)
    return c


class TestModel(unittest.TestCase):
    def setUp(self):
        self.db = db_fixture()

    def test_valid_live_coupon(self):
        c = coupon()
        self.assertEqual(cl.validate_coupon(c, self.db, TODAY, for_publish=True), [])
        self.db["coupons"] = [c]
        self.assertTrue(cl.is_live(c, self.db, TODAY))

    def test_publish_rules(self):
        cases = {"code missing": coupon(code=None), "deal with code": coupon(type="deal"),
                 "not verified": coupon(verified_at=None), "no tracking url": coupon(tracking_url=None),
                 "http": coupon(tracking_url="http://ad.admitad.com/g/x"),
                 "host not allowed": coupon(tracking_url="https://evil.example.com/x"),
                 "bad date": coupon(expiry_date="31/12/2026"), "percent > 100": coupon(discount_value=150),
                 "float money": coupon(min_order_paise=499.5), "unknown brand": coupon(brand="nobody"),
                 "exclusive w/o grant": coupon(exclusive=True), "campaign policy": coupon(campaign="cl-noc", network="cuelinks",
                                                                                          tracking_url="https://linksredirect.com/x"),
                 "network mismatch": coupon(network="cuelinks"), "spaces in url": coupon(tracking_url="https://ad.admitad.com/g/a b")}
        for name, c in cases.items():
            self.assertTrue(cl.validate_coupon(c, self.db, TODAY, for_publish=True), name)

    def test_amazon_always_rejected(self):
        self.db["brands"][0]["allowed_hosts"].append("amazon.in")
        c = coupon(tracking_url="https://www.amazon.in/dp/B0X?tag=x-21")
        self.assertTrue(any("Amazon" in e for e in cl.validate_coupon(c, self.db, TODAY)))
        self.assertTrue(cl.validate_brand({"slug": "amz", "name": "Amazon", "website_url": "https://www.amazon.in",
                                           "allowed_hosts": ["amazon.in"]}))

    def test_tracking_code_needs_approval(self):
        ok = coupon(type="tracking_code", code="GOINGSOCIAL", tracking_code_id="plum-gsd")
        self.assertEqual(cl.validate_coupon(ok, self.db, TODAY, for_publish=True), [])
        bad = coupon(type="tracking_code", code="GSPENDING", tracking_code_id="plum-pend")
        self.assertTrue(any("not approved" in e for e in cl.validate_coupon(bad, self.db, TODAY)))

    def test_expiry_and_auto_expire(self):
        c = coupon(expiry_date="2026-12-01")
        self.db["coupons"] = [c]
        self.assertEqual(cl.effective_status(c, TODAY), "expired")
        self.assertFalse(cl.is_live(c, self.db, TODAY))
        self.assertEqual(cl.auto_expire(self.db, TODAY), ["plum-15"])
        self.assertEqual((c["status"], c["published"]), ("expired", False))

    def test_verify_is_explicit_and_needs_note(self):
        c = coupon(status="unverified", verified_at=None, published=False)
        with self.assertRaises(ValueError):
            cl.verify(c, "owner", "")
        cl.verify(c, "owner", "checked on Admitad coupons page", when="2026-12-10T09:00:00")
        self.assertEqual((c["status"], c["verified_at"]), ("active", "2026-12-10T09:00:00"))
        cl.publish(c, self.db, TODAY)
        self.assertTrue(c["published"])

    def test_money_parsing(self):
        self.assertEqual(cl.to_paise("₹1,299.50"), 129950)
        self.assertEqual(cl.to_paise("499"), 49900)
        self.assertEqual(cl.to_paise(10), 1000)
        for bad in ("-5", "abc", "1.234", "1,2,3.4.5"):
            with self.assertRaises(ValueError):
                cl.to_paise(bad)
        self.assertEqual(cl.fmt_inr(129950), "₹1,299.50")


class TestRedirects(unittest.TestCase):
    def test_live_points_to_tracking_url_others_to_coupons_page(self):
        db = db_fixture()
        db["coupons"] = [coupon(), coupon(id="old-one", expiry_date="2026-11-01"), coupon(id="unpub", published=False),
                         coupon(id="evil", tracking_url="https://evil.example.com/steal")]
        rules = dict((l.split()[0], l.split()[1]) for l in cl.redirect_rules(db, TODAY))
        self.assertEqual(rules["/go/plum-15"], "https://ad.admitad.com/g/abc123/?i=5")
        self.assertEqual(rules["/go/old-one"], "/coupons.html")
        self.assertEqual(rules["/go/unpub"], "/coupons.html")
        self.assertEqual(rules["/go/evil"], "/coupons.html")       # host not allowlisted -> never redirected out
        self.assertTrue(all(l.endswith(" 302!") for l in cl.redirect_rules(db, TODAY)))

    def test_bad_ids_never_produce_rules(self):
        db = db_fixture()
        db["coupons"] = [coupon(id="../etc"), coupon(id="UPPER")]
        self.assertEqual(cl.redirect_rules(db, TODAY), [])


class TestPages(unittest.TestCase):
    def setUp(self):
        self.site = Path(tempfile.mkdtemp())
        (self.site / "assets").mkdir()
        (self.site / "assets" / "coupons.js").write_text("//")

    def tearDown(self):
        shutil.rmtree(self.site, ignore_errors=True)

    def test_empty_state_is_noindex_and_not_in_sitemap(self):
        sm = coupon_pages.build(self.site, NAV, db_fixture(), TODAY)
        self.assertEqual(sm, [])
        t = (self.site / "coupons.html").read_text()
        self.assertIn('content="noindex, follow"', t)
        self.assertIn("No live coupons yet", t)
        self.assertEqual(list((self.site / "coupons").glob("*.html")), [])

    def test_thresholds_cards_and_cleanup(self):
        db = db_fixture()
        db["coupons"] = [coupon(), coupon(id="plum-free-ship", type="deal", code=None, title="Free shipping",
                                          discount_type="none", discount_value=None)]
        sm = coupon_pages.build(self.site, NAV, db, TODAY)
        self.assertIn("coupons.html", sm)
        self.assertIn("coupons/beauty-grooming.html", sm)     # 2 coupons -> indexable
        self.assertIn("coupons/plum.html", sm)
        t = (self.site / "coupons.html").read_text()
        self.assertIn('href="/go/plum-15" rel="sponsored nofollow noopener"', t)
        self.assertIn('data-code="PLUM15"', t)
        self.assertIn("Affiliate", t)
        self.assertIn("No code needed", t)                      # deal card
        self.assertIn('"@type": "ItemList"', t)
        self.assertNotIn('"Offer"', t)                          # no price/offer schema
        # one coupon left -> brand page becomes noindex; removed coupon's pages are cleaned up
        db["coupons"] = [coupon()]
        sm = coupon_pages.build(self.site, NAV, db, TODAY)
        self.assertNotIn("coupons/plum.html", sm)
        self.assertIn('content="noindex, follow"', (self.site / "coupons" / "plum.html").read_text())
        db["coupons"] = []
        coupon_pages.build(self.site, NAV, db, TODAY)
        self.assertEqual(list((self.site / "coupons").glob("*.html")), [])

    def test_expired_or_unverified_never_rendered(self):
        db = db_fixture()
        db["coupons"] = [coupon(expiry_date="2026-11-30"), coupon(id="nv", verified_at=None)]
        coupon_pages.build(self.site, NAV, db, TODAY)
        t = (self.site / "coupons.html").read_text()
        self.assertNotIn("PLUM15", t)
        self.assertIn("No live coupons yet", t)

    def test_exclusive_and_tracking_codes_use_reveal(self):
        db = db_fixture()
        db["coupons"] = [coupon(type="tracking_code", code="GOINGSOCIAL", tracking_code_id="plum-gsd")]
        coupon_pages.build(self.site, NAV, db, TODAY)
        t = (self.site / "coupons.html").read_text()
        self.assertIn("data-reveal", t)
        self.assertIn("data-masked", t)


class TestAdminCli(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        cl.save(db_fixture() | {"_about": {}}, self.dir)

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def run_cli(self, *args):
        return coupon_admin.main(list(args), dir_=self.dir)

    def test_add_verify_publish_flow(self):
        self.run_cli("add-coupon", "--id", "plum-20", "--brand", "plum", "--campaign", "ad-plum", "--type", "code",
                     "--code", "PLUM20", "--title", "20% off", "--category", "beauty-grooming", "--discount", "percent:20",
                     "--expiry", "2099-01-01", "--tracking-url", "https://ad.admitad.com/g/zz")
        c = next(x for x in cl.load(self.dir)["coupons"] if x["id"] == "plum-20")
        self.assertEqual((c["status"], c["published"]), ("unverified", False))
        with self.assertRaises(SystemExit):
            self.run_cli("publish", "plum-20")                  # not verified yet
        self.run_cli("verify", "plum-20", "--by", "owner", "--note", "checked on Admitad")
        self.run_cli("publish", "plum-20")
        self.assertTrue(cl.is_live(next(x for x in cl.load(self.dir)["coupons"] if x["id"] == "plum-20"), cl.load(self.dir)))

    def test_invalid_coupon_rejected_and_csv_roundtrip(self):
        with self.assertRaises(SystemExit):
            self.run_cli("add-coupon", "--id", "bad", "--brand", "plum", "--type", "code", "--title", "x",
                         "--category", "beauty-grooming", "--tracking-url", "https://www.amazon.in/x")
        self.run_cli("add-coupon", "--id", "plum-deal", "--brand", "plum", "--campaign", "ad-plum", "--type", "deal",
                     "--title", "Free gift", "--category", "beauty-grooming", "--tracking-url", "https://ad.admitad.com/g/d")
        out = self.dir / "c.csv"
        self.run_cli("export-csv", str(out))
        rows = list(csv.DictReader(open(out)))
        self.assertEqual(rows[0]["id"], "plum-deal")
        rows[0]["title"] = "Free gift with ₹999+"
        with open(out, "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows(rows + [{**rows[0], "id": "x-bad", "tracking_url": "http://nope"}])
        self.assertEqual(self.run_cli("import-csv", str(out)), 1)   # one failed row reported, good row saved
        self.assertEqual(next(x for x in cl.load(self.dir)["coupons"] if x["id"] == "plum-deal")["title"], "Free gift with ₹999+")


class FakeAdapter(nets.Adapter):
    id, name = "cuelinks", "Fake"

    def __init__(self, offers):
        self.offers = offers

    def get_offers(self):
        return self.offers


class TestSync(unittest.TestCase):
    def test_offers_import_unverified_and_need_registered_campaign(self):
        db = db_fixture()
        offers = [{"external_id": "9", "title": "10% off", "code": "WOW10", "type": "code", "campaign_external_id": "222",
                   "tracking_url": "https://linksredirect.com/?pub=1&url=x", "expiry_date": "2026-12-31", "percent_off": "10"},
                  {"external_id": "10", "title": "x", "code": None, "type": "deal", "campaign_external_id": "999",
                   "tracking_url": "https://linksredirect.com/y"},
                  {"external_id": "11", "title": "y", "code": "Z1", "type": "code", "campaign_external_id": "333",
                   "tracking_url": "https://linksredirect.com/z"}]
        s = coupon_sync.sync_offers(db, "cuelinks", FakeAdapter(offers), TODAY)
        self.assertEqual((s["added"], s["skipped_no_campaign"], s["skipped_policy"]), (1, 1, 1))
        c = db["coupons"][0]
        self.assertEqual((c["status"], c["published"], c["verified_at"], c["discount_value"]), ("unverified", False, None, 10))
        cl.verify(c, "owner", "checked")
        cl.publish(c, db, TODAY)
        offers[0]["code"] = "WOW15"                              # network changed the code -> re-verify required
        coupon_sync.sync_offers(db, "cuelinks", FakeAdapter(offers[:1]), TODAY)
        self.assertEqual((c["published"], c["verified_at"], c["code"]), (False, None, "WOW15"))

    def test_missing_credentials_raise_not_configured(self):
        a = nets.get("cuelinks", env=lambda k, d="": "")
        with self.assertRaises(nets.NotConfigured):
            a.get_offers()
        with self.assertRaises(nets.NotConfigured):
            nets.get("admitad", env=lambda k, d="": "").get_conversions()

    def test_cuelinks_mapping_uses_documented_fields(self):
        calls = []

        def http(method, url, headers=None, body=None):
            calls.append((url, headers))
            if "/offers" in url:
                return {"data": [{"id": 5, "title": "Flat 200 off", "coupon_code": "SAVE200", "campaign_id": 222,
                                  "tracking_url": "https://linksredirect.com/a", "end_date": "2026-12-31T23:59:59"}],
                        "meta": {"next_page": None}}
            return {"data": [{"id": 77, "campaign_id": 222, "sale_amount": "1499.00", "user_commission": "74.95",
                              "currency": "INR", "status": "validated", "transaction_date": "2026-12-05T10:00:00"}],
                    "meta": {"next_page": None}}
        a = nets.get("cuelinks", http=http, env=lambda k, d="": "KEY" if k == "CUELINKS_API_KEY" else d)
        o = a.get_offers()[0]
        self.assertEqual((o["code"], o["expiry_date"], o["campaign_external_id"]), ("SAVE200", "2026-12-31", "222"))
        t = a.get_conversions("2026-12-01", "2026-12-07")[0]
        self.assertEqual((t["order_value_paise"], t["commission_paise"], t["status"]), (149900, 7495, "approved"))
        self.assertTrue(calls[0][0].startswith("https://developers.cuelinks.com/pub_api/v3/offers?"))
        self.assertEqual(calls[0][1]["Authorization"], "Token KEY")


class TestConversions(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.store = self.tmp / "conv.json"

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def csv(self, rows, header=("Action ID", "Status", "Cart", "Payment", "Currency", "Action date", "Promocode")):
        p = self.tmp / "r.csv"
        with open(p, "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(header)
            w.writerows(rows)
        return p

    def test_valid_import_status_mapping_and_dedupe(self):
        p = self.csv([["1001", "approved", "1,499.00", "74.95", "INR", "05.12.2026", "GOINGSOCIAL"],
                      ["1002", "pending", "999", "50", "INR", "2026-12-06", ""],
                      ["1003", "declined", "500", "25", "INR", "2026-12-06", ""],
                      ["1001", "approved", "1499", "74.95", "INR", "2026-12-05", ""]])
        r = ci.import_csv(p, "admitad", store_path=self.store)
        self.assertEqual((r["valid"], r["added"], len(r["failed"])), (3, 3, 1))     # in-file duplicate reported
        items = {x["transaction_id"]: x for x in ci.load_store(self.store)["items"]}
        self.assertEqual((items["1001"]["order_value_paise"], items["1001"]["commission_paise"], items["1001"]["status"]),
                         (149900, 7495, "approved"))
        self.assertEqual(items["1003"]["status"], "reversed")
        self.assertEqual(items["1001"]["transaction_date"], "2026-12-05")
        # re-import with a status change: updated, not duplicated
        p2 = self.csv([["1002", "approved", "999", "50", "INR", "2026-12-06", ""]])
        r2 = ci.import_csv(p2, "admitad", store_path=self.store)
        self.assertEqual((r2["added"], r2["updated"]), (0, 1))
        self.assertEqual(len(ci.load_store(self.store)["items"]), 3)

    def test_invalid_rows_and_missing_columns(self):
        p = self.csv([["2001", "weird", "10", "1", "INR", "2026-12-01", ""], ["2002", "approved", "10", "abc", "INR", "2026-12-01", ""],
                      ["", "approved", "10", "1", "INR", "2026-12-01", ""], ["2003", "approved", "10", "1", "RUPEES", "2026-12-01", ""],
                      ["2004", "approved", "10", "1", "INR", "not-a-date", ""]])
        r = ci.import_csv(p, "admitad", dry_run=True, store_path=self.store)
        self.assertEqual((r["valid"], len(r["failed"])), (0, 5))
        self.assertFalse(self.store.exists())                   # dry run writes nothing
        with self.assertRaises(ValueError):
            ci.import_csv(self.csv([["1"]], header=("Foo",)), "admitad", store_path=self.store)


class TestReport(unittest.TestCase):
    def test_sales_and_commission_separated_with_filters_and_attribution(self):
        db = db_fixture()
        db["coupons"] = [coupon(type="tracking_code", code="GOINGSOCIAL", tracking_code_id="plum-gsd")]
        convs = [
            {"network": "admitad", "transaction_id": "1", "status": "approved", "order_value_paise": 100000, "commission_paise": 5000,
             "currency": "INR", "transaction_date": "2026-12-05", "coupon_code": "GOINGSOCIAL", "campaign_external_id": "111"},
            {"network": "admitad", "transaction_id": "2", "status": "pending", "order_value_paise": 50000, "commission_paise": 2500,
             "currency": "INR", "transaction_date": "2026-12-06", "campaign_external_id": "111"},
            {"network": "admitad", "transaction_id": "3", "status": "reversed", "order_value_paise": 20000, "commission_paise": 1000,
             "currency": "INR", "transaction_date": "2026-12-06", "campaign_external_id": "111"},
            {"network": "cuelinks", "transaction_id": "4", "status": "paid", "order_value_paise": 30000, "commission_paise": 900,
             "currency": "INR", "transaction_date": "2026-11-01", "campaign_external_id": "222"}]
        rep = cr.build(db, convs, dt.date(2026, 12, 1), dt.date(2026, 12, 31))
        s = rep["summary"]
        self.assertEqual((s["orders"], s["referred_sales_paise"]), (2, 150000))       # reversed + out-of-range excluded
        self.assertEqual((s["commission_approved_paise"], s["commission_pending_paise"], s["commission_reversed_paise"],
                          s["commission_paid_paise"]), (5000, 2500, 1000, 0))
        self.assertIsNone(s["affiliate_clicks"])                                     # no GA4 export -> unavailable
        self.assertEqual(rep["by_coupon"]["plum-15"]["commission"], 5000)             # coupon-level only via reported code
        self.assertEqual(rep["by_coupon"]["(not attributed to a coupon)"]["orders"], 1)
        self.assertEqual(rep["by_merchant"]["plum"]["orders"], 2)
        only = cr.build(db, convs, dt.date(2026, 12, 1), dt.date(2026, 12, 31), status="pending")
        self.assertEqual(only["summary"]["orders"], 1)
        md = cr.render_md(rep, db, dt.date(2026, 12, 1), dt.date(2026, 12, 31), "")
        self.assertIn("| Affiliate clicks (Get deal) | unavailable |", md)
        self.assertIn("Approved commission | ₹50", md)

    def test_private_outputs_are_gitignored(self):
        ig = (ROOT / ".gitignore").read_text()
        self.assertIn("data/private/", ig)
        self.assertIn("reports/private/", ig)


class TestCouponJs(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_node_unit_tests_pass(self):
        r = subprocess.run(["node", "--test", str(ROOT / "tests" / "js" / "coupons.test.mjs")], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout[-2000:] + r.stderr[-800:])


class TestNetworkProgramSync(unittest.TestCase):
    """Joined programs -> brands/campaigns; India-only; trusted API coupons publish only for approved programs."""
    def db(self, trust=True):
        return {"brands": [], "campaigns": [], "coupons": [], "tracking_codes": [],
                "networks": [{"id": "admitad", "name": "Admitad", "active": True, "trust_api_coupons": trust}]}

    class Fake:
        def __init__(self, progs, offers):
            self.progs, self.offers = progs, offers
        def get_campaigns(self):
            return self.progs
        def get_offers(self):
            return self.offers

    def prog(self, pid, name, connected=True, regions=("IN",), coupons=True, site="https://www.example-brand.in"):
        return {"external_id": pid, "name": name, "site_url": site, "connected": connected, "coupon_traffic": coupons,
                "messenger_traffic": True, "categories": ["Электроника и бытовая техника"], "regions": list(regions), "logo_url": None}

    def offer(self, oid, pid, regions=("IN",), code="SAVE500"):
        return {"external_id": oid, "title": f"Offer {oid}", "description": "", "terms": "", "code": code, "type": "code",
                "tracking_url": "https://tjzuh.com/g/abc/", "start_date": None, "expiry_date": None,
                "campaign_external_id": pid, "campaign_name": "", "percent_off": None, "regions": list(regions)}

    def test_programs_registered_with_policy_and_market(self):
        db = self.db()
        fake = self.Fake([self.prog("1", "Acer [CPS] IN"), self.prog("2", "AliExpress WW", regions=("US", "GB")),
                          self.prog("3", "Havells [CPS] IN", connected=False), self.prog("4", "NoCoupons [CPS] IN", coupons=False)], [])
        coupon_sync.sync_campaigns(db, "admitad", fake)
        camps = {c["external_id"]: c for c in db["campaigns"]}
        self.assertEqual((camps["1"]["status"], camps["1"]["coupon_policy"], camps["1"]["brand"]), ("active", "allowed", "acer"))
        self.assertEqual((camps["2"]["status"], camps["2"]["coupon_policy"]), ("excluded", "not_allowed"))
        self.assertEqual(camps["3"]["status"], "pending")
        self.assertEqual(camps["4"]["coupon_policy"], "not_allowed")

    def test_trusted_publish_only_approved_india_coupons(self):
        db = self.db()
        fake = self.Fake([self.prog("1", "Acer [CPS] IN"), self.prog("3", "Havells [CPS] IN", connected=False)],
                         [self.offer("a", "1"), self.offer("b", "1", regions=("GB",)), self.offer("c", "3")])
        coupon_sync.sync_campaigns(db, "admitad", fake)
        stats = coupon_sync.sync_offers(db, "admitad", fake)
        live = {c["external_id"] for c in cl.live_coupons(db)}
        self.assertEqual(live, {"a"})                                  # GB-only skipped, pending program not shown
        self.assertEqual(stats.get("skipped_market"), 1)
        a = next(c for c in db["coupons"] if c["external_id"] == "a")
        self.assertEqual(a["verified_by"], "admitad-api")
        self.assertIn("tjzuh.com", next(c for c in db["campaigns"] if c["external_id"] == "1")["tracking_hosts"])

    def test_untrusted_network_keeps_coupons_unverified(self):
        db = self.db(trust=False)
        fake = self.Fake([self.prog("1", "Acer [CPS] IN")], [self.offer("a", "1")])
        coupon_sync.sync_campaigns(db, "admitad", fake)
        coupon_sync.sync_offers(db, "admitad", fake)
        self.assertEqual(cl.live_coupons(db), [])
        self.assertEqual(db["coupons"][0]["status"], "unverified")

    def test_program_losing_approval_stops_showing(self):
        db = self.db()
        fake = self.Fake([self.prog("1", "Acer [CPS] IN")], [self.offer("a", "1")])
        coupon_sync.sync_campaigns(db, "admitad", fake)
        coupon_sync.sync_offers(db, "admitad", fake)
        self.assertEqual(len(cl.live_coupons(db)), 1)
        fake.progs = [self.prog("1", "Acer [CPS] IN", connected=False)]
        coupon_sync.sync_campaigns(db, "admitad", fake)
        coupon_sync.sync_offers(db, "admitad", fake)
        self.assertEqual(cl.live_coupons(db), [])

    def test_amazon_program_never_imported(self):
        db = self.db()
        coupon_sync.sync_campaigns(db, "admitad", self.Fake([self.prog("9", "Amazon IN", site="https://www.amazon.in")], []))
        self.assertEqual(db["brands"], [])


class TestRefreshAgent(TestNetworkProgramSync):
    """Daily refresh: takedown of offers the network stops returning, history, real-date expiry, replacements,
    report, and API failures that keep existing coupons."""
    def setup_db(self):
        db = self.db()
        fake = self.Fake([self.prog("1", "Acer [CPS] IN")], [self.offer("a", "1"), self.offer("b", "1", code="TAB500")])
        coupon_sync.sync_campaigns(db, "admitad", fake)
        coupon_sync.sync_offers(db, "admitad", fake)
        return db, fake

    def test_offer_no_longer_returned_is_taken_down_not_deleted(self):
        db, fake = self.setup_db()
        fake.offers = [self.offer("a", "1")]
        st = coupon_sync.sync_offers(db, "admitad", fake)
        self.assertEqual(st["removed"], 1)
        b = next(c for c in db["coupons"] if c["external_id"] == "b")
        self.assertEqual((b["status"], b["published"]), ("paused", False))
        self.assertEqual(b["history"][-1]["note"], "no longer returned by the network")
        self.assertEqual({c["external_id"] for c in cl.live_coupons(db)}, {"a"})

    def test_api_failure_keeps_existing_coupons(self):
        db, fake = self.setup_db()
        def boom():
            raise RuntimeError("timeout")
        fake.get_offers = boom
        with self.assertRaises(RuntimeError):
            coupon_sync.sync_offers(db, "admitad", fake)
        self.assertEqual(len(cl.live_coupons(db)), 2)

    def test_changes_are_recorded_in_history(self):
        db, fake = self.setup_db()
        fake.offers = [self.offer("a", "1", code="NEWCODE"), self.offer("b", "1", code="TAB500")]
        coupon_sync.sync_offers(db, "admitad", fake)
        a = next(c for c in db["coupons"] if c["external_id"] == "a")
        self.assertTrue(any(h["field"] == "code" and h["old"] == "SAVE500" and h["new"] == "NEWCODE" for h in a["history"]))
        self.assertEqual(a["verification_type"], "network")

    def test_expiry_by_real_date_and_no_default_expiry(self):
        db, fake = self.setup_db()
        a = next(c for c in db["coupons"] if c["external_id"] == "a")
        self.assertIsNone(a["expiry_date"])                       # unknown stays unknown (no default 30 days)
        a["expiry_date"] = "2026-11-01"
        ids = cl.auto_expire(db, dt.date(2026, 11, 29))
        self.assertIn(a["id"], ids)
        self.assertNotIn(a, cl.live_coupons(db, dt.date(2026, 11, 29)))

    def test_refresh_report_replacements_and_errors(self):
        tmp = Path(tempfile.mkdtemp())
        try:
            db, fake = self.setup_db()
            a = next(c for c in db["coupons"] if c["external_id"] == "a")
            a["expiry_date"] = "2026-11-01"
            cl.save(db, tmp)
            with mock.patch.object(nets, "get", lambda nid: fake), mock.patch.object(nets, "ADAPTERS", {"admitad": object}):
                summary, errors = coupon_sync.refresh(dt.date(2026, 11, 29), dir_=tmp, report_dir=tmp / "r")
            self.assertEqual(errors, [])
            rep = (tmp / "r" / "2026-11-29.md").read_text()
            self.assertIn("replacement by campaign", rep)            # 'b' replaces the expired 'a'
            def boom():
                raise RuntimeError("API down")
            fake.get_offers = boom
            with mock.patch.object(nets, "get", lambda nid: fake), mock.patch.object(nets, "ADAPTERS", {"admitad": object}):
                summary, errors = coupon_sync.refresh(dt.date(2026, 11, 29), dir_=tmp, report_dir=tmp / "r")
            self.assertTrue(errors and "API down" in errors[0])
            self.assertEqual(len(cl.live_coupons(cl.load(tmp), dt.date(2026, 11, 29))), 1)   # 'b' still live
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
