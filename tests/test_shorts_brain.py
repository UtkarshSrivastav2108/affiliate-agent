"""Shorts brain (Content Agent loop in the product Shorts, owner 2 Dec 2026). Every agent and feed is faked."""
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
import gs_common as gs  # noqa: E402
import shorts_brain as sb  # noqa: E402

TODAY = dt.date(2026, 12, 2)
P = {"asin": "B0TESTHOOK", "title": "Brass Shiva Idol for Pooja Room Home Temple Murti", "category": "Devotional"}


def feed(name, rows):
    entries = "".join(f"<entry><yt:videoId>{v}</yt:videoId><title>{t}</title><published>{d}T10:00:00+00:00</published>"
                      f'<media:group><media:community><media:statistics views="{n}"/></media:community></media:group></entry>'
                      for v, t, n, d in rows)
    return f"<feed><title>{name}</title>{entries}</feed>"


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        (self.tmp / "media").mkdir()
        self.p = mock.patch.object(gs, "DATA", self.tmp)
        self.p.start()

    def tearDown(self):
        self.p.stop()
        shutil.rmtree(self.tmp, ignore_errors=True)


class Research(Base):
    def test_outliers_need_3x_median_and_enough_views(self):
        rows = [(f"v{i}", f"t{i}", 1000, "2026-11-25") for i in range(8)] + [("big", "शिव जी की मूर्ति कहाँ रखें?", 9000, "2026-11-28"),
                                                                            ("old", "पुराना", 90000, "2025-08-01")]
        name, entries = sb.parse_feed(feed("Bhakti Shorts", rows))
        self.assertEqual(name, "Bhakti Shorts")
        out = sb.outliers_of(entries, name, TODAY)
        self.assertEqual([o["video_id"] for o in out], ["big"])          # "old" is outside the lookback window
        self.assertEqual(out[0]["ratio"], 9.0)

    def test_research_discovers_scans_and_labels(self):
        rows = [(f"v{i}", f"t{i}", 1000, "2026-11-25") for i in range(8)] + [("big", "पूजा घर में ये गलती मत करना", 12000, "2026-11-30")]
        pages = {"https://www.youtube.com/@bhakti": '..."externalId":"UCaaaaaaaaaaaaaaaaaaaaaa"...',
                 sb.FEED.format("UCaaaaaaaaaaaaaaaaaaaaaa"): feed("Bhakti", rows)}

        def opener(req, timeout=0):
            body = pages[req.full_url]
            m = mock.MagicMock()
            m.__enter__.return_value.read.return_value = body.encode()
            return m

        def agent(prompt):
            if "web search" in prompt:
                return 0, json.dumps([{"name": "Bhakti", "url": "https://www.youtube.com/@bhakti"}])
            return 0, json.dumps([{"video_id": "big", "hook": "पूजा घर में ये गलती मत करना", "pattern": "mistake"}])

        with mock.patch.object(sb, "SEED_CHANNELS", {}):
            res = sb.research(TODAY, agent=agent, opener=opener)
        self.assertEqual((res["channels"], res["new_outliers"]), (1, 1))
        bank = sb.load()
        self.assertEqual(bank["outliers"][0]["pattern"], "mistake")
        with mock.patch.object(sb, "SEED_CHANNELS", {}):
            self.assertEqual(sb.research(TODAY, agent=agent, opener=opener)["new_outliers"], 0)   # not added twice

    def test_guess_pattern_fallback(self):
        self.assertEqual(sb.guess_pattern("घर में घड़ी किस दिशा में लगाएं"), "placement")
        self.assertEqual(sb.guess_pattern("ये गलती मत करना"), "mistake")
        self.assertEqual(sb.guess_pattern("क्या आप जानते हैं?"), "question")


