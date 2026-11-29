"""Coupon distribution coordinator, Telegram coupon posts, Pinterest coupon items, community coupon mentions,
richer coupon pages, coupon SEO checks and the growth report. Fixtures only; no network."""
import datetime as dt
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import coupons_lib as cl  # noqa: E402
import coupon_distribute as cd  # noqa: E402
import coupon_pages  # noqa: E402
import seo_rules  # noqa: E402
import community_draft  # noqa: E402
import community_common as cc  # noqa: E402
import growth_daily_report as gdr  # noqa: E402
import gs_common as gs  # noqa: E402

TODAY = dt.date(2026, 12, 1)


def fixture_db(n_brands=2, traffic=("coupons", "messengers")):
    db = {"brands": [], "campaigns": [], "coupons": [], "tracking_codes": [],
          "networks": [{"id": "admitad", "name": "Admitad", "active": True}]}
    for i in range(n_brands):
        slug = f"brand{i}"
        db["brands"].append({"slug": slug, "name": f"Brand{i}", "website_url": f"https://brand{i}.in", "categories": ["electronics"],
                             "allowed_hosts": [f"brand{i}.in"], "active": True})
        db["campaigns"].append({"id": f"admitad-{i}", "network": "admitad", "external_id": str(i), "brand": slug, "name": slug,
                                "status": "active", "coupon_policy": "allowed", "approved_traffic": list(traffic),
                                "tracking_hosts": ["tjzuh.com"]})
        for j in range(2):
            db["coupons"].append({"id": f"admitad-{i}{j}", "brand": slug, "campaign": f"admitad-{i}", "network": "admitad",
                                  "type": "code", "code": f"SAVE{i}{j}", "title": f"Offer {i}{j}", "description": "", "terms": "",
                                  "category": "electronics", "start_date": None, "expiry_date": None,
                                  "tracking_url": "https://tjzuh.com/g/x/", "currency": "INR", "external_id": f"{i}{j}",
                                  "discount_type": "other", "discount_value": None, "min_order_paise": None, "status": "active",
                                  "published": True, "featured": False, "exclusive": False, "exclusive_grant_note": None,
                                  "verified_at": "2026-11-30T10:00:00", "verified_by": "admitad-api", "verification_note": "x",
                                  "source": "admitad-api"})
    return db


class Tmp(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.pubs = self.tmp / "publications.json"

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)


class TestCoordinator(Tmp):
    def test_live_only_caps_and_one_per_merchant(self):
        db = fixture_db()
        self.assertEqual(len(cl.live_coupons(db, TODAY)), 4)
        picks = cd.choose(db, cd.load(self.pubs), "pinterest", TODAY, day_cap=3, run_cap=99)
        self.assertEqual(len(picks), 2)                       # one coupon per merchant per run
        self.assertEqual({c["brand"] for c in picks}, {"brand0", "brand1"})

    def test_no_duplicate_unless_offer_changed(self):
        db = fixture_db(1)
        d = cd.load(self.pubs)
        c = db["coupons"][0]
        cd.log(d, c, "telegram", status="published", content_id=1)
        cd.save(d, self.pubs)
        picks = cd.choose(db, cd.load(self.pubs), "telegram", TODAY + dt.timedelta(days=1), 5, 5)
        self.assertNotIn(c["id"], [p["id"] for p in picks])
        c["code"] = "CHANGED"                                 # material change -> eligible again
        picks = cd.choose(db, cd.load(self.pubs), "telegram", TODAY + dt.timedelta(days=1), 5, 5)
        self.assertIn(c["id"], [p["id"] for p in picks])

    def test_telegram_only_where_messenger_traffic_allowed(self):
        db = fixture_db(1, traffic=("coupons",))
        self.assertEqual(cd.choose(db, cd.load(self.pubs), "telegram", TODAY, 2, 1), [])
        self.assertEqual(len(cd.choose(db, cd.load(self.pubs), "pinterest", TODAY, 2, 1)), 1)


