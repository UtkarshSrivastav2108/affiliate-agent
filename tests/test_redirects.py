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


if __name__ == "__main__":
    unittest.main()
