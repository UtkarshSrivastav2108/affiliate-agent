"""Homepage hero: the phone crop's <source> tags carry its own width/height, so the browser reserves the right box
before the image arrives and the text below does not jump (mobile CLS 0.15 on 29 Nov 2026). No network."""
import json
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import banners  # noqa: E402


def entry(base, w, h):
    return {"base": base, "widths": [540], "w": w, "h": h, "alt": "A home"}


class TestHeroSourceSize(unittest.TestCase):
    def setUp(self):
        self.site = Path(tempfile.mkdtemp())
        (self.site / "assets" / "hero").mkdir(parents=True)
        for name in ("hero-desktop-a", "hero-mobile-a"):
            for ext in ("jpg", "webp"):
                (self.site / "assets" / "hero" / f"{name}-540.{ext}").write_bytes(b"x")
        manifest = {"hero-desktop": entry("/assets/hero/hero-desktop-a", 3200, 1800),
                    "hero-mobile": entry("/assets/hero/hero-mobile-a", 1080, 1620),
                    "hero_order": ["hero-desktop"]}
        (self.site / "assets" / "banners.json").write_text(json.dumps(manifest))

    def tearDown(self):
        shutil.rmtree(self.site, ignore_errors=True)

    def test_phone_sources_have_phone_dimensions(self):
        html = banners.hero_picture(site=self.site)
        phone = re.findall(r'<source media="\(max-width: 760px\)"[^>]*>', html)
        self.assertEqual(len(phone), 2)
        for tag in phone:
            self.assertIn('width="1080"', tag)
            self.assertIn('height="1620"', tag)
        # the desktop <img> keeps the desktop size
        self.assertRegex(html, r'<img[^>]*width="3200" height="1800"')


if __name__ == "__main__":
    unittest.main()