class TestTelegram(Tmp):
    def test_post_content_cap_and_log(self):
        db = fixture_db()
        sent = []
        sender = lambda token, chat, text, preview_url=None: sent.append((text, preview_url)) or {"result": {"message_id": 42}}
        env = lambda k, d="": {"TELEGRAM_BOT_TOKEN": "t", "TELEGRAM_CHANNEL": "@goingsocial"}.get(k, d)
        out = cd.run_telegram(today=TODAY, db=db, pubs_path=self.pubs, sender=sender, env=env)
        self.assertIn("posted", out)
        text, preview = sent[0]
        self.assertIn("<code>SAVE", text)
        self.assertIn("#ad · affiliate link", text)
        self.assertIn("/coupons", text)
        self.assertNotIn("amazon", text.lower())
        log = cd.load(self.pubs)["items"][0]
        self.assertEqual((log["platform"], log["status"], log["content_id"], log["url"]),
                         ("telegram", "published", 42, "https://t.me/goingsocial/42"))
        cd.run_telegram(today=TODAY, db=db, pubs_path=self.pubs, sender=sender, env=env)
        self.assertEqual(len(sent), 1)                         # default: max 1 coupon post per day
        env2 = lambda k, d="": {"TELEGRAM_BOT_TOKEN": "t", "TELEGRAM_CHANNEL": "@goingsocial", "COUPON_TELEGRAM_DAY_CAP": "2"}.get(k, d)
        cd.run_telegram(today=TODAY, db=db, pubs_path=self.pubs, sender=sender, env=env2)
        cd.run_telegram(today=TODAY, db=db, pubs_path=self.pubs, sender=sender, env=env2)
        self.assertEqual(len(sent), 2)                         # override 2/day, still 1 per run
        self.assertNotEqual(sent[0][0].split("\n")[0], sent[1][0].split("\n")[0])  # rotated merchant

    def test_dry_run_and_switch(self):
        db = fixture_db(1)
        boom = lambda *a, **k: (_ for _ in ()).throw(AssertionError("must not send"))
        env = lambda k, d="": {"TELEGRAM_BOT_TOKEN": "t", "TELEGRAM_CHANNEL": "@x"}.get(k, d)
        self.assertIn("would post", cd.run_telegram(True, TODAY, db, self.pubs, boom, env))
        self.assertFalse(self.pubs.exists())
        off = lambda k, d="": {"ENABLE_COUPON_TELEGRAM": "0"}.get(k, d)
        self.assertIn("off", cd.run_telegram(False, TODAY, db, self.pubs, boom, off))

    def test_send_failure_is_logged(self):
        db = fixture_db(1)
        def fail(*a, **k):
            raise RuntimeError("telegram 500")
        env = lambda k, d="": {"TELEGRAM_BOT_TOKEN": "t", "TELEGRAM_CHANNEL": "@x"}.get(k, d)
        cd.run_telegram(False, TODAY, db, self.pubs, fail, env)
        self.assertEqual(cd.load(self.pubs)["items"][0]["status"], "error")


class TestPinterest(Tmp):
    def test_selection_capped_and_feed_list_live_only(self):
        db = fixture_db(3)
        env = lambda k, d="": d
        picks = cd.select_pinterest(today=TODAY, db=db, pubs_path=self.pubs, env=env)
        self.assertEqual(len(picks), 2)                        # 2 new per day
        self.assertEqual(cd.select_pinterest(today=TODAY, db=db, pubs_path=self.pubs, env=env), [])
        feed = cd.pinterest_feed_coupons(TODAY, db, self.pubs)
        self.assertEqual(len(feed), 2)
        feed[0]["status"] = "expired"
        self.assertEqual(len(cd.pinterest_feed_coupons(TODAY, db, self.pubs)), 1)


