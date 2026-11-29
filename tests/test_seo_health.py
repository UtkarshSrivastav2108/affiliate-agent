"""SEO & analytics health, category FAQs, car guide, GA4 event mapping. No network."""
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
import analytics_tags  # noqa: E402
import build_site  # noqa: E402
import gs_common as gs  # noqa: E402
import seo_health  # noqa: E402
import site_layout as L  # noqa: E402

BASE = L.SITE_URL


def page(path, robots=None, canonical=True):
    url = BASE + ("/" if path == "/index.html" else path)
    r = f'<meta name="robots" content="{robots}">' if robots else ""
    c = f'<link rel="canonical" href="{url}">' if canonical else ""
    return f"<html><head>{r}{c}</head><body></body></html>"


class TestSiteAudit(unittest.TestCase):
    def setUp(self):
        self.site = Path(tempfile.mkdtemp())
        files = {"/index.html": page("/index.html"), "/about.html": page("/about.html"),
                 "/p/b0abc12345.html": page("/p/b0abc12345.html", "noindex, follow"),
                 "/search.html": page("/search.html", "noindex, follow"),
                 "/bad.html": page("/bad.html", canonical=False), "/google123abc.html": "google-site-verification"}
        for rel, t in files.items():
            (self.site / rel.lstrip("/")).parent.mkdir(parents=True, exist_ok=True)
            (self.site / rel.lstrip("/")).write_text(t)
        (self.site / "sitemap.xml").write_text(
            f"<urlset><url><loc>{BASE}/</loc></url><url><loc>{BASE}/about.html</loc></url>"
            f"<url><loc>{BASE}/search.html</loc></url></urlset>")

    def tearDown(self):
        shutil.rmtree(self.site, ignore_errors=True)

    def test_counts_and_problems(self):
        a = seo_health.site_audit(self.site)
        self.assertEqual((a["indexable"], a["noindex"], a["sitemap_urls"]), (3, 2, 3))  # verification file ignored
        self.assertEqual(a["noindex_groups"], {"product pages (/p/)": 1, "/search.html": 1})
        self.assertEqual(a["canonical_issues"], ["/bad.html"])
        self.assertEqual(a["sitemap_noindex_conflicts"], ["/search.html"])
        self.assertEqual(a["indexable_not_in_sitemap"], ["/bad.html"])


class TestHonestDashboard(unittest.TestCase):
    def health(self, **over):
        h = {"site": {"indexable": 26, "noindex": 112, "noindex_groups": {"product pages (/p/)": 108}, "sitemap_urls": 25,
                      "canonical_issues": [], "sitemap_noindex_conflicts": [], "indexable_not_in_sitemap": []},
             "inspection": {"status": seo_health.NC}, "gsc": {"status": seo_health.NC},
             "ga4": {"status": seo_health.NC, "reason": "GA4 refresh token missing"},
             "tracking": {"ga4_id": "G-TEST", "consent_default_denied": True, "production_host_only": True, "host": "x",
                          "affiliate_click_event": True, "amazon_tags_ok": True, "tags_detail": "ok"}}
        h.update(over)
        return h

    def test_not_connected_is_never_shown_as_zero(self):
        html = seo_health.section_html(self.health())
        self.assertIn("Not connected", html)
        self.assertNotIn("0 clicks", html)
        self.assertNotIn("sessions / users (28 days)", html)   # no GA4 numbers without GA4
        self.assertIn("ga4_oauth_setup.py", html)

    def test_inspection_counts(self):
        tmp = Path(tempfile.mkdtemp())
        try:
            f = tmp / "ins.json"
            f.write_text(json.dumps({"status": "ok", "date": "2026-11-29", "checked": 3, "results": {
                "a": {"verdict": "PASS", "coverageState": "Submitted and indexed"},
                "b": {"verdict": "NEUTRAL", "coverageState": "URL is unknown to Google"},
                "c": {"verdict": "NEUTRAL", "coverageState": "URL is unknown to Google"}}, "errors": {}}))
            with mock.patch.object(seo_health, "INSPECTION", f):
                s = seo_health.inspection_summary()
            self.assertEqual((s["indexed"], s["checked"]), (1, 3))
            self.assertEqual(s["states"]["URL is unknown to Google"], 2)
            html = seo_health.section_html(self.health(inspection=s))
            self.assertIn("1 of 3 sitemap URLs", html)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_inspect_without_gsc_is_not_configured(self):
        tmp = Path(tempfile.mkdtemp())
        try:
            with mock.patch.object(seo_health, "INSPECTION", tmp / "i.json"), \
                    mock.patch.object(gs, "env", lambda k, d="": ""):
                out = seo_health.inspect(http=lambda *a, **k: self.fail("no network without GSC"))
            self.assertEqual(out["status"], "NOT_CONFIGURED")
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


