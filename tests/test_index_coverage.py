"""Every indexable page stays reachable and an old copy can never shrink the live sitemap."""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import build_site  # noqa: E402
import predeploy_gate as pg  # noqa: E402


class SitemapGuard(unittest.TestCase):
    def check(self, new, live):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "sitemap.xml").write_text("<loc>x</loc>" * new)
            return pg.check_sitemap(d, live=live)

    def test_big_drop_is_blocked_small_change_is_not(self):
        live = lambda: "<loc>x</loc>" * 235  # noqa: E731
        with mock.patch.dict("os.environ", {"ALLOW_SITEMAP_SHRINK": ""}):
            self.assertFalse(self.check(21, live)[0])
            self.assertTrue(self.check(230, live)[0])
            self.assertTrue(self.check(240, live)[0])

    def test_offline_does_not_block_but_empty_does(self):
        def down():
            raise OSError("offline")
        self.assertTrue(self.check(235, down)[0])
        self.assertFalse(self.check(0, down)[0])


class AllPagesHub(unittest.TestCase):
    def test_lists_indexable_pages_only(self):
        with tempfile.TemporaryDirectory() as d:
            s = Path(d)
            (s / "stories").mkdir()
            (s / "index.html").write_text("<h1>Welcome</h1>")
            (s / "stories" / "a.html").write_text("<h1>Lamp &amp; <b>light</b></h1>")
            (s / "hidden.html").write_text('<meta name="robots" content="noindex, follow"><h1>Hidden</h1>')
            nav = {"cats": [], "chips": []}
            with mock.patch.object(build_site, "prose_page", side_effect=lambda *a, **k: a[5]):
                build_site.all_pages_hub(["", "stories/a.html", "hidden.html", "missing.html"], nav, site=s)
            out = (s / "all-pages.html").read_text()
            self.assertIn('<a href="/stories/a.html">Lamp &amp; light</a>', out)
            self.assertIn('<a href="/">Home</a>', out)
            self.assertNotIn("hidden", out)
            self.assertNotIn("missing", out)


if __name__ == "__main__":
    unittest.main()
