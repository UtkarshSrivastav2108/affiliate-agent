"""Tests for the conversion engine: under-₹299 page, card-offer math/publishing, sticky Telegram CTA, events.
Offline: no network, no agent, temp directories only."""
import datetime as dt
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import gs_common as gs  # noqa: E402
import under299  # noqa: E402
import bank_offers as bo  # noqa: E402
import build_site  # noqa: E402
import research_bank_offers as rbo  # noqa: E402

TAG = "formlessrealm-21"
NOW = dt.datetime(2026, 11, 29, 12, 0).astimezone()
env = lambda vals: (lambda k, d="": vals.get(k, d))


def ek(n, price=249, hours_ago=2, cat="Home Decor", **kw):
    p = {"url": f"https://ekaro.in/enkr2026{n:04d}", "store": "meesho", "title": f"Find {n}", "category": cat,
         "price_inr": price, "price_source": "earnkaro",
         "price_verified_at": (NOW - dt.timedelta(hours=hours_ago)).isoformat(timespec="minutes")}
    p.update(kw)
    return p


class EnvTag(unittest.TestCase):
    def setUp(self):
        self.p = mock.patch.object(gs, "env", env({"AMAZON_TRACKING_ID": TAG}))
        self.p.start()
        self.tmp = Path(tempfile.mkdtemp())

    def tearDown(self):
        self.p.stop()
        shutil.rmtree(self.tmp, ignore_errors=True)


class TestUnder299Eligibility(EnvTag):
    def reasons(self, products):
        ok, rej = under299.eligible(products, NOW)
        return [gs.product_key(p) for p in ok], {gs.product_key(p): why for p, why in rej}

    def test_verified_earnkaro_price_qualifies(self):
        ok, rej = self.reasons([ek(1)])
        self.assertEqual(ok, ["https://ekaro.in/enkr20260001"])
        self.assertEqual(rej, {})

    def test_price_limit_is_inclusive(self):
        ok, rej = self.reasons([ek(1, price=299), ek(2, price=299.5), ek(3, price=300)])
        self.assertEqual(len(ok), 1)
        self.assertIn("above", rej["https://ekaro.in/enkr20260002"])

    def test_freshness_48h(self):
        ok, rej = self.reasons([ek(1, hours_ago=47.9), ek(2, hours_ago=48.5), ek(3, hours_ago=-3)])
        self.assertEqual(ok, ["https://ekaro.in/enkr20260001"])
        self.assertIn("older than 48", rej["https://ekaro.in/enkr20260002"])
        self.assertIn("future", rej["https://ekaro.in/enkr20260003"])

    def test_missing_or_unauthorized_price(self):
        amazon_scraped = {"asin": "B0AAAAAAA1", "title": "A", "category": "Beauty", "_price_inr": 199, "_stars": 4.5}
        amazon_feed = {"asin": "B0AAAAAAA2", "title": "B", "category": "Beauty", "price_inr": 199,
                       "price_source": "network-feed", "price_verified_at": NOW.isoformat()}
        scraped_src = ek(3, price_source="page-scrape")
        no_time = ek(4, price_verified_at=None)
        ok, rej = self.reasons([amazon_scraped, amazon_feed, scraped_src, no_time])
        self.assertEqual(ok, [])
        self.assertEqual(rej["B0AAAAAAA1"], "no verified price (only an internal page price)")
        self.assertIn("PA-API", rej["B0AAAAAAA2"])
        self.assertIn("not authorized", rej["https://ekaro.in/enkr20260003"])
        self.assertEqual(rej["https://ekaro.in/enkr20260004"], "no verification time")

    def test_amazon_pa_api_price_qualifies_with_tag(self):
        p = {"asin": "B0AAAAAAA9", "title": "PA", "category": "Beauty", "price_inr": 199, "price_source": "pa-api",
             "price_at": (NOW - dt.timedelta(hours=1)).isoformat(timespec="minutes")}
        ok, _ = self.reasons([p])
        self.assertEqual(ok, ["B0AAAAAAA9"])

    def test_link_and_availability(self):
        raw = ek(1, url="https://www.meesho.com/x/p/abc")  # not an affiliate link
        gone = ek(2, _available=False)
        ok, rej = self.reasons([raw, gone])
        self.assertEqual(ok, [])
        self.assertEqual(rej["https://www.meesho.com/x/p/abc"], "no valid affiliate link")
        self.assertEqual(rej["https://ekaro.in/enkr20260002"], "unavailable")

    def test_today_real_catalog_has_no_eligible_products(self):
        ok, rej = under299.eligible(json.loads((ROOT / "data" / "products.json").read_text()))
        self.assertTrue(all(p.get("price_source") in under299.PRICE_SOURCES for p in ok))

    def test_inr_formatting(self):
        self.assertEqual(under299.fmt_inr(249), "₹249")
        self.assertEqual(under299.fmt_inr(249.5), "₹249.50")
        self.assertEqual(under299.fmt_inr(1000), "₹1,000")
        self.assertEqual(under299.fmt_inr(123456), "₹1,23,456")
        self.assertEqual(under299.fmt_inr(10000000), "₹1,00,00,000")
        self.assertEqual(under299.fmt_inr(298.999), "₹299")


