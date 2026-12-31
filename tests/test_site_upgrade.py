"""Website upgrade: shared layout, cards, listings, detail pages, search index, SEO rules, analytics contract.
Builds run in a temporary copy of the project (never touches the real deals-site/). No network."""
import json
import os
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
import build_site  # noqa: E402
import product_images as pi  # noqa: E402
import site_layout as L  # noqa: E402

TAG = "formlessrealm-21"


def prod(asin, title="Pigeon Amaze Plus Electric Kettle 1.5 L", cat="Home & Kitchen", **kw):
    return {"asin": asin, "title": title, "category": cat, "blurb": "A 1.5-litre kettle.", "store": "amazon",
            "_stars": 4.3, "_reviews": 1200, **kw}


def built_site():
    """Build the site once into a temp copy and return its root (cached for the module)."""
    if getattr(built_site, "tmp", None):
        return built_site.tmp
    tmp = Path(tempfile.mkdtemp())
    for d in ("scripts", "deals-site", "data"):
        shutil.copytree(ROOT / d, tmp / d, ignore=shutil.ignore_patterns("candidates", "history", "*.lock*", "videos"))
    env = {**os.environ, "AMAZON_TRACKING_ID": TAG}
    r = subprocess.run([sys.executable, str(tmp / "scripts" / "build_site.py")], env=env, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr[-2000:]
    built_site.tmp = tmp
    return tmp


def tearDownModule():
    if getattr(built_site, "tmp", None):
        shutil.rmtree(built_site.tmp, ignore_errors=True)


class TestJsCore(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_node_unit_tests_pass(self):
        r = subprocess.run(["node", "--test", str(ROOT / "tests" / "js" / "site.test.mjs")], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout[-3000:] + r.stderr[-1000:])


class TestCardsAndData(unittest.TestCase):
    def setUp(self):
        self.p = [mock.patch.dict(build_site.RANK, {}, clear=True), mock.patch.dict(build_site.IMAGES, {}, clear=True)]
        for x in self.p:
            x.start()

    def tearDown(self):
        for x in self.p:
            x.stop()

    def entry(self, asin):
        return {"asin": asin, "image_url": f"/img/p/{asin}.svg", "image_source": "goingsocial-tile", "kind": "tile",
                "fallbacks": [f"/pins/p/{asin}.png"], "verified": True}

    def test_brand_only_from_known_list(self):
        self.assertEqual(build_site.brand_of(prod("B0A", "Pigeon Amaze Plus Electric Kettle")), "Pigeon")
        self.assertEqual(build_site.brand_of(prod("B0B", "Modern Floating Wall Shelves, Set of 3")), "")
        self.assertEqual(build_site.brand_of(prod("B0C", "Shiva The Protector Statue for Car Dashboard")), "")
        self.assertEqual(build_site.brand_of(prod("B0D", "Global Grabbers Meditating Buddha")), "Global Grabbers")

    def test_card_markup(self):
        build_site.IMAGES["B0KETTLE01"] = self.entry("B0KETTLE01")
        h = build_site.card(prod("B0KETTLE01"), TAG, "test")
        self.assertIn('id="B0KETTLE01"', h)                                  # old #ASIN anchors keep working
        self.assertIn('href="/p/b0kettle01.html"', h)                        # details
        self.assertIn(f'href="https://www.amazon.in/dp/B0KETTLE01?tag={TAG}"', h)
        self.assertIn('rel="sponsored nofollow noopener"', h)
        # no photo for this product -> compact panel (HTML, no broken-image icon possible); photos keep onerror fallbacks
        self.assertIn('class="media noimg" data-note="Photo on Amazon"', h)
        self.assertNotIn("<img", h)
        self.assertIn('data-brand="Pigeon"', h)
        self.assertNotRegex(h, r"₹\s?\d")                                   # no price without verified data
        text = re.sub(r"<svg.*?</svg>", "", h, flags=re.S)
        self.assertNotIn("4.3", text)                                        # internal rating never shown
        self.assertNotIn("1200", text)
        self.assertNotIn("★", text)

    def test_missing_information_still_renders(self):
        p = {"asin": "B0MIN00001", "title": "Plain thing", "category": "Misc", "store": "amazon"}
        build_site.IMAGES["B0MIN00001"] = self.entry("B0MIN00001")
        h = build_site.card(p, TAG)
        self.assertIn("Plain thing", h)
        self.assertIn('data-brand=""', h)
        with mock.patch.object(pi, "resolve", return_value=(None, ["no image"])):
            build_site.IMAGES.clear()
            self.assertEqual(build_site.card(p, TAG), "")                    # no image -> no card

    def test_price_only_when_verified_and_fresh(self):
        import datetime as dt
        now = dt.datetime.now().isoformat(timespec="minutes")
        old = (dt.datetime.now() - dt.timedelta(hours=72)).isoformat(timespec="minutes")
        ok = prod("B0PRICE001", price_inr=799, price_source="pa-api", price_verified_at=now)
        self.assertEqual(build_site.verified_price(ok)[0], 799)
        self.assertIsNone(build_site.verified_price(prod("B0P2", price_inr=799, price_source="pa-api", price_verified_at=old)))
        self.assertIsNone(build_site.verified_price(prod("B0P3", price_inr=799, price_source="earnkaro", price_verified_at=now)))
        self.assertIsNone(build_site.verified_price(prod("B0P4", _price_inr=799)))  # scraped internal price never used
        build_site.IMAGES["B0PRICE001"] = self.entry("B0PRICE001")
        h = build_site.card(ok, TAG)
        self.assertIn("₹799", h)
        self.assertIn('data-price-source="pa-api"', h)


class TestBuiltSite(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.site = built_site() / "deals-site"

    def read(self, rel):
        return (self.site / rel).read_text(encoding="utf-8")

    def test_check_site_passes_on_built_site(self):
        r = subprocess.run([sys.executable, str(built_site() / "scripts" / "check_site.py")], capture_output=True, text=True,
                           env={**os.environ, "AMAZON_TRACKING_ID": TAG})
        self.assertEqual(r.returncode, 0, r.stdout[-3000:])

    def test_every_page_has_shared_layout_theme_and_seo_basics(self):
        for f in self.site.rglob("*.html"):
            if f.name.startswith("google"):
                continue
            t = f.read_text(encoding="utf-8")
            rel = f.relative_to(self.site).as_posix()
            if rel.startswith("stories/"):  # AMP Web Stories: Google's fixed format (tests/test_web_stories.py)
                self.assertIn("<html ⚡", t, rel)
                continue
            if rel == "ig.html":  # stand-alone Instagram page (scripts/ig_landing.py); rules in check_site.py + test_growth_system.py
                self.assertIn(L.DISCLOSURE.split(".")[1].strip()[:40], t, rel)
                self.assertNotIn("GSHEADER", t, rel)
                continue
            self.assertIn("<!-- GSHEADER:START -->", t, rel)
            self.assertIn("data-theme-toggle", t, rel)
            self.assertIn('role="search"', t, rel)
            self.assertIn(L.DISCLOSURE.split(".")[1].strip()[:40], t, rel)
            self.assertIn('rel="canonical"', t, rel)
            self.assertIn('property="og:title"', t, rel)
            # theme is applied before the stylesheet loads (no flash)
            self.assertLess(t.index("gs-theme"), t.index("/assets/site.css"), rel)

    def test_layout_injection_is_idempotent(self):
        once = self.read("bank-offer-calculator.html")
        L.inject_layout(self.site, build_site.build_nav(json.loads((built_site() / "data" / "products.json").read_text())))
        self.assertEqual(self.read("bank-offer-calculator.html").count("<!-- GSHEADER:START -->"), 1)
        self.assertEqual(self.read("bank-offer-calculator.html").count("<!-- GSHEAD:START -->"), 1)
        self.assertIn("Bank offer calculator", once)

    def test_homepage_sections_do_not_repeat_products(self):
        t = self.read("index.html")
        keys = re.findall(r'<article class="(?:pcard|feature__lead)"[^>]*data-key="([^"]+)"', t)
        self.assertGreater(len(keys), 10)
        self.assertEqual(len(keys), len(set(keys)))
        ld = [json.loads(b) for b in re.findall(r'<script type="application/ld\+json">(.*?)</script>', t, re.S)]
        types = {o["@type"] for o in ld}
        self.assertIn("Organization", types)
        site = next(o for o in ld if o["@type"] == "WebSite")
        self.assertIn("/search.html?q={search_term_string}", site["potentialAction"]["target"]["urlTemplate"])

    def test_detail_pages_noindex_breadcrumbs_and_no_product_schema(self):
        pages = list((self.site / "p").glob("*.html"))
        self.assertEqual(len(pages), len(json.loads(self.read("search-index.json"))["items"]))
        # pages without a product note stay noindex; with a note they are indexable (notes of the copy that was built)
        nf = self.site.parent / "data" / "seo" / "product-notes.json"
        noted = {a.lower() for a in (json.loads(nf.read_text()) if nf.exists() else {})}
        plain = [p for p in pages if p.stem not in noted]
        for p in pages:
            if p.stem in noted:
                self.assertNotIn('content="noindex', p.read_text(encoding="utf-8"))
        t = (plain or pages)[0].read_text(encoding="utf-8")
        if plain:
            self.assertIn('name="robots" content="noindex, follow"', t)
        self.assertIn("Sold and shipped by the merchant", t)
        ld = [json.loads(b) for b in re.findall(r'<script type="application/ld\+json">(.*?)</script>', t, re.S)]
        # no Product item: without offers/review/rating it would be an invalid Product for Google
        self.assertFalse(any(o["@type"] == "Product" for o in ld))
        self.assertTrue(any(o["@type"] == "BreadcrumbList" for o in ld))
        self.assertIn('/affiliate-disclosure.html', t)

    def test_search_index_public_fields_only(self):
        idx = json.loads(self.read("search-index.json"))
        allowed = {"key", "title", "brand", "category", "type", "blurb", "url", "buy", "store", "img", "fb", "photo", "rank", "added",
                   "price", "price_source", "price_verified_at", "rep"}
        for i in idx["items"]:
            self.assertLessEqual(set(i), allowed, i["key"])
            if i["buy"].startswith("https://www.wishlink.com/share/"):  # owner's own Wishlink link (store "wishlink")
                continue
            self.assertIn(f"tag={TAG}", i["buy"])
        shown = set(re.findall(r'<article class="pcard" id="([^"]+)"', self.read("picks.html")))
        self.assertEqual({i["key"] for i in idx["items"]}, shown)

    def test_sitemap_excludes_noindex_pages_and_includes_trust_pages(self):
        sm = self.read("sitemap.xml")
        for bad in ("search.html", "saved.html"):
            self.assertNotIn(bad, sm)
        # product pages: only those with a product note (indexable) are listed, never a noindex one
        for loc in re.findall(r"<loc>[^<]*/p/([^<]+)\.html</loc>", sm):
            self.assertNotIn('content="noindex', self.read(f"p/{loc}.html"))
        for good in ("about.html", "affiliate-disclosure.html", "terms.html", "privacy.html", "guides.html"):
            self.assertIn(good, sm)
        import campaigns  # campaign pages are listed (and linked from home) only while the campaign is active
        if {c["id"]: c["status"] for c in campaigns.campaigns()}.get("amazon-black-friday-2026") == "active":
            self.assertIn("sale-amazon-black-friday.html", sm)
            self.assertIn('href="/sale-amazon-black-friday.html"', self.read("index.html"))  # not an orphan

    def test_listing_controls_only_for_real_data(self):
        t = self.read("picks.html")
        self.assertIn('data-f="category"', t)
        self.assertIn('data-f="brand"', t)
        self.assertIn('data-f="type"', t)
        self.assertNotIn("data-min", t)          # no verified prices -> no price filter
        self.assertNotIn("price-asc", t)         # ... and no price sort
        self.assertNotRegex(t, r'value="(rating|discount)')

    def test_unique_titles_and_descriptions(self):
        titles = {}
        for f in self.site.rglob("*.html"):
            t = f.read_text(encoding="utf-8")
            if f.name.startswith("google") or 'content="noindex' in t:
                continue
            titles.setdefault(re.search(r"<title>(.*?)</title>", t, re.S).group(1), []).append(f.name)
        dup = {k: v for k, v in titles.items() if len(v) > 1}
        self.assertEqual(dup, {})


class TestCheckRules(unittest.TestCase):
    def test_forbidden_structured_data_fails_check(self):
        tmp = built_site()
        page = tmp / "deals-site" / "terms.html"
        orig = page.read_text(encoding="utf-8")
        try:
            page.write_text(orig.replace("</head>", '<script type="application/ld+json">{"@type":"Product","name":"x","offers":{"price":"99"}}</script></head>'))
            r = subprocess.run([sys.executable, str(tmp / "scripts" / "check_site.py")], capture_output=True, text=True,
                               env={**os.environ, "AMAZON_TRACKING_ID": TAG})
            self.assertNotEqual(r.returncode, 0)
            self.assertIn("unverified commerce data", r.stdout)
        finally:
            page.write_text(orig)


class TestGrowthGating(unittest.TestCase):
    def test_newsletter_only_with_https_action(self):
        self.assertEqual(build_site.newsletter_block("", []), "")
        self.assertEqual(build_site.newsletter_block("BREVO_FORM_ACTION_URL", []), "")
        h = build_site.newsletter_block("https://abc.sibforms.com/serve/T", [("Home decor", "13")])
        self.assertIn('action="https://abc.sibforms.com/serve/T"', h)
        self.assertIn('name="OPT_IN"', h)                                    # explicit consent box
        self.assertIn('value="13"', h)
        self.assertNotIn("LIST_ID_", h)
        self.assertNotIn("Topics", build_site.newsletter_block("https://abc.sibforms.com/serve/T", []))

    def test_unconfigured_site_has_no_form_or_push(self):
        site = built_site() / "deals-site"
        t = (site / "index.html").read_text(encoding="utf-8")
        self.assertNotIn("data-newsletter", t)
        self.assertNotIn("/assets/push.js", t)
        self.assertFalse((site / "OneSignalSDKWorker.js").exists())

    def test_placeholder_form_and_onload_push_fail_check(self):
        tmp = built_site()
        page = tmp / "deals-site" / "terms.html"
        orig = page.read_text(encoding="utf-8")
        try:
            page.write_text(orig.replace("</main>", '<form action="BREVO_FORM_ACTION_URL"></form><script src="https://cdn.onesignal.com/sdks/web/v16/OneSignalSDK.page.js"></script></main>'))
            r = subprocess.run([sys.executable, str(tmp / "scripts" / "check_site.py")], capture_output=True, text=True,
                               env={**os.environ, "AMAZON_TRACKING_ID": TAG})
            self.assertNotEqual(r.returncode, 0)
            self.assertIn("unconfigured URL", r.stdout)
            self.assertIn("push SDK loaded on page load", r.stdout)
        finally:
            page.write_text(orig)


class TestAnalyticsContract(unittest.TestCase):
    def test_one_event_per_outbound_click(self):
        track = (ROOT / "deals-site" / "track.js").read_text()
        site = (ROOT / "deals-site" / "assets" / "site.js").read_text()
        self.assertEqual(track.count('window.gsTrack("affiliate_outbound_clicked"'), 1)
        self.assertNotIn('gsTrack("outbound"', track)
        self.assertNotIn('track("affiliate_outbound_clicked"', site)      # site.js skips sponsored links
        self.assertIn("/\\bsponsored\\b/.test(a.rel)) return", site)
        for ev in ("search_used", "search_result_clicked", "filter_applied", "sort_changed", "product_card_clicked",
                   "product_detail_viewed", "wishlist_added", "collection_clicked", "theme_toggle"):
            self.assertIn(ev + ": 1", track)                                # allowed in track.js
            self.assertIn(f'"{ev}"', site)                                  # sent by site.js
        self.assertNotIn("search_used\", { q", site)                        # never the search text itself

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_store_click_carries_product_page_channel_and_campaign(self):
        r = subprocess.run(["node", "--test", str(ROOT / "tests" / "js" / "track.test.mjs")], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout[-2000:] + r.stderr[-500:])

    def test_store_link_rules(self):
        src = (ROOT / "scripts" / "check_site.py").read_text()
        ns = {"re": __import__("re"), "urlparse": __import__("urllib.parse").parse.urlparse}
        exec(src[src.index("def store_link_issues"):src.index("def resolve(page, href)")], ns)
        def issues(href, rel="sponsored nofollow noopener", text="Amazon पर देखें"):
            return len(ns["store_link_issues"]("x.html", f'<a class="b" href="{href}" rel="{rel}"><span>{text}</span></a>'))
        self.assertEqual(issues("https://www.amazon.in/dp/B084FFQK38?tag=a-21"), 0)
        self.assertEqual(issues("https://www.amazon.in/dp/B084FFQK38?tag=a-21", rel="sponsored noopener"), 1)
        for bad in ("/dp/B084FFQK38", "/dp/B084FFQK38?tag=a-21&amp;tag=b-21", "/?tag=a-21", "/s?k=shiva&amp;tag=a-21", "/dp/B084?tag=a-21"):
            self.assertEqual(issues("https://www.amazon.in" + bad), 1, bad)
        self.assertEqual(issues("https://amzn.to/abc"), 2)
        self.assertEqual(issues("https://www.wishlink.com/share/x"), 1)
        self.assertEqual(issues("https://www.wishlink.com/share/x", text="Wishlink पर देखें"), 0)

    def test_storage_is_guarded_and_clearable(self):
        site = (ROOT / "deals-site" / "assets" / "site.js").read_text()
        self.assertIn("try { var v = localStorage.getItem", site)
        for clear in ("data-saved-clear", "data-recent-clear", "data-hist-clear", "data-theme-reset"):
            self.assertIn(clear, site)


if __name__ == "__main__":
    unittest.main()


def test_sitemap_skips_noindex_pages(tmp_path):
    import build_site
    ok = tmp_path / "ok.html"; ok.write_text('<meta name="robots" content="index, follow"><main>x</main>')
    no = tmp_path / "no.html"; no.write_text('<meta name="robots" content="noindex, follow"><main>x</main>')
    assert build_site.sitemap_ok(ok)
    assert not build_site.sitemap_ok(no)
    assert not build_site.sitemap_ok(tmp_path / "missing.html")
