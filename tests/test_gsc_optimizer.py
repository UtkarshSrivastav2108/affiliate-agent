import datetime as dt
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import gsc_optimizer as g  # noqa: E402

U = "https://goingsocial-deals.netlify.app/"


def page(title, h1, desc="A short description of this page that is long enough to be a real meta description here.", lang="en-IN"):
    return f'<html lang="{lang}"><head><title>{title}</title><meta name="description" content="{desc}"></head><body><h1>{h1}</h1></body></html>'


class Optimizer(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.TemporaryDirectory()
        self.root = Path(self.d.name)
        self.site = self.root / "site"
        (self.site / "guides").mkdir(parents=True)
        (self.site / "guides" / "x.html").write_text(page("Wall clock guide | Going Social Deals", "Wall clock for the living room"))
        self.p = [mock.patch.object(g, "LOG", self.root / "log.json"), mock.patch.object(g, "OVERRIDES", self.root / "ov.json")]
        for x in self.p:
            x.start()

    def tearDown(self):
        for x in self.p:
            x.stop()
        self.d.cleanup()

    def rows(self, pos=11.0, impr=60, clicks=0, query="wall clock for living room as per vastu"):
        return [{"query": query, "page": U + "guides/x.html", "clicks": clicks, "impressions": impr, "ctr": 0, "position": pos}]

    def test_waits_until_there_are_impressions(self):
        self.assertEqual(g.run(rows=[], site=self.site)["status"], "waiting: no impressions yet")

    def test_striking_distance_rewrites_title_through_overrides(self):
        new = {"title": "Wall clock for living room as per Vastu | Going Social Deals",
               "description": "Which wall suits a clock as per Vastu tradition, what size to buy and how high to hang it in your living room."}
        out = g.run(rows=self.rows(), site=self.site, ask=lambda t: json.dumps(new), totals_fn=lambda a, b: {},
                    today=dt.date(2027, 1, 1))
        self.assertEqual(out["changes"][0]["status"], "applied")
        ov = json.loads((self.root / "ov.json").read_text())
        self.assertEqual(ov["pages"]["guides/x.html"]["title"], new["title"])

    def test_rejects_titles_without_the_search_or_with_banned_words(self):
        bad = {"title": "Best clocks with 4.5 stars | Going Social Deals", "description": "x" * 80}
        out = g.run(rows=self.rows(), site=self.site, ask=lambda t: json.dumps(bad), totals_fn=lambda a, b: {},
                    today=dt.date(2027, 1, 1))
        self.assertEqual(out["changes"][0]["status"], "rejected")
        self.assertFalse((self.root / "ov.json").exists())

    def test_positions_outside_8_to_20_or_already_covered_are_left_alone(self):
        self.assertEqual(g.candidates(self.rows(pos=3), self.site, [], dt.date(2027, 1, 1)), [])
        self.assertEqual(g.candidates(self.rows(query="wall clock guide"), self.site, [], dt.date(2027, 1, 1)), [])

    def test_change_reverted_when_clicks_and_ctr_fall(self):
        (self.root / "ov.json").write_text(json.dumps({"pages": {"guides/x.html": {"title": "new"}}, "img_alt": {}}))
        log = [{"date": "2027-01-01", "page": "guides/x.html", "status": "applied", "prev": {}}]
        totals = lambda a, b: ({"guides/x.html": {"clicks": 10, "impressions": 200, "ctr": 0.05}} if a < dt.date(2027, 1, 1)
                               else {"guides/x.html": {"clicks": 2, "impressions": 200, "ctr": 0.01}})
        g.evaluate(log, dt.date(2027, 1, 30), totals)
        self.assertEqual(log[0]["status"], "reverted")
        self.assertNotIn("guides/x.html", json.loads((self.root / "ov.json").read_text())["pages"])

    def test_covers_and_page_of(self):
        self.assertTrue(g.covers("Wall clock for living room | GSD", "wall clock living room"))
        self.assertEqual(g.page_of(U), "index.html")
        self.assertEqual(g.page_of(U + "guides/x.html?x=1"), "guides/x.html")


if __name__ == "__main__":
    unittest.main()
