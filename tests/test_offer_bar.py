"""Top offer stripe: only verified prices (Amazon API, <=24 h, with time), active campaigns, evergreen links."""
import datetime as dt
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import build_site  # noqa: E402
import site_layout as L  # noqa: E402

NOW = dt.datetime(2026, 12, 1, 12, 0)


def prod(asin, **kw):
    return {"asin": asin, "title": f"Brass Diya {asin}, set of 2", "category": "Devotional", **kw}


class TestOfferBar(unittest.TestCase):
    def test_no_price_without_authorized_fresh_source(self):
        items = build_site.offer_items([
            prod("B0NOPRICE1"),
            prod("B0SCRAPED1", price_inr=199, price_source="page", price_checked_at="2026-12-01T11:00"),
            prod("B0STALE001", price_inr=149, price_source="creators-api", price_checked_at="2026-11-29T11:00"),
        ], [], now=NOW)
        self.assertFalse(any(i["tag"].startswith("₹") for i in items))

    def test_verified_price_shows_with_time(self):
        items = build_site.offer_items([prod("B0API00001", price_inr=249, price_source="creators-api",
                                             price_checked_at="2026-12-01T10:30")], [], now=NOW)
        priced = [i for i in items if i["tag"].startswith("₹")]
        self.assertEqual(priced[0]["tag"], "₹249")
        self.assertIn("price at 01 Dec 10:30", priced[0]["text"])
        self.assertEqual(priced[0]["href"], "/p/b0api00001.html")

    def test_campaign_and_evergreen_items(self):
        camp = ({"name": "Amazon Republic Day picks", "page": "sale-amazon-republic-day.html"}, [prod("B0A"), prod("B0B")])
        items = build_site.offer_items([], [camp], now=NOW)
        self.assertEqual(items[0]["href"], "/sale-amazon-republic-day.html")
        self.assertIn("2 products", items[0]["text"])
        self.assertTrue(any(i["href"] == "/trending.html" for i in items))
        self.assertTrue(any("t.me/goingsocial" in i["href"] for i in items))

    def test_bar_rendered_in_header_and_hidden_copy_not_focusable(self):
        old = list(L.OFFERS)
        try:
            L.OFFERS[:] = [{"tag": "Trending", "text": "Today's picks", "href": "/trending.html"}]
            html = L.header({"cats": [], "collections": [], "total": 0})
            self.assertIn('class="gs-offerbar"', html)
            self.assertIn('aria-hidden="true"', html)
            self.assertIn('tabindex="-1"', html)
            L.OFFERS[:] = []
            self.assertNotIn("gs-offerbar", L.header({"cats": [], "collections": [], "total": 0}))
        finally:
            L.OFFERS[:] = old


if __name__ == "__main__":
    unittest.main()