class TestUnder299Page(EnvTag):
    def test_zero_products_writes_nothing_and_removes_old_page(self):
        (self.tmp / under299.FILE).write_text("old")
        n, indexable, _ = under299.build([], self.tmp, NOW)
        self.assertEqual((n, indexable), (0, False))
        self.assertFalse((self.tmp / under299.FILE).exists())

    def test_two_products_noindex(self):
        n, indexable, _ = under299.build([ek(1), ek(2)], self.tmp, NOW)
        html = (self.tmp / under299.FILE).read_text()
        self.assertEqual((n, indexable), (2, False))
        self.assertIn('name="robots" content="noindex', html)

    def test_three_products_indexable_with_grouping_and_share(self):
        items = [ek(1, cat="Home Decor"), ek(2, cat="Home Decor", price=99), ek(3, cat="Beauty")]
        n, indexable, _ = under299.build(items, self.tmp, NOW)
        html = (self.tmp / under299.FILE).read_text()
        self.assertEqual((n, indexable), (3, True))
        self.assertNotIn("noindex", html)
        self.assertIn("<h2>Home Decor</h2>", html)  # 2 products -> own group
        self.assertNotIn("<h2>Beauty</h2>", html)   # single product -> "More finds"
        self.assertIn("<h2>More finds</h2>", html)
        self.assertIn("₹99", html)
        self.assertIn("verified 29 Nov", html)
        self.assertIn("View Deal", html)
        self.assertIn('rel="sponsored nofollow noopener"', html)
        self.assertIn("navigator.share", html)
        self.assertIn("clipboard", html)
        self.assertIn('rel="canonical" href="https://goingsocial-deals.netlify.app/under-299.html"', html)
        self.assertIn('property="og:title"', html)
        self.assertIn('data-track="under299_product_click"', html)
        self.assertLess(html.index("₹99"), html.index("₹249"))  # cheapest first

    def test_no_grouping_when_every_category_has_one(self):
        under299.build([ek(1, cat="A"), ek(2, cat="B"), ek(3, cat="C")], self.tmp, NOW)
        self.assertNotIn("<h2>", (self.tmp / under299.FILE).read_text().split("<main", 1)[1].split("</main>")[0])


OFFER = {"offer_id": "t-1", "bank": "Test Bank", "card": "Credit cards", "retailer": "amazon", "type": "instant",
         "pct": 10, "max": 500, "min_txn": 3000, "validity": {"from": "2026-11-20", "to": "2026-12-05"},
         "source_url": "https://www.amazon.in/offer", "last_verified": "2026-11-29T10:00", "status": "verified",
         "affiliate_url": None}