class Hooks(Base):
    def test_checks_reject_price_numbers_promises_and_off_topic(self):
        import video_script as vs
        f = vs.facts(P)
        self.assertTrue(f)
        noun = f["noun_hi"]
        self.assertEqual(sb.check_hook(f"{noun} घर में कहाँ रखें?", f), "")
        self.assertIn("banned", sb.check_hook(f"{noun} सिर्फ ₹299 में", f))
        self.assertIn("banned", sb.check_hook(f"{noun} से घर में धन आएगा", f))
        self.assertIn("banned", sb.check_hook(f"सबसे अच्छी {noun} देखिए", f))
        self.assertEqual(sb.check_hook("ये चीज़ हर घर में होनी चाहिए", f), "does not name the product")
        self.assertEqual(sb.check_hook("Shiva idol for your home temple", f), "not Hindi")

    def test_similar_photo_hooks_never_name_a_material_or_finish(self):
        import video_script as vs
        f = vs.facts(P)
        noun = f["noun_hi"]
        self.assertIn("names a look", sb.check_hook(f"पीतल वाली {noun} देखी है?", f, similar=True))
        self.assertEqual(sb.check_hook(f"पीतल वाली {noun} देखी है?", f, similar=False), "")   # exact photo: allowed
        seen = []
        sb.hook_for({**P, "title": "Brass Shiva Idol Silver Plated for Pooja"}, TODAY, similar=True,
                    agent=lambda pr: (seen.append(pr), (0, "[]"))[1])
        self.assertNotIn("चांदी की परत", seen[0].split("FACTS")[1])            # the writer never gets look facts

    def test_hook_for_uses_first_hook_that_passes_checks_and_fact_check(self):
        import video_script as vs
        noun = vs.facts(P)["noun_hi"]
        calls = []

        def agent(prompt):
            calls.append(prompt)
            if prompt.startswith("You write"):
                return 0, json.dumps([{"hook": f"{noun} सिर्फ ₹99 में"}, {"hook": f"{noun} से किस्मत बदल जाएगी"},
                                      {"hook": f"क्या आपके मंदिर में भी {noun} है"}])
            return 0, '{"supported": true, "problem": ""}'

        h = sb.hook_for(P, TODAY, agent=agent)
        self.assertEqual(h["text"], f"क्या आपके मंदिर में भी {noun} है?")
        self.assertIn(h["pattern"], sb.PATTERNS)
        self.assertNotIn("₹", calls[0].split("FACTS")[1])                       # no price ever reaches the writer
        self.assertEqual(sum(1 for c in calls if c.startswith("FACTS")), 1)      # fact check only for the valid one

    def test_fact_check_failure_or_no_agent_keeps_old_line(self):
        import video_script as vs
        noun = vs.facts(P)["noun_hi"]
        agent = lambda pr: (0, json.dumps([{"hook": f"{noun} कहाँ रखें"}])) if pr.startswith("You write") else (0, '{"supported": false, "problem": "x"}')  # noqa: E731
        self.assertIsNone(sb.hook_for(P, TODAY, agent=agent))
        self.assertIsNone(sb.hook_for(P, TODAY, agent=lambda pr: (127, "")))

    def test_apply_hook_replaces_only_first_line(self):
        lines = [{"text": "a?", "speech": "a?", "kind": "hook"}, {"text": "b", "speech": "b", "kind": "body"}]
        out = sb.apply_hook(lines, {"text": "नया हुक?", "pattern": "question"})
        self.assertEqual([l["text"] for l in out], ["नया हुक?", "b"])
        self.assertEqual(sb.apply_hook(lines, None), lines)

    def test_pattern_choice_explores_and_avoids_last(self):
        b = sb.load()
        for p in sb.PATTERNS:
            b["patterns"][p].update(uses=5, weight=0.0)
        b["patterns"]["mistake"]["weight"] = 3.0
        self.assertEqual(sb.choose_pattern(b, "k", TODAY), "mistake")
        b["uses"]["x"] = {"pattern": "mistake", "published": "2026-12-01"}
        self.assertNotEqual(sb.choose_pattern(b, "k", TODAY), "mistake")        # never twice in a row
        b["patterns"]["secret"]["uses"] = 0
        self.assertEqual(sb.choose_pattern(b, "k", TODAY), "secret")            # untried pattern gets a turn


class Frames(Base):
    def test_frame_check_verdicts(self):
        with mock.patch.object(sb, "contact_sheet", return_value=True):
            ok, why = sb.frame_check("x.mp4", [{"text": "a"}], 20, agent=lambda pr, cwd: (0, '{"ok": false, "problems": ["text cut off"]}'))
            self.assertEqual((ok, why), (False, "text cut off"))
            self.assertEqual(sb.frame_check("x.mp4", [], 20, agent=lambda pr, cwd: (0, '{"ok": true, "problems": []}'))[0], True)
            self.assertIsNone(sb.frame_check("x.mp4", [], 20, agent=lambda pr, cwd: (127, ""))[0])   # no CLI: never blocks


class Learn(Base):
    def test_hits_weight_up_flops_write_lessons(self):
        sb.record_use("hitv", {"text": "हुक एक?", "pattern": "question"}, "A", dt.date(2026, 11, 26))
        sb.record_use("flopv", {"text": "हुक दो।", "pattern": "curiosity"}, "B", dt.date(2026, 11, 26))
        sb.record_use("newv", {"text": "हुक तीन?", "pattern": "mistake"}, "C", dt.date(2026, 12, 1))
        views = {"hitv": (900, "", "2026-11-26"), "flopv": (40, "", "2026-11-26"), "newv": (5, "", "2026-12-01"),
                 "a": (200, "", "2026-11-20"), "b": (200, "", "2026-11-21"), "c": (200, "", "2026-11-22")}
        res = sb.learn(TODAY, views=views, agent=lambda pr: (0, "Avoid vague openings; name the use."))
        self.assertEqual((res["hits"], res["flops"], res["waiting"]), (1, 1, 1))
        b = sb.load()
        self.assertEqual(b["patterns"]["question"]["weight"], 1.0)
        self.assertEqual(b["patterns"]["curiosity"]["weight"], -1.0)
        self.assertEqual(b["lessons"][-1]["text"], "Avoid vague openings; name the use.")
        self.assertEqual(sb.learn(TODAY, views=views, agent=lambda pr: (0, "x"))["hits"], 0)   # judged once only


class PipelineWiring(unittest.TestCase):
    def test_pipeline_uses_brain_only_from_cli(self):
        import video_pipeline as vp
        self.assertFalse(vp.BRAIN["on"])
        src = (ROOT / "scripts" / "video_pipeline.py").read_text()
        self.assertIn("sb.apply_hook(lines, hook)", src)
        self.assertIn("frame check:", src)
        self.assertIn("sb.record_use(", src)


if __name__ == "__main__":
    unittest.main()
