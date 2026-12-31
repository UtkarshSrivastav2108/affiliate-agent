import datetime as dt
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import build_site  # noqa: E402


class SeasonGuides(unittest.TestCase):
    def test_nearest_festival_first_then_car(self):
        got = build_site.season_guides(dt.date(2026, 12, 31))
        self.assertTrue(got[0].startswith("lohri-makar-sankranti"))
        self.assertEqual(tuple(got[-2:]), build_site.CAR_GUIDES)

    def test_past_festival_drops_out(self):
        self.assertFalse([s for s in build_site.season_guides(dt.date(2027, 1, 16)) if "lohri" in s])


if __name__ == "__main__":
    unittest.main()