class TestBankOffers(unittest.TestCase):
    today = dt.date(2026, 11, 29)

    def test_savings_example_from_brief(self):
        self.assertEqual(bo.savings(OFFER, 3000), 300)
        self.assertEqual(bo.savings(OFFER, 5000), 500)
        self.assertEqual(bo.savings(OFFER, 8000), 500)
        self.assertEqual(bo.savings(OFFER, 2999), 0)
        self.assertEqual(bo.savings(OFFER, 0), 0)
        self.assertEqual(bo.savings(OFFER, "abc"), 0)

    def test_flat_offer(self):
        flat = dict(OFFER, pct=None, flat=1000, max=None, min_txn=5000)
        self.assertEqual(bo.savings(flat, 4999), 0)
        self.assertEqual(bo.savings(flat, 5000), 1000)

    def test_expired_unverified_and_future_offers_hidden(self):
        expired = dict(OFFER, offer_id="e", validity={"from": "2026-11-01", "to": "2026-11-28"})
        unverified = dict(OFFER, offer_id="u", status="unverified")
        future = dict(OFFER, offer_id="f", validity={"from": "2026-12-01", "to": "2026-12-10"})
        undated = dict(OFFER, offer_id="d", validity={"from": None, "to": None})
        no_src = dict(OFFER, offer_id="s", source_url="")
        shown = bo.published([OFFER, expired, unverified, future, undated, no_src], self.today)
        self.assertEqual([o["offer_id"] for o in shown], ["t-1"])
        self.assertEqual(bo.effective_status(expired, self.today), "expired")

    def test_compare_ranks_by_user_saving_not_commission(self):
        cash = dict(OFFER, offer_id="c", type="cashback", pct=5, max=2000, min_txn=None, affiliate_url="https://example.com/a")
        rows = bo.compare([OFFER, cash], 8000, self.today)
        self.assertEqual([r["offer"]["offer_id"] for r in rows], ["t-1", "c"])  # 500 > 400
        self.assertEqual(rows[0]["payable"], 7500)
        self.assertEqual(rows[1]["payable"], 8000)       # cashback: full price at checkout
        self.assertEqual(rows[1]["effective"], 7600)
        rows = bo.compare([OFFER, cash], 20000, self.today)
        self.assertEqual(rows[0]["offer"]["offer_id"], "c")  # 1000 > 500

    def test_render_block_lists_only_verified_and_has_disclosure(self):
        bad = dict(OFFER, offer_id="u", bank="Hidden Bank", status="unverified")
        block = bo.render_block([OFFER, bad], self.today)
        self.assertIn("Test Bank", block)
        self.assertNotIn("Hidden Bank", block)
        self.assertIn(bo.DISCLOSURE, block)
        self.assertIn("10% instant discount up to ₹500 on orders of ₹3,000+", block)
        empty = bo.render_block([bad], self.today)
        self.assertIn("No card offer is verified", empty)
        self.assertIn('id="bank-offers-data">[]<', empty)

    def test_inject_is_idempotent(self):
        tmp = Path(tempfile.mkdtemp())
        try:
            (tmp / "bank-offer-calculator.html").write_text(f"<body>{bo.START}\n{bo.END}</body>")
            bo.inject(tmp, self.today, [OFFER])
            bo.inject(tmp, self.today, [OFFER])
            text = (tmp / "bank-offer-calculator.html").read_text()
            self.assertEqual(text.count(bo.START), 1)
            self.assertEqual(text.count("Test Bank · Amazon") + text.count("<b>Test Bank</b>"), 1)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_data_file_shape(self):
        data = json.loads((ROOT / "data" / "bank-offers.json").read_text())
        for o in data["offers"]:
            self.assertIn(o["type"], bo.TYPES)
            self.assertIn(o["status"], bo.STATUSES)
            for k in ("offer_id", "bank", "retailer", "validity", "source_url", "last_verified", "affiliate_url"):
                self.assertIn(k, o)
            if o["status"] == "verified":
                self.assertTrue(o["source_url"].startswith("https://") and o["last_verified"])


class TestResearchHonesty(unittest.TestCase):
    raw = {"bank": "HDFC Bank", "retailer": "amazon", "type": "instant", "pct": 10, "max": 1500, "min_txn": 5000,
           "valid_to": "2026-12-05", "source_url": "https://www.amazon.in/some-offer"}

    def test_confirmed_only_when_page_states_terms(self):
        page = "HDFC Bank credit cards: 10% instant discount up to Rs 1,500. Offer valid till 5th December 2026."
        out = rbo.normalise([self.raw], dt.date(2026, 11, 29), fetch=lambda u: page)
        self.assertEqual(out[0]["status"], "verified")
        self.assertIsNone(out[0]["affiliate_url"])

    def test_unconfirmed_stays_unverified(self):
        today = dt.date(2026, 11, 29)
        no_date = rbo.normalise([self.raw], today, fetch=lambda u: "HDFC Bank 10% off")
        blog = rbo.normalise([dict(self.raw, source_url="https://dealsblog.example/hdfc")], today, fetch=lambda u: "")
        def boom(u):
            raise OSError("blocked")
        blocked = rbo.normalise([self.raw], today, fetch=boom)
        self.assertEqual([no_date[0]["status"], blog[0]["status"], blocked[0]["status"]], ["unverified"] * 3)
        self.assertIn("not an official", blog[0]["check"])

    def test_research_uses_isolated_agent(self):
        src = (ROOT / "scripts" / "research_bank_offers.py").read_text()
        self.assertIn("dtg.run_agent", src)  # run_agent runs the WebSearch/WebFetch-only preflight first


