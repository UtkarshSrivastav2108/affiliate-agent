"""Automatic candidate review (owner, 1 Dec 2026: no manual approvals). The Claude agent is faked."""
import datetime as dt
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import candidate_auto_review as car  # noqa: E402
import gs_common as gs  # noqa: E402

TODAY = dt.date(2026, 12, 1)
Q = [{"asin": "B0AAAAAAA1", "title": "Brass Shiva idol for pooja", "category": "Devotional", "discovered_at": "2026-12-01T08:55"},
     {"asin": "B0AAAAAAA2", "title": "Car dashboard Hanuman idol", "category": "Car Dashboard Idols", "discovered_at": "2026-12-01T08:55"},
     {"asin": "B0AAAAAAA3", "title": "LED fairy lights", "category": "Home Decor", "discovered_at": "2026-12-01T08:55"},
     {"asin": "B0AAAAAAA4", "title": "Wall clock", "category": "Home Decor", "discovered_at": "2026-12-01T08:55"},
     {"asin": "B0AAAAAAA5", "title": "boAt Airdopes TWS earbuds", "category": "Electronics", "discovered_at": "2026-12-01T08:55"}]
ANSWER = [{"asin": "B0AAAAAAA1", "live": True, "title_matches": True, "stars": 4.3, "reviews": 120, "evidence": "https://www.amazon.in/dp/B0AAAAAAA1"},
          {"asin": "B0AAAAAAA2", "live": True, "title_matches": True, "stars": 3.1, "reviews": 9, "evidence": "https://www.amazon.in/dp/B0AAAAAAA2"},
          {"asin": "B0AAAAAAA3", "live": False, "title_matches": False, "stars": None, "reviews": None, "evidence": None},
          {"asin": "B0AAAAAAA4", "live": True, "title_matches": False, "stars": 4.5, "reviews": 50, "evidence": "x"}]


class AutoReview(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        (self.tmp / "candidates").mkdir()
        (self.tmp / "candidates" / "to-verify.json").write_text(json.dumps(Q))
        self.p = mock.patch.object(gs, "DATA", self.tmp)
        self.p.start()

    def tearDown(self):
        self.p.stop()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def agent(self, prompt, timeout=600):
        self.prompts.append(prompt)
        return 0, "Here you go:\n```json\n" + json.dumps(ANSWER) + "\n```"

    def test_decisions_files_and_retry(self):
        self.prompts = []
        res = car.run(limit=10, batch=5, agent=self.agent, today=TODAY)
        self.assertEqual(res, {"approved": 1, "rejected": 3, "retry": 1, "checked": 5})
        ok = json.loads((self.tmp / "candidates" / f"verified-auto-{TODAY}.json").read_text())
        self.assertEqual([p["asin"] for p in ok], ["B0AAAAAAA1"])
        self.assertEqual(ok[0]["_stars"], 4.3)
        self.assertIn("WebSearch only", ok[0]["_verified_by"])
        rej = {p["asin"]: p["reason"] for p in json.loads((self.tmp / "candidates" / f"verified-auto-{TODAY}-rejected.json").read_text())}
        self.assertIn("below", rej["B0AAAAAAA2"])
        self.assertIn("different product", rej["B0AAAAAAA4"])
        self.assertIn("audio", rej["B0AAAAAAA5"])
        left = json.loads((self.tmp / "candidates" / "to-verify.json").read_text())
        self.assertEqual([p["asin"] for p in left], ["B0AAAAAAA3"])      # unconfirmed once: retried next run
        res2 = car.run(limit=10, batch=5, agent=self.agent, today=TODAY)
        self.assertEqual(res2["rejected"], 1)                              # unconfirmed twice: rejected
        self.assertEqual(json.loads((self.tmp / "candidates" / "to-verify.json").read_text()), [])

    def test_best_categories_first_and_dry_run_changes_nothing(self):
        self.prompts = []
        with mock.patch("performance_learner.load", return_value={"category_weight": {"car.html": 0.9, "devotional.html": 0.1}}):
            car.run(limit=1, batch=1, agent=self.agent, today=TODAY, dry_run=True)
        self.assertIn("B0AAAAAAA2", self.prompts[0])                       # car weight leads
        self.assertEqual(len(json.loads((self.tmp / "candidates" / "to-verify.json").read_text())), 5)
        self.assertFalse((self.tmp / "candidates" / f"verified-auto-{TODAY}.json").exists())

    def test_variants_of_listed_or_just_approved_products_are_rejected(self):
        q = [{"asin": "B0DC6NHB6D", "title": "LADECOR Lord Shiva Canvas Framed Painting (36 x 48 Inch)", "category": "Shiva Paintings"},
             {"asin": "B0DC6QPBCF", "title": "LADECOR Lord Shiva Canvas Framed Painting (C, 36 x 48 Inch)", "category": "Shiva Paintings"},
             {"asin": "B0AAAAAAA9", "title": "Brass Diya Set", "category": "Devotional"}]
        (self.tmp / "candidates" / "to-verify.json").write_text(json.dumps(q))
        (self.tmp / "products.json").write_text(json.dumps([{"asin": "B0ZZZZZZZ1", "title": "Brass Diya Set (Pack of 2)"}]))
        ans = [{"asin": x["asin"], "live": True, "title_matches": True, "stars": 4.4, "reviews": 30, "evidence": "u"} for x in q]
        res = car.run(limit=10, batch=5, agent=lambda pr, timeout=600: (0, json.dumps(ans)), today=TODAY)
        self.assertEqual((res["approved"], res["rejected"]), (1, 2))
        ok = json.loads((self.tmp / "candidates" / f"verified-auto-{TODAY}.json").read_text())
        self.assertEqual([p["asin"] for p in ok], ["B0DC6NHB6D"])
        self.assertEqual(car.base_title("X Painting (C, 36 x 48 Inch)"), car.base_title("X Painting 36 x 48 inch"))

    def test_agent_has_only_websearch(self):
        self.assertIn("WebSearch", car.ISOLATION)
        self.assertNotIn("WebFetch", " ".join(car.ISOLATION))
        self.assertNotRegex(car.PROMPT.lower(), r"price\b(?! )|commission")

    def test_merge_picks_up_auto_files(self):
        src = (ROOT / "scripts" / "daily_run.py").read_text()
        self.assertIn('glob("verified-*.json")', src)                      # verified-auto-*.json is merged too


if __name__ == "__main__":
    unittest.main()
