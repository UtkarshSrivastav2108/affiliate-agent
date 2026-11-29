"""_redirects: extensionless aliases -> canonical .html, only for real pages, never a loop. No network."""
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import build_site  # noqa: E402


class TestRedirects(unittest.TestCase):
    def setUp(self):
        self.site = Path(tempfile.mkdtemp())
        for f in ("index.html", "404.html", "about.html", "google123.html", "guides/kitchen.html", "p/b0abc12345.html"):
            (self.site / f).parent.mkdir(parents=True, exist_ok=True)
            (self.site / f).write_text("<html></html>")

    def tearDown(self):
        shutil.rmtree(self.site, ignore_errors=True)

    def test_rules_only_for_real_pages_and_no_loops(self):
        n = build_site.write_redirects(self.site)
        rules = [l.split() for l in (self.site / "_redirects").read_text().splitlines() if l and not l.startswith("#")]
        self.assertEqual(n, 3)
        self.assertEqual(sorted(r[0] for r in rules), ["/about", "/guides/kitchen", "/p/b0abc12345"])
        for src, dst, code in rules:
            self.assertEqual(code, "301!")
            self.assertFalse(src.endswith(".html"))           # a canonical URL is never redirected -> no loop
            self.assertEqual(dst, src + ".html")
            self.assertTrue((self.site / dst.lstrip("/")).is_file())
        sources = {r[0] for r in rules}
        self.assertNotIn("/index", sources)
        self.assertNotIn("/404", sources)
        self.assertFalse(any("google" in s for s in sources))  # Search Console verification file untouched


class TestWebTag(unittest.TestCase):
    def test_main_tag_switched_to_web_tag_only_on_amazon_links(self):
        site = Path(tempfile.mkdtemp())
        try:
            (site / "guides").mkdir()
            (site / "guides" / "g.html").write_text(
                '<a href="https://www.amazon.in/dp/B0X?tag=main-21">a</a> <a href="https://amazon.in/dp/B0Y?x=1&tag=main-21&th=1">b</a>'
                ' <a href="https://example.com/?tag=main-21">c</a> <a href="https://www.amazon.in/dp/B0Z?tag=main-210">d</a>')
            self.assertEqual(build_site.web_tag_pages(site, "main-21", "web-21"), 1)
            out = (site / "guides" / "g.html").read_text()
            self.assertIn("B0X?tag=web-21", out)
            self.assertIn("tag=web-21&th=1", out)
            self.assertIn("example.com/?tag=main-21", out)     # not an Amazon link: untouched
            self.assertIn("tag=main-210", out)                 # different tag: untouched
            self.assertEqual(build_site.web_tag_pages(site, "main-21", "web-21"), 0)  # idempotent
            self.assertEqual(build_site.web_tag_pages(site, "main-21", ""), 0)        # no web ID: no-op
        finally:
            shutil.rmtree(site, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
