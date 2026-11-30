"""Daily owner pack: story choice, no repeats, nothing sent or recorded without the owner's chat."""
import datetime as dt
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import story_pack as sp  # noqa: E402
import guide_photos as gp  # noqa: E402

GUIDES = [{"slug": "shiv-ji-x", "h1": "शिव जी", "lang": "hi", "link_from": "devotional.html",
           "faq": [("सवाल एक?", "a"), ("सवाल दो?", "b")]},
          {"slug": "mixer-x", "h1": "मिक्सर", "lang": "hi", "link_from": ["home-kitchen.html"], "faq": [("मिक्सर?", "c")]},
          {"slug": "english-x", "h1": "English", "lang": "en", "faq": [("Q?", "d")]}]
PHOTO = {"id": "p", "file": "x.jpg", "checked": "YES", "license": "cc0", "creator": "A", "title": "T"}


class Pick(unittest.TestCase):
    def setUp(self):
        self.p = mock.patch.object(gp, "photo", side_effect=lambda k, db=None: PHOTO if not k.endswith("--v3") else None)
        self.p.start()

    def tearDown(self):
        self.p.stop()

    def test_best_category_first_and_hindi_only(self):
        c = sp.pick(GUIDES, {}, {"stories": [], "quora_sent": []}, dt.date(2026, 12, 8),
                    weights={"devotional.html": 0.5, "home-kitchen.html": 0.1})
        self.assertEqual(c[0]["slug"], "shiv-ji-x")
        c = sp.pick(GUIDES, {}, {"stories": [], "quora_sent": []}, dt.date(2026, 12, 8), weights={"home-kitchen.html": 0.9})
        self.assertEqual(c[0]["slug"], "mixer-x")
        self.assertFalse(any(g["lang"] == "en" for g, _, _ in sp.candidates(GUIDES, {})))

    def test_recent_questions_are_not_repeated(self):
        hist = {"stories": [{"date": "2026-12-07", "guide": "shiv-ji-x", "question": "सवाल एक?", "photo": "shiv-ji-x"},
                            {"date": "2026-12-06", "guide": "shiv-ji-x", "question": "सवाल दो?", "photo": "shiv-ji-x--v2"}],
                "quora_sent": []}
        c = sp.pick(GUIDES, {}, hist, dt.date(2026, 12, 8), weights={"devotional.html": 1.0})
        self.assertEqual(c[0]["slug"], "mixer-x")


class Run(unittest.TestCase):
    def test_no_owner_chat_sends_nothing_and_records_nothing(self):
        tmp = Path(tempfile.mkdtemp())
        with mock.patch.object(sp, "HISTORY", tmp / "h.json"), \
                mock.patch.object(sp, "pick", return_value=(GUIDES[0], "सवाल एक?", "shiv-ji-x")), \
                mock.patch.object(gp, "photo", return_value=PHOTO), mock.patch.object(sp, "draw", return_value=True), \
                mock.patch.object(sp, "quora_today", return_value=[]), \
                mock.patch("daily_run.owner_chat_id", return_value=None), mock.patch.object(sp, "tg") as tg:
            sp.run(today=dt.date(2026, 12, 8), out_dir=tmp, guides=GUIDES)
        tg.assert_not_called()
        self.assertFalse((tmp / "h.json").exists())

    def test_sends_story_and_answers_then_records(self):
        tmp = Path(tempfile.mkdtemp())
        (tmp / "story-2026-12-08.png").write_bytes(b"png")
        ans = [{"id": "q-1", "url": "https://www.quora.com/x", "draft": "answer text"}]
        with mock.patch.object(sp, "HISTORY", tmp / "h.json"), \
                mock.patch.object(sp, "pick", return_value=(GUIDES[0], "सवाल एक?", "shiv-ji-x")), \
                mock.patch.object(gp, "photo", return_value=PHOTO), mock.patch.object(sp, "draw", return_value=True), \
                mock.patch.object(sp, "quora_today", return_value=ans), mock.patch.object(sp.gs, "save_json") as save, \
                mock.patch.object(sp, "tg") as tg:
            sp.run(today=dt.date(2026, 12, 8), out_dir=tmp, guides=GUIDES, chat=123)
        methods = [c[0][0] for c in tg.call_args_list]
        self.assertEqual(methods, ["sendDocument", "sendMessage"])
        caption = tg.call_args_list[0][0][1]["caption"]
        self.assertIn("utm_source=instagram&utm_medium=story", caption)
        hist = [c[0][1] for c in save.call_args_list if c[0][0] == tmp / "h.json"][-1]
        self.assertEqual(hist["quora_sent"], ["q-1"])
        self.assertEqual(hist["stories"][-1]["date"], "2026-12-08")

    def test_week_one_is_already_marked_so_no_duplicates(self):
        h = json.loads((ROOT / "data" / "history" / "story-pack.json").read_text())
        self.assertEqual([s["date"] for s in h["stories"]][:7], [f"2026-12-0{i}" for i in range(1, 8)])
        self.assertEqual(len(h["quora_sent"]), 14)

    def test_multipart_request(self):
        seen = {}

        class R(io.BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        def opener(req, timeout=60):
            seen["ct"], seen["body"] = req.headers.get("Content-type"), req.data
            return R(b'{"ok": true}')
        sp.tg("sendDocument", {"chat_id": 1, "caption": "c"}, {"document": ("a.png", b"PNG", "image/png")},
              token="t", opener=opener)
        self.assertTrue(seen["ct"].startswith("multipart/form-data"))
        self.assertIn(b'filename="a.png"', seen["body"])


if __name__ == "__main__":
    unittest.main()
