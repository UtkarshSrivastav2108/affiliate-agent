import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import product_notes as pn  # noqa: E402

GOOD = {"summary": "A large canvas wall painting of Lord Shiva, as listed, for a living room or a pooja room wall. Canvas is light and easy to hang on a plain wall at home.",
        "good_for": ["A devotional living room wall", "Gifting on Mahashivratri"],
        "check": ["Confirm the exact size on the store page", "Check whether a hook is included", "Read the return policy"],
        "faq": [["Is it ready to hang?", "Check the store page; some come stretched on a frame."], ["Will colours match?", "Screens vary slightly."]]}


class Notes(unittest.TestCase):
    def test_valid_note_passes(self):
        self.assertEqual(pn.validate(GOOD), [])

    def test_rejects_prices_ratings_and_bad_shapes(self):
        bad = dict(GOOD, summary=GOOD["summary"] + " Only ₹499, rated 4.3 stars.")
        self.assertTrue(any("banned" in x for x in pn.validate(bad)))
        self.assertIn("check", pn.validate(dict(GOOD, check=["one"])))
        self.assertIn("summary length", pn.validate(dict(GOOD, summary="short")))
        self.assertIn("faq", pn.validate(dict(GOOD, faq=[["q", "a"]])))

    def test_run_saves_only_valid_notes(self):
        prods = [{"asin": "B000000001", "title": "A", "category": "Shiva Paintings"},
                 {"asin": "B000000002", "title": "B", "category": "Home Decor"}]
        with tempfile.TemporaryDirectory() as d:
            notes = Path(d) / "notes.json"
            with mock.patch.object(pn, "NOTES", notes), mock.patch.object(pn.gs, "load_json",
                    side_effect=lambda p, default=None: prods if str(p).endswith("products.json") else
                    (json.loads(Path(p).read_text()) if Path(p).exists() else default)):
                out = pn.run(batch=10, max_n=5, ask=lambda t: json.dumps({"B000000001": GOOD, "B000000002": {"summary": "x"}}))
            saved = json.loads(notes.read_text())
        self.assertEqual(out["saved"], 1)
        self.assertIn("B000000001", saved)
        self.assertIn("B000000002", out["rejected"])

    def test_prompt_lists_products_and_rules(self):
        t = pn.prompt([{"asin": "B000000001", "title": "Lamp", "category": "Home Decor", "blurb": "A lamp."}], "2026-12-01")
        self.assertIn("B000000001", t)
        self.assertIn("never mention prices", t)


if __name__ == "__main__":
    unittest.main()
