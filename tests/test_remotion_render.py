"""Animated product Shorts (Remotion engine from the owner's Content Agent, 2 Dec 2026). No real render here."""
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import remotion_render as rr  # noqa: E402
import video_render as vr  # noqa: E402
import video_script as vs  # noqa: E402

P = {"asin": "B0TESTREMO", "title": "Ganesh Idol for Car Dashboard Silver Plated Murti for Home Temple", "category": "Car Dashboard Idols"}
LINES = [{"text": "गणेश जी की मूर्ति ढूंढ रहे हैं?"}, {"text": "यह गणेश जी की मूर्ति अमेज़न पर उपलब्ध है।"},
         {"text": "यह कार के लिए लिया जाता है।"}, {"text": "उत्पाद देखने के लिए चैनल के प्रोफाइल पर दिए गए लिंक पर जाएं।"}]
TIMINGS = [(0.3, 2.4), (2.7, 5.2), (5.5, 8.0), (8.3, 13.1)]


class Engine(unittest.TestCase):
    def setUp(self):
        self.f = vs.facts(P)
        self.assertTrue(self.f)

    def test_scenes_start_and_end_on_the_photo(self):
        sc = rr.scenes(LINES, self.f, P, "youtube", "hi", similar=True)
        self.assertEqual([s["type"] for s in sc][0], "photo")
        self.assertEqual(sc[0]["headline"], LINES[0]["text"])
        self.assertEqual(sc[-1], {"type": "outro", "headline": "लिंक चैनल प्रोफाइल में 👆", "photo": True})
        self.assertIn("असली उत्पाद", sc[1]["sub"])                       # similar photo -> says the real one is on the store
        self.assertEqual(rr.scenes(LINES, self.f, P, "instagram", "hi", similar=False)[-1]["headline"], "लिंक बायो में 👆")
        self.assertNotRegex(json.dumps(sc, ensure_ascii=False), r"₹|\d+%|price|कीमत")

    def test_durations_follow_the_voice(self):
        fr = rr.durations(TIMINGS, 14.0)
        self.assertEqual(sum(fr), 14 * rr.FPS)
        self.assertEqual(fr[0], round(2.7 * rr.FPS))                         # line 0 runs until line 1 starts

    def test_overlays_pass_the_disclosure_check_and_avoid_the_product(self):
        ov = rr.overlays(LINES, TIMINGS, 14.0, "hi", True, vs.SIMILAR["hi"])
        self.assertIsNone(vr.validate_disclosure(ov, 14.0, "hi", "#ad · affiliate link"))
        self.assertFalse(vr.overlaps(ov[0]["bbox"], vr.BOX))
        self.assertEqual([o["kind"] for o in ov][:2], ["disclosure", "similar"])

    def test_episode_shape(self):
        ep = rr.episode(LINES, TIMINGS, 14.0, self.f, P, "youtube", "hi", True, similar_label=vs.SIMILAR["hi"])
        self.assertEqual(ep["box"], list(vr.BOX))
        self.assertEqual(ep["disclosure"], "#ad")
        self.assertEqual(ep["similar"], vs.SIMILAR["hi"])
        self.assertEqual(len(ep["lines"]), 4)
        self.assertEqual(rr.DISCLOSURE_BBOX[0], 850)
        tsx = (ROOT / "video" / "remotion" / "src" / "Product.tsx").read_text()
        self.assertIn("left: 850, top: 34, width: 200, height: 80", tsx)   # same box as the Python overlay record

    def test_render_failure_reports_and_cleans_up(self):
        with mock.patch.object(rr, "available", return_value=True), mock.patch("shutil.copy"):
            run = mock.Mock(return_value=mock.Mock(returncode=1, stderr="boom", stdout=""))
            ok, why = rr.render({"lines": []}, "bg.png", "box.png", "v.wav", ROOT / "data" / "media" / "previews" / "zz-test.mp4", runner=run)
        self.assertFalse(ok)
        self.assertIn("boom", why)
        self.assertFalse((rr.PROJECT / "public" / "run" / "zz-test").exists())
        with mock.patch.object(rr, "available", return_value=False):
            self.assertEqual(rr.render({}, "a", "b", "c", "d.mp4")[0], False)

    def test_pipeline_falls_back_to_ffmpeg(self):
        src = (ROOT / "scripts" / "video_pipeline.py").read_text()
        self.assertIn('cfg("engine", "ffmpeg") == "remotion"', src)
        self.assertIn("animated render failed, using ffmpeg", src)


if __name__ == "__main__":
    unittest.main()