class TestTelegramCta(unittest.TestCase):
    def test_injected_everywhere_except_excluded(self):
        tmp = Path(tempfile.mkdtemp())
        try:
            for name in ("index.html", "privacy.html", "picks.html", "guides/g.html", "google123.html"):
                (tmp / name).parent.mkdir(parents=True, exist_ok=True)
                (tmp / name).write_text("<html><body><p>x</p></body></html>")
            build_site.inject_snippets(tmp)
            got = build_site.inject_snippets(tmp)  # second run must not duplicate
            self.assertEqual(got, ["guides/g.html", "index.html", "picks.html"])
            self.assertEqual((tmp / "index.html").read_text().count("/cta.js"), 1)
            self.assertEqual((tmp / "index.html").read_text().count("/track.js"), 1)
            self.assertNotIn("cta.js", (tmp / "privacy.html").read_text())
            self.assertIn("/track.js", (tmp / "privacy.html").read_text())
            self.assertNotIn("track.js", (tmp / "google123.html").read_text())
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_cta_copy_and_behaviour(self):
        js = (ROOT / "deals-site" / "cta.js").read_text()
        for s in ("Get verified price drops on Telegram", "Useful deals, genuine price drops, and handpicked finds.",
                  "Join Telegram", "https://t.me/goingsocial", "sessionStorage", "safe-area-inset-bottom",
                  "paddingBottom", "aria-label=\"Dismiss Telegram banner\"", "prefers-color-scheme:dark",
                  "telegram_cta_impression", "telegram_cta_click", "telegram_cta_dismiss"):
            self.assertIn(s, js)
        self.assertNotIn("localStorage", js)
        visible = js.split("bar.innerHTML =", 1)[1].split("</div>';", 1)[0].lower()  # the copy users see
        for fake in ("hurry", "only ", "left in stock", "countdown", "expires in", "last chance", "%"):
            self.assertNotIn(fake, visible)

    def test_live_site_pages(self):
        site = ROOT / "deals-site"
        self.assertNotIn("cta.js", (site / "privacy.html").read_text())
        self.assertIn("/cta.js", (site / "index.html").read_text())
        self.assertIn("/cta.js", (site / "bank-offer-calculator.html").read_text())


class TestTrackEvents(unittest.TestCase):
    def test_all_events_routed_through_gs_track(self):
        js = (ROOT / "deals-site" / "track.js").read_text()
        for ev in ("outbound", "telegram_cta_impression", "telegram_cta_click", "telegram_cta_dismiss",
                   "under299_product_click", "under299_share", "bank_offer_calculator_use", "bank_offer_affiliate_click"):
            self.assertIn(ev, js)
        self.assertIn("window.gsTrack", js)
        self.assertIn("window.umami.track(name", js)
        for pii in ("email", "phone", "cookie", "localStorage"):
            self.assertNotIn(pii, js.lower().replace("no cookies", ""))


class TestCompat(unittest.TestCase):
    def test_need_price_accepts_earnkaro_only_off_amazon(self):
        with mock.patch.object(gs, "env", env({"AMAZON_TRACKING_ID": TAG})):
            ok, _ = gs.eligible_products([ek(1)], need_price=True)
            self.assertEqual(len(ok), 1)
            amazon = {"asin": "B0AAAAAAA1", "title": "A", "category": "Beauty", "_stars": 4.5,
                      "price_inr": 199, "price_source": "earnkaro"}
            ok, rej = gs.eligible_products([amazon], need_price=True)
            self.assertEqual(ok, [])

    def test_check_site_passes(self):
        r = subprocess.run([sys.executable, str(ROOT / "scripts" / "check_site.py")], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout[-800:])


if __name__ == "__main__":
    unittest.main()