class TestCategoryFaqAndGuide(unittest.TestCase):
    def test_every_category_page_has_faq_with_matching_schema(self):
        for fname, *_ in build_site.CATEGORY_PAGES:
            vis, ld = build_site.category_faq(fname)
            self.assertTrue(vis and ld, fname)
            for q in ld["mainEntity"]:
                self.assertIn(build_site.e(q["name"]), vis)                 # FAQ schema text is visible on the page
                self.assertNotRegex(q["acceptedAnswer"]["text"], r"₹|\bbest\b|guarantee")  # no price/superlative claims

    def test_car_guide_only_with_enough_listed_idols(self):
        site = Path(tempfile.mkdtemp())
        try:
            idol = lambda a: {"asin": a, "title": f"Idol {a} for Car Dashboard", "category": "Car Dashboard Idols",
                              "blurb": "x", "store": "amazon"}
            few = [idol(a) for a, *_ in build_site.CAR_GUIDE_PICKS[:2]]
            self.assertIsNone(build_site.car_guide(few, "tag-21", build_site.build_nav(few), site=site))
            self.assertFalse((site / "guides" / "car-dashboard-idols.html").exists())
            many = [idol(a) for a, *_ in build_site.CAR_GUIDE_PICKS]
            with mock.patch.object(build_site, "card", lambda p, tag, placement="": f'<article data-key="{p["asin"]}"></article>'):
                self.assertEqual(build_site.car_guide(many, "tag-21", build_site.build_nav(many), site=site), "/guides/car-dashboard-idols.html")
            t = (site / "guides" / "car-dashboard-idols.html").read_text()
            self.assertIn('"@type": "FAQPage"', t.replace('":"', '": "'))
            self.assertIn("airbag", t)
            # the comparison table uses the format load_editorial() reads (product pages get "Why/Best for")
            rows = re.findall(r'<tr><th scope="row"><a href="#p-([A-Z0-9]{10})">', t)
            self.assertEqual(len(rows), len(build_site.CAR_GUIDE_PICKS))
            for a in rows:
                self.assertIn(f'id="p-{a}"', t)
        finally:
            shutil.rmtree(site, ignore_errors=True)


class TestGa4Events(unittest.TestCase):
    def test_track_js_maps_to_ga4_names_once(self):
        t = (ROOT / "deals-site" / "track.js").read_text()
        for old, new in (("affiliate_outbound_clicked", "affiliate_click"), ("product_detail_viewed", "view_item"),
                         ("product_card_clicked", "select_item"), ("search_used", "search"), ("category_viewed", "view_category")):
            self.assertRegex(t, rf'{old}: "{new}"')
        self.assertIn('window.gtag("event", gname, params)', t)
        self.assertEqual(t.count('window.gtag("event"'), 1)                      # one GA4 event per site event
        self.assertIn("/go/", t)                                                 # coupon redirects count as store clicks
        self.assertIn("productionHost", t)
        c = (ROOT / "deals-site" / "assets" / "coupons.js").read_text()
        self.assertIn('"view_deal"', c)

    def test_google_tags_only_on_production_host(self):
        snip = analytics_tags.head_snippet({"via": "gtag", "ga": "G-TEST1234", "gtm": ""})
        cfg = json.loads(re.search(r"window\.GS_ANALYTICS=(\{.*?\});", snip).group(1))
        self.assertEqual(cfg["host"], "goingsocial-deals.netlify.app")
        self.assertIn("location.hostname !== cfg.host", analytics_tags.CONSENT_JS)


if __name__ == "__main__":
    unittest.main()
