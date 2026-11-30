import datetime as dt
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import guide_writer as w  # noqa: E402

PRODUCTS = json.loads((ROOT / "data" / "products.json").read_text())


def good(slug="tiffin-box-for-office"):
    return {
        "slug": slug, "h1": "Tiffin box for office: what to check", "title": "Tiffin box for office: what to check",
        "crumb": "Tiffin boxes", "desc": "How to choose an office tiffin box: number of containers, insulation, steel or plastic, and how to keep food warm.",
        "intro": "A good office tiffin keeps lunch warm and does not leak.", "col": "Tiffin", "caption": "From the tiffins we list",
        "picks": [["B0834Q1VK4", "MILTON Delicious lunch box", "Small appetite", "Three steel containers and a tumbler as listed."],
                  ["B083KGR7BC", "MILTON Steel On 5 tier", "Big lunch", "Five tiers, 1.8 L as listed."],
                  ["B0FTZB3N91", "CELLO Airlock canisters", "Storing snacks", "Set of 6 as listed."]],
        "choose": [["Containers.", "Two or three for one person."], ["Insulation.", "Keeps food warm."], ["Steel.", "Does not stain."]],
        "faq": [["Is steel better?", "Steel does not hold smells."], ["How many tiers?", "Three for one person."], ["Microwave?", "Not steel."]],
        "note": "Details are as listed by the sellers.", "link_label": "Tiffin box for office",
    }


class Writer(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.TemporaryDirectory()
        base = Path(self.d.name)
        self.p = [mock.patch.object(w, "AUTO", base / "auto.json"), mock.patch.object(w, "LOG", base / "log.json")]
        for x in self.p:
            x.start()

    def tearDown(self):
        for x in self.p:
            x.stop()
        self.d.cleanup()

    def test_valid_guide_passes_and_is_saved_once_a_day(self):
        with mock.patch.object(w, "next_topic", return_value=({"id": "office-lunch-box", "queries": ["x"]}, "en")):
            e = w.run(today=dt.date(2026, 12, 1), ask=lambda t: json.dumps(good()), langs=("en",))
            self.assertEqual(e["status"], "published", e)
            saved = json.loads(w.AUTO.read_text())
            self.assertEqual(saved[0]["cluster"], "office-lunch-box")
            self.assertEqual(saved[0]["link_from"], ["home-kitchen.html"])
            self.assertEqual(w.run(today=dt.date(2026, 12, 1), ask=lambda t: 1 / 0, langs=("en",))["status"], "done today")

    def test_rejects_prices_ratings_unknown_asins_and_long_titles(self):
        bad = good(); bad["intro"] = "Only ₹499 and rated 4.5 stars."
        self.assertTrue(any("banned" in x for x in w.validate(bad, "en", PRODUCTS, set())))
        bad = good(); bad["picks"][0][0] = "B000000000"
        self.assertIn("pick not in today's catalogue or duplicated", w.validate(bad, "en", PRODUCTS, set()))
        bad = good(); bad["title"] = "x" * 45
        self.assertIn("title too long", w.validate(bad, "en", PRODUCTS, set()))
        bad = good(); bad["intro"] = "We may earn a commission."
        self.assertTrue(w.validate(bad, "en", PRODUCTS, set()))
        self.assertEqual(w.validate(good(), "en", PRODUCTS, set()), [])

    def test_hindi_must_be_mostly_devanagari(self):
        self.assertIn("not mostly Hindi", w.validate(good("tiffin-box-kaise-chune"), "hi", PRODUCTS, set()))

    def test_rejected_or_no_fit_publishes_nothing(self):
        with mock.patch.object(w, "next_topic", return_value=({"id": "led-bulb", "queries": ["x"]}, "en")):
            self.assertEqual(w.run(today=dt.date(2026, 12, 2), ask=lambda t: "NO_FIT", langs=("en",))["status"], "no fit")
            bad = good(); bad["faq"] = []
            self.assertEqual(w.run(today=dt.date(2026, 12, 3), ask=lambda t: json.dumps(bad), langs=("en",))["status"], "rejected")
        self.assertFalse(w.AUTO.exists())

    def test_two_a_day_one_per_language(self):
        seen = []
        def fake_next(today, log, lang):
            seen.append(lang)
            return {"id": f"c-{lang}", "queries": ["x"]}, lang
        g_hi = good("tiffin-box-kaise-chune")
        g_hi.update(h1="ऑफिस के लिए टिफिन बॉक्स कैसे चुनें", intro="अच्छा टिफिन खाना गरम रखता है और लीक नहीं होता।",
                    desc="ऑफिस के लिए टिफिन बॉक्स कैसे चुनें: कितने डिब्बे, स्टील या प्लास्टिक, खाना गरम कैसे रहे, और सफाई कैसे करें, आसान भाषा में।",
                    faq=[["स्टील अच्छा है?", "स्टील में गंध नहीं रुकती।"], ["कितने डिब्बे?", "एक व्यक्ति के लिए तीन।"], ["माइक्रोवेव?", "स्टील नहीं।"]])
        answers = iter([json.dumps(good()), json.dumps(g_hi)])
        with mock.patch.object(w, "next_topic", side_effect=fake_next):
            w.run(today=dt.date(2026, 12, 5), ask=lambda t: next(answers))
        self.assertEqual(seen, ["en", "hi"])
        self.assertEqual([g.get("lang", "en") for g in json.loads(w.AUTO.read_text())], ["en", "hi"])

    def test_festival_topics_come_first_only_inside_the_lead_window(self):
        clusters = [{"id": "evergreen-high", "priority": "high", "queries": ["x"]},
                    {"id": "xmas", "priority": "low", "queries": ["x"], "festival": "christmas"},
                    {"id": "valentine", "priority": "high", "queries": ["x"], "festival": "valentines"}]
        real = w.gs.load_json
        fake = lambda p, default=None: ({"clusters": clusters} if str(p).endswith("keyword-map.json")
                                        else [] if str(p).endswith(("guides-auto.json", "guide-writer-log.json")) else real(p, default))
        with mock.patch.object(w.gs, "load_json", side_effect=fake), mock.patch.object(w, "covered", return_value=set()):
            self.assertEqual(w.next_topic(today=dt.date(2026, 12, 1), log=[], lang="en")[0]["id"], "xmas")       # 24 days away
            self.assertEqual(w.next_topic(today=dt.date(2027, 1, 20), log=[], lang="en")[0]["id"], "valentine")  # 25 days away
            self.assertEqual(w.next_topic(today=dt.date(2026, 4, 1), log=[], lang="en")[0]["id"], "evergreen-high")  # none near

    def test_next_topic_skips_covered_and_audio(self):
        c, lang = w.next_topic(today=dt.date(2026, 12, 1), log=[])
        self.assertNotEqual(c["id"], "bluetooth-speaker")
        self.assertNotIn((c["id"], lang), w.covered())

    def test_prompt_forbids_prices_and_lists_catalogue(self):
        t = w.prompt({"id": "x", "queries": ["best tiffin box for office"], "intent": "best-for"}, "hi", PRODUCTS[:3], "2026-12-01")
        self.assertIn("Never mention prices", t)
        self.assertIn(PRODUCTS[0]["asin"], t)
        self.assertIn("HINDI", t)


if __name__ == "__main__":
    unittest.main()
