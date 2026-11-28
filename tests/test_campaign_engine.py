"""Campaign engine, festival/sale intelligence, offer DB, cooldowns and publishing-safety tests.
All data in temp dirs; no network; deploy/commit/upload are mocked and must never run.
Run: python3 -m unittest discover -s tests -v
"""
import datetime as dt
import json
import os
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
import campaigns as ce  # noqa: E402

TAG = "formlessrealm-21"
TODAY = dt.date(2026, 11, 29)


def prod(asin, cat="Devotional", store="amazon", stars=4.4, **kw):
    return {"asin": asin, "title": f"Product {asin}", "category": cat, "blurb": "x", "store": store,
            "_stars": stars, "_available": True, **kw}


class Temp(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        (self.tmp / "history").mkdir()
        for f in ("festivals.json", "retailer-sales.json", "campaigns.json"):
            shutil.copy(ROOT / "data" / f, self.tmp / f)
        self.p = [mock.patch.object(gs, "DATA", self.tmp),
                  mock.patch.object(gs, "env", lambda k, d="": {"AMAZON_TRACKING_ID": TAG}.get(k, d))]
        for x in self.p:
            x.start()

    def tearDown(self):
        for x in self.p:
            x.stop()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def put(self, name, obj):
        (self.tmp / name).parent.mkdir(parents=True, exist_ok=True)
        (self.tmp / name).write_text(json.dumps(obj))


class TestCalendar(Temp):
    def test_computed_dates(self):
        ev = {e["id"]: e["date"] for e in ce.occurrences(2026)}
        self.assertEqual(ev["black-friday"], dt.date(2026, 11, 27))
        self.assertEqual(ev["cyber-monday"], dt.date(2026, 11, 30))
        ev27 = {e["id"]: e for e in ce.occurrences(2027)}
        self.assertEqual(ev27["easter"]["date"], dt.date(2027, 3, 28))
        self.assertEqual(ev27["good-friday"]["date"], dt.date(2027, 3, 26))   # matches DoPT list
        self.assertEqual(ev27["mothers-day"]["date"], dt.date(2027, 5, 9))
        self.assertEqual(ev27["christmas"]["date"], dt.date(2027, 12, 25))

    def test_lunar_dates_are_per_year_and_sourced(self):
        ev27 = {e["id"]: e for e in ce.occurrences(2027)}
        self.assertEqual(ev27["maha-shivratri"]["status"], "verified")
        self.assertTrue(ev27["maha-shivratri"]["source_url"])
        self.assertNotIn("diwali", {e["id"] for e in ce.occurrences(2028)}, "lunar dates must not repeat into an unverified year")
        for e in json.loads((ROOT / "data" / "festivals.json").read_text())["dated"]:
            if e["status"] == "verified":
                self.assertTrue(e.get("source"), f"{e['id']} verified without a source")

    def test_upcoming_detection(self):
        u = ce.upcoming(TODAY)
        self.assertEqual(u["next_festival"]["id"], "christmas")
        self.assertEqual(u["days"](u["next_festival"]["date"]), 26)
        ids = [e["id"] for e in u["festivals_90d"]]
        self.assertIn("cyber-monday", ids)
        self.assertNotIn("black-friday", ids, "past events excluded")
        self.assertTrue(all(not e.get("season") for e in u["festivals_90d"]))
        cats = ce.upcoming_categories(30, TODAY)
        self.assertTrue(any(x["id"] == "christmas" and "Home Decor" in x["categories"] for x in cats))


class TestSalesConfidence(Temp):
    def test_status_by_confidence(self):
        s = lambda **k: ce.sale_status({"confidence": "reported", "start": None, "end": None, **k}, TODAY)
        self.assertEqual(s(start="2026-11-27", expected_end="2026-11-30"), "active")
        self.assertEqual(s(start="2026-11-20", expected_end="2026-11-25"), "likely_ended")
        self.assertEqual(s(start="2026-11-21", end="2026-11-27"), "completed")
        self.assertEqual(s(start="2026-12-05"), "upcoming")
        self.assertEqual(s(confidence="expected", start="2026-11-27", end="2026-12-03"), "unconfirmed",
                         "expected dates must never make a sale active")
        self.assertEqual(s(confidence="historical_pattern"), "unscheduled")
        self.assertEqual(s(confidence="cancelled", start="2026-11-27"), "cancelled")

    def test_report_separates_confirmed_and_expected(self):
        self.put("products.json", [])
        self.put("catalog.json", {})
        text = "\n".join(ce.report_lines(TODAY))
        conf, exp = text.split("**Expected / historical pattern")
        self.assertIn("Amazon Black Friday Sale", conf)
        self.assertNotIn("Myntra End of Reason", conf)
        self.assertIn("Myntra End of Reason", exp)


class TestCampaigns(Temp):
    def test_status_and_expiry(self):
        st = {c["id"]: c["status"] for c in ce.campaigns(TODAY)}
        self.assertEqual(st["amazon-black-friday-2026"], "active")
        self.assertEqual(st["under-499"], "paused")
        self.assertEqual(st["maha-shivratri-2027"], "upcoming")
        self.assertEqual({c["id"]: c["status"] for c in ce.campaigns(dt.date(2026, 12, 5))}["amazon-black-friday-2026"], "expired")
        self.assertEqual({c["id"]: c["status"] for c in ce.campaigns(dt.date(2027, 2, 20))}["maha-shivratri-2027"], "active")
        self.assertEqual({c["id"]: c["status"] for c in ce.campaigns(dt.date(2027, 3, 8))}["maha-shivratri-2027"], "expired")

    def test_membership_respects_category_and_retailer(self):
        c = next(c for c in ce.campaigns(TODAY) if c["id"] == "evergreen-devotional")
        got = ce.products_for(c, [prod("B0A0000001"), prod("B0A0000002", cat="Electronics"),
                                  prod("B0A0000003", store="flipkart", url="https://fktr.in/x"), prod("B0A0000004", stars=3.0)])
        self.assertEqual([p["asin"] for p in got], ["B0A0000001"])

    def test_prep_timeline(self):
        t = ce.prep_timeline(dt.date(2027, 3, 6), TODAY, verified_products=0)
        self.assertEqual(t[0]["due"], "2027-01-05")
        self.assertEqual(t[-1]["due"], "2027-03-07")
        self.assertTrue(any(x["blocked"] for x in t), "content steps blocked without verified offers")
        past = ce.prep_timeline(dt.date(2026, 12, 1), TODAY, verified_products=5)
        self.assertEqual(past[0]["state"], "done/past")
        self.assertFalse(any(x["blocked"] for x in past))


class TestOffers(Temp):
    def test_identity_dedupe(self):
        dups = ce.find_duplicates([prod("B0A0000001"), {**prod("b0a0000001"), "store": "wishlink"},
                                   {"url": "https://www.meesho.com/x/p/1?utm=a", "title": "a"},
                                   {"url": "https://meesho.com/x/p/1/", "title": "b"}])
        self.assertEqual(len(dups), 2)

    def test_discount_needs_two_verified_prices(self):
        self.assertEqual(ce.verified_discount(800, 1000, "pa-api", "pa-api"), 20)
        self.assertIsNone(ce.verified_discount(800, 1000, "pa-api", "page"))
        self.assertIsNone(ce.verified_discount(800, 1000, None, None))
        self.assertIsNone(ce.verified_discount(1000, 800, "pa-api", "pa-api"))

    def test_offer_verification_rules(self):
        good = {"status": "published", "availability": True, "affiliate_url": f"https://www.amazon.in/dp/B0X?tag={TAG}"}
        self.assertEqual(ce.offer_issues(good, TODAY), [])
        bad = {**good, "status": "pending_verification", "availability": False, "affiliate_url": "https://www.amazon.in/dp/B0X",
               "discount_pct": 30, "price_current": 700, "price_original": 1000, "price_source": "page", "expiry": "2026-11-01"}
        issues = " | ".join(ce.offer_issues(bad, TODAY))
        for s in ("not verified", "unavailable", "not ours", "discount without two verified prices", "expired"):
            self.assertIn(s, issues)


class TestCooldowns(Temp):
    def test_rules(self):
        cfg = {"cooldown_days": {"product": 7, "campaign": 1, "channel_hours": 2}, "daily_limits": {"telegram": 2}}
        now = dt.datetime(2026, 11, 29, 12)
        log = [{"channel": "telegram", "product": "A", "campaign": "c1", "url": "u1", "hash": ce.content_hash("Hello  World"),
                "at": "2026-11-29T09:00:00"}]
        f = lambda k, c, u, t, n=now, l=log: ce.can_publish("telegram", k, c, u, t, l, n, cfg)
        self.assertEqual(f("A", "c9", "u9", None)[1], "product cooldown")
        self.assertEqual(f("B", "c9", "u1", None)[1], "duplicate URL")
        self.assertEqual(f("B", "c9", "u2", "hello world")[1], "duplicate content")
        self.assertEqual(f("B", "c1", "u2", None)[1], "campaign cooldown")
        self.assertEqual(f("B", "c2", "u2", None, n=dt.datetime(2026, 11, 29, 10))[1], "channel gap")
        log2 = log + [{**log[0], "product": "Z", "url": "z", "hash": "z", "campaign": "c3", "at": "2026-11-29T09:30:00"}]
        self.assertEqual(f("B", "c2", "u2", None, l=log2)[1], "channel daily limit")
        self.assertTrue(f("B", "c2", "u2", "new text")[0])
        self.assertTrue(ce.can_publish("pinterest", "A", "c1", "u1", None, log, now, cfg)[0], "cooldowns are per channel")

    def test_select_spreads_across_campaigns_and_skips_excluded(self):
        products = [prod(f"B0D000000{i}") for i in range(5)] + [prod(f"B0H000000{i}", cat="Home Decor") for i in range(5)]
        self.put("products.json", products)
        picks = ce.select("telegram", 6, on=TODAY, products=products, exclude={"B0D0000000"}, log=[])
        self.assertNotIn("B0D0000000", [p["product"] for p in picks])
        self.assertGreater(len({p["campaign"] for p in picks}), 1, "one campaign must not take all slots")
        self.assertEqual(len({p["product"] for p in picks}), len(picks), "no duplicate products")


class TestAnalytics(Temp):
    def test_revenue_only_from_real_data(self):
        self.put("products.json", [])
        self.put("catalog.json", {})
        self.assertIn("No product-level performance data yet", "\n".join(ce.report_lines(TODAY)))
        self.put("performance.json", {"A": {"clicks": 200, "orders": 4, "commission": 300}, "B": {"clicks": 50, "orders": 1, "commission": 100}})
        txt = "\n".join(ce.report_lines(TODAY))
        self.assertIn("Clicks 250 · orders 5 · commission ₹400", txt)
        self.assertIn("conversion 2.00%", txt)
        self.assertIn("EPC ₹1.60", txt)


class TestPublishingSafety(unittest.TestCase):
    def test_daily_run_never_deploys_or_commits_when_switches_off(self):
        import daily_run as dr
        tmp = Path(tempfile.mkdtemp())
        calls = []
        try:
            with mock.patch.object(dr, "DATA", tmp), mock.patch.object(dr, "STATE", tmp / "state.json"), \
                    mock.patch.object(dr, "LOG", tmp / "log.txt"), \
                    mock.patch.object(dr, "env", lambda k: {"AUTO_DEPLOY": "0", "AUTO_COMMIT": "0"}.get(k, "")), \
                    mock.patch.object(dr, "run", lambda cmd, **k: calls.append(cmd) or ""), \
                    mock.patch.object(dr, "step_report", lambda *a: "stub"), \
                    mock.patch.object(sys, "argv", ["daily_run.py", "--only", "deploy,backup"]):
                dr.main()
            st = json.loads((tmp / "state.json").read_text())["last_results"]
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        self.assertIn("AUTO_DEPLOY is off", st["deploy"])
        self.assertIn("AUTO_COMMIT is off", st["backup"])
        flat = " ".join(" ".join(map(str, c)) for c in calls)
        self.assertNotIn("netlify", flat)
        self.assertNotIn("commit", flat)

    def test_no_youtube_upload_when_switch_off(self):
        import auto_video_shorts as v
        tmp = Path(tempfile.mkdtemp())
        try:
            (tmp / "products.json").write_text(json.dumps([prod("B0Y0000001", image_url="https://x/y.jpg", image_source="pa-api",
                                                                 price_inr=499, price_source="pa-api")]))
            with mock.patch.object(gs, "DATA", tmp), mock.patch.object(v, "OUT", tmp / "videos"), \
                    mock.patch.object(gs, "env", lambda k, d="": {"AMAZON_TRACKING_ID": TAG, "YOUTUBE_UPLOAD": "0"}.get(k, d)), \
                    mock.patch.object(v, "download_image", lambda u, dst: Path(dst).write_bytes(b"x")), \
                    mock.patch("subprocess.run", return_value=mock.Mock(returncode=0, stderr="")), \
                    mock.patch.object(v, "make_overlay", lambda path, *a, **k: path), \
                    mock.patch.object(v, "yt_upload") as up:
                v.main(["--limit", "1", "--upload"])
            up.assert_not_called()
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


class TestPageAndFeedGeneration(unittest.TestCase):
    def test_landing_page_and_rss(self):
        tmp = Path(tempfile.mkdtemp())
        try:
            for dname in ("scripts", "deals-site", "data", "brand", "content"):
                if (ROOT / dname).exists():
                    shutil.copytree(ROOT / dname, tmp / dname, ignore=shutil.ignore_patterns("history", "*.lock*", "videos", "pins"))
            envv = {**os.environ, "AMAZON_TRACKING_ID": TAG}
            subprocess.run([sys.executable, str(tmp / "scripts" / "build_site.py")], check=True, env=envv, capture_output=True)
            page = tmp / "deals-site" / "sale-amazon-black-friday.html"
            active = {c["id"]: c["status"] for c in ce.campaigns()}.get("amazon-black-friday-2026") == "active"
            if active:
                html = page.read_text()
                self.assertIn("As an Amazon Associate we earn from qualifying purchases", html)
                self.assertNotRegex(html, r'<article class="card".{0,400}₹\s?\d')
                self.assertIn("sale-amazon-black-friday.html", (tmp / "deals-site" / "sitemap.xml").read_text())
            r = subprocess.run([sys.executable, str(tmp / "scripts" / "build_feed.py")], env=envv, capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            import xml.dom.minidom
            doc = xml.dom.minidom.parse(str(tmp / "deals-site" / "feed.xml"))
            self.assertGreater(len(doc.getElementsByTagName("item")), 0)
            chk = subprocess.run([sys.executable, str(tmp / "scripts" / "check_site.py")], env=envv, capture_output=True, text=True)
            self.assertEqual(chk.returncode, 0, chk.stdout[-800:])
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