class TestCommunityCouponNote(unittest.TestCase):
    def item(self, title, platform="quora", answer_only=False):
        return {"id": "q1", "platform": platform, "title": title, "excerpt": "", "answer_only": answer_only, "status": "discovered"}

    def test_only_when_question_names_the_merchant(self):
        db = fixture_db(1)
        base = "Helpful answer sentence one about choosing laptops. Another helpful sentence follows here.\n\n" + cc.DISCLOSURE
        with mock.patch.object(cc, "link_allowed", lambda it: True):
            text, cid = community_draft.coupon_note(self.item("Is Brand0 good for students?"), base, db, TODAY)
            self.assertEqual(cid, "admitad-00")
            self.assertIn("/coupons/brand0.html?utm_source=quora", text)
            self.assertIn(cc.DISCLOSURE_LINK, text)
            self.assertFalse(cc.CLAIM_RE.search(text))         # no discount amounts
            self.assertEqual(community_draft.coupon_note(self.item("Which laptop to buy?"), base, db, TODAY)[1], None)
            self.assertEqual(community_draft.coupon_note(self.item("Brand0 laptop?", answer_only=True), base, db, TODAY)[1], None)
        with mock.patch.object(cc, "link_allowed", lambda it: False):
            self.assertEqual(community_draft.coupon_note(self.item("Brand0 laptop?"), base, db, TODAY)[1], None)


class TestPagesAndSeo(Tmp):
    def build(self, db):
        site = self.tmp / "site"
        (site / "guides").mkdir(parents=True)
        (site / "assets").mkdir()
        (site / "guides" / "budget-earbuds-smartwatches-power-banks.html").write_text("<html></html>")
        with mock.patch.object(coupon_pages.L, "page", lambda **k: (
                f'<html><head><title>{k["title"]}</title><meta name="description" content="{k["desc"]}">'
                f'<link rel="canonical" href="https://x{k["path"]}">'
                + (f'<meta name="robots" content="{k["robots"]}">' if k.get("robots") else "") + f'</head><body>{k["body"]}</body></html>')):
            sm = coupon_pages.build(site, {"cats": [], "collections": [], "total": 0}, db, TODAY)
        return site, sm

    def test_brand_page_content_links_and_unique_titles(self):
        db = fixture_db(2)
        site, sm = self.build(db)
        b0 = (site / "coupons" / "brand0.html").read_text()
        self.assertIn("<title>Brand0 coupons & offers in India | Going Social Deals</title>", b0)
        self.assertIn("How to use a coupon code", b0)
        self.assertIn('href="/coupons/brand1.html"', b0)        # related merchant
        self.assertIn('href="/coupons/electronics.html"', b0)   # category
        self.assertIn('href="/guides/budget-earbuds-smartwatches-power-banks.html"', b0)
        self.assertIn("2 coupon codes", b0)
        self.assertIn('href="/coupons/brand0.html"', (site / "coupons.html").read_text())  # hub links
        errs, warns = seo_rules.coupon_page_issues(site, set(sm), {c["id"] for c in cl.live_coupons(db, TODAY)})
        self.assertEqual(errs, [])
        self.assertFalse([w for w in warns if "duplicate" in w or "orphan" in w])

    def test_seo_check_flags_expired_coupon_and_sitemap_mismatch(self):
        db = fixture_db(1)
        site, sm = self.build(db)
        errs, _ = seo_rules.coupon_page_issues(site, set(sm) - {"coupons/brand0.html"}, {"admitad-00"})
        self.assertTrue(any("not live" in x for x in errs))
        self.assertTrue(any("missing from sitemap" in x for x in errs))


class TestGrowthReport(Tmp):
    def test_report_has_sections_and_no_revenue(self):
        db = fixture_db(1)
        site = self.tmp / "site"
        (site / "coupons").mkdir(parents=True)
        (site / "sitemap.xml").write_text("<urlset><url><loc>https://x/</loc></url></urlset>")
        with mock.patch.object(cd, "PUBS", self.pubs), mock.patch.object(gs, "DATA", self.tmp / "data"):
            path, data = gdr.write(TODAY.isoformat(), db, site, self.tmp / "out")
        text = path.read_text()
        for h in ("## Website", "## SEO", "## Distribution"):
            self.assertIn(h, text)
        self.assertIn("Search Console: unavailable", text)
        self.assertFalse(re.search(r"₹\s?\d|commission\s*[:=]\s*\d", text, re.I))
        self.assertEqual(data["website"]["live"], 2)


if __name__ == "__main__":
    unittest.main()
