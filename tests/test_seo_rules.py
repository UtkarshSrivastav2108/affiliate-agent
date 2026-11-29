"""SEO consistency rules (scripts/seo_rules.py) used by check_site.py: canonical format, lowercase product URLs,
og:url, internal link form, sitemap == canonical, title/description limits, heading order, image dimensions."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import seo_rules as r  # noqa: E402

B = "https://goingsocial-deals.netlify.app"


def page(path, title="Kitchen picks | Going Social Deals", desc="Useful kitchen finds.", body="<h1>x</h1><h2>y</h2>",
         robots="max-image-preview:large", og=None):
    return (f'<html><head><title>{title}</title><meta name="description" content="{desc}">'
            f'<meta name="robots" content="{robots}"><link rel="canonical" href="{B}{path}">'
            f'<meta property="og:url" content="{B}{og or path}"></head><body>{body}</body></html>')


class TestCanonical(unittest.TestCase):
    def test_expected_paths(self):
        self.assertEqual(r.canonical_path("index.html"), "/")
        self.assertEqual(r.canonical_path("about.html"), "/about.html")
        self.assertEqual(r.canonical_path("guides/a.html"), "/guides/a.html")
        self.assertEqual(r.canonical_path("p/b0abc.html"), "/p/b0abc.html")

    def test_clean_page_passes(self):
        self.assertEqual(r.page_issues("home-kitchen.html", page("/home-kitchen.html")), ([], []))
        self.assertEqual(r.page_issues("index.html", page("/")), ([], []))

    def test_wrong_or_uppercase_canonical_is_an_error(self):
        errs, _ = r.page_issues("about.html", page("/about"))
        self.assertTrue(any("should be" in e for e in errs))
        errs, _ = r.page_issues("p/B0ABC.html", page("/p/B0ABC.html"))
        self.assertTrue(any("capital letters" in e for e in errs))

    def test_og_url_must_match_canonical(self):
        errs, _ = r.page_issues("about.html", page("/about.html", og="/about"))
        self.assertTrue(any("og:url" in e for e in errs))


class TestLinks(unittest.TestCase):
    def test_uppercase_product_link_is_an_error(self):
        errs, _ = r.page_issues("picks.html", page("/picks.html", body='<h1>x</h1><a href="/p/B0ABC.html">p</a>'))
        self.assertTrue(any("product link with capital letters" in e for e in errs))

    def test_extensionless_link_to_existing_page_is_a_warning(self):
        files = frozenset({"about.html", "picks.html"})
        _, warns = r.page_issues("picks.html", page("/picks.html", body='<h1>x</h1><a href="/about">a</a>'), files)
        self.assertTrue(any("/about.html" in w for w in warns))
        _, warns = r.page_issues("picks.html", page("/picks.html", body='<h1>x</h1><a href="/about.html">a</a><a href="/">h</a>'), files)
        self.assertEqual(warns, [])


class TestQualityLimits(unittest.TestCase):
    def test_long_title_and_description_warn_only_when_indexable(self):
        long_t, long_d = "T" * 61, "D" * 161
        errs, warns = r.page_issues("x.html", page("/x.html", title=long_t, desc=long_d))
        self.assertEqual(errs, [])
        self.assertTrue(any("title is 61" in w for w in warns))
        self.assertTrue(any("description is 161" in w for w in warns))
        _, warns = r.page_issues("x.html", page("/x.html", title=long_t, desc=long_d, robots="noindex, follow"))
        self.assertFalse(any("title" in w or "description" in w for w in warns))

    def test_entities_count_as_one_character(self):
        _, warns = r.page_issues("x.html", page("/x.html", title="A &amp; B " + "x" * 50))
        self.assertFalse(any("title" in w for w in warns))

    def test_heading_skips(self):
        self.assertEqual(r.heading_skips("<body><h1>a</h1><h3>b</h3></body>"), ["h1->h3"])
        self.assertEqual(r.heading_skips("<body><h3>nav</h3><h1>a</h1><h2>b</h2></body>"), ["first heading is h3"])
        self.assertEqual(r.heading_skips("<body><h1>a</h1><h2>b</h2><h3>c</h3><h2>d</h2></body>"), [])

    def test_img_without_dimensions_warns(self):
        _, warns = r.page_issues("x.html", page("/x.html", body='<h1>x</h1><img src="a.png" alt="">'))
        self.assertTrue(any("width/height" in w for w in warns))
        _, warns = r.page_issues("x.html", page("/x.html", body='<h1>x</h1><img src="a.png" width="2" height="2" alt="">'))
        self.assertEqual(warns, [])


class TestSitemap(unittest.TestCase):
    def test_sitemap_loc_must_equal_canonical(self):
        can = {"/about.html": f"{B}/about.html", "/": f"{B}/"}.get
        self.assertEqual(r.sitemap_issues([f"{B}/about.html", f"{B}/"], can), [])
        self.assertTrue(r.sitemap_issues([f"{B}/about"], lambda p: f"{B}/about.html"))
        self.assertTrue(any("capital" in e for e in r.sitemap_issues([f"{B}/p/B0X.html"], lambda p: None)))


if __name__ == "__main__":
    unittest.main()
