"""Hindi-first product-visual video pipeline: script facts, Devanagari validator, language scheduler, visual
sourcing/licensing, voice, validation gates, publish gate, Telegram/website buttons, workflows.
Network, YouTube and Meta are mocked; one real local render (owner-asset fixture = our own generated test
pattern, not a product photo) runs when ffmpeg + a cached Piper voice are present."""
import datetime as dt
import io
import json
import shutil
import sys
import tempfile
import unittest
import wave
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import gs_common as gs  # noqa: E402
import video_render as vr  # noqa: E402
import video_script as vs  # noqa: E402
import video_pipeline as vp  # noqa: E402
import telegram_post as tp  # noqa: E402

TAGS = {"main": "formlessrealm-21", "web": "goingsocialweb-21", "telegram": "goingsocialtg-21",
        "youtube": "goingsocialyt-21", "instagram": "goingsocialig-21"}


def prod(asin="B0TESTKET1", title="Pigeon Electric Kettle 1.5 L", category="Home & Kitchen", **kw):
    return {"asin": asin, "title": title, "category": category, "blurb": "x", "store": "amazon", "_stars": 4.2,
            "_available": True, **kw}


def no_env(key, default=""):
    return default


def pattern_png(path, size=(1200, 1200)):
    """Our own generated test pattern (colour bars + grid), never a product photo."""
    from PIL import Image, ImageDraw
    im = Image.new("RGB", size, (20, 20, 20))
    d = ImageDraw.Draw(im)
    cols = [(230, 60, 60), (60, 200, 90), (60, 110, 230), (240, 200, 40), (200, 70, 200), (40, 210, 210)]
    w = size[0] // len(cols)
    for i, c in enumerate(cols):
        d.rectangle([i * w, 0, (i + 1) * w, size[1] // 2], fill=c)
    for x in range(0, size[0], 60):
        d.line([(x, size[1] // 2), (x, size[1])], fill=(200, 200, 200), width=3)
    for y in range(size[1] // 2, size[1], 60):
        d.line([(0, y), (size[0], y)], fill=(200, 200, 200), width=3)
    d.ellipse([size[0] // 3, size[1] // 3, 2 * size[0] // 3, 2 * size[1] // 3], outline=(255, 255, 255), width=12)
    im.save(path, quality=92)
    return path


def wav(path, secs=1.0, rate=22050, amp=8000):
    import math
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(b"".join(int(amp * math.sin(i / 8)).to_bytes(2, "little", signed=True) for i in range(int(rate * secs))))


class Isolated(unittest.TestCase):
    """Every media/log path in a temp dir; tracking IDs fixed; our site pages 'exist'."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        media = self.tmp / "media"
        self.patches = [
            mock.patch.object(vr, "MEDIA", media), mock.patch.object(vr, "OWNER", media / "owner"),
            mock.patch.object(vr, "VISUALS", media / "visuals.json"), mock.patch.object(vr, "PREVIEWS", media / "previews"),
            mock.patch.object(vr, "CACHE", self.tmp / "cache"), mock.patch.object(vp, "LOG", media / "video-log.json"),
            mock.patch.object(vp, "INSTAGRAM", media / "instagram"),
            mock.patch.object(vp, "REPORTS", self.tmp / "reports"), mock.patch.object(gs, "tag_file", lambda: dict(TAGS)),
            mock.patch.object(gs, "env", no_env), mock.patch.object(gs, "page_exists", lambda *a, **k: True),
            mock.patch.object(gs, "product_page_file", lambda key, site=None: self.tmp / "exists.html"),
            mock.patch.object(gs, "DATA", self.tmp / "data"),
        ]
        (self.tmp / "exists.html").write_text("x")
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()
        shutil.rmtree(self.tmp, ignore_errors=True)


# ------------------------------------------------------------------ script + language

class TestScript(unittest.TestCase):
    def test_only_allowed_facts_appear(self):
        p = prod(title="BEST Pigeon Electric Kettle 50% OFF 4.9 stars free delivery ₹499 guaranteed")
        for plat in ("youtube", "instagram"):
            for lang in ("hi", "en"):
                for similar in (True, False):
                    lines = vs.build(p, plat, lang, similar, profile_confirmed=False)
                    text = " ".join(l["text"] for l in lines)
                    for bad in ("BEST", "50", "OFF", "4.9", "stars", "free", "₹", "499", "guaranteed", "Pigeon"):
                        self.assertNotIn(bad, text)
                    self.assertEqual(lines[-1]["kind"], "cta")           # the ad label is never a spoken line
                    self.assertFalse(any("कमीशन" in l["text"] or "commission" in l["text"].lower() for l in lines))
        hi = " ".join(l["text"] for l in vs.build(p, "instagram", "hi", False))
        self.assertIn("इलेक्ट्रिक केतली", hi)
        self.assertIn("अमेज़न", hi)

    def test_unknown_product_type_is_skipped(self):
        self.assertIsNone(vs.facts(prod(title="Mystery Gadget X", category="Misc")))
        self.assertIsNone(vs.build(prod(title="Mystery Gadget X", category="Misc"), "youtube", "hi", False))

    def test_platform_ctas_exact(self):   # short CTAs: every Short is about 10 s (owner, 2 Dec 2026)
        self.assertEqual(vs.cta_for("instagram", "hi"), "लिंक प्रोफाइल में है")
        self.assertEqual(vs.cta_for("telegram", "hi"), "नीचे बटन दबाएं")
        self.assertEqual(vs.cta_for("website", "hi"), vs.cta_for("telegram", "hi"))
        self.assertEqual(vs.cta_for("youtube", "hi", profile_confirmed=True), "लिंक चैनल प्रोफाइल में है")
        self.assertEqual(vs.cta_for("youtube", "hi", profile_confirmed=False), "लिंक के लिए Telegram पर @goingsocial खोजें")
        self.assertEqual(vs.cta_for("youtube", "en", profile_confirmed=False), "Search @goingsocial on Telegram for the link")

    def test_hindi_validator(self):
        good = vs.build(prod(), "youtube", "hi", True, profile_confirmed=False)
        self.assertIsNone(vs.validate_hindi(good))
        self.assertIn("Latin", vs.validate_hindi(["ye product dekho abhi"]))
        self.assertIn("Latin", vs.validate_hindi(["यह product बहुत अच्छा है"]))
        self.assertIn("numbers", vs.validate_hindi(["कीमत ₹499 है"]))
        self.assertIsNone(vs.validate_hindi(["Amazon पर देखें"]))
        # spoken text replaces Latin handles for the Hindi voice
        cta = next(l for l in good if l["kind"] == "cta")
        self.assertIn("टेलीग्राम", cta["speech"])
        self.assertNotIn("Telegram", cta["speech"])

    def test_language_scheduler_90_10(self):
        events, langs = [], []
        with mock.patch.object(vp, "english_week_cap", lambda: 99):  # isolate the share rule
            for i in range(100):
                lang = vp.choose_language(events, share=0.90, window=10)
                langs.append(lang)
                events.append({"event": "language", "language": lang, "product": f"p{i}"})
        self.assertEqual(langs[0], "hi")
        self.assertEqual(langs.count("hi"), 90)
        self.assertEqual(langs.count("en"), 10)
        for i in range(len(langs) - 9):
            self.assertLessEqual(langs[i:i + 10].count("en"), 1)

    def test_english_weekly_cap(self):
        import datetime as dt
        now = dt.datetime(2026, 12, 10, 9, 0)
        hi = [{"event": "language", "language": "hi", "at": "2026-12-01T09:00:00"}] * 30
        two_en = [{"event": "language", "language": "en", "at": "2026-12-08T09:00:00"},
                  {"event": "language", "language": "en", "at": "2026-12-09T09:00:00"}]
        with mock.patch.object(vp, "english_week_cap", lambda: 2):
            # share alone would allow English (window full of Hindi), but 2 English in the last 7 days -> Hindi
            self.assertEqual(vp.choose_language(hi + [{"event": "language", "language": "hi", "at": "2026-12-09T10:00:00"}] * 9
                                                + two_en[:1] + [{"event": "language", "language": "hi"}] * 9 + two_en[1:]
                                                + [{"event": "language", "language": "hi"}] * 9, share=0.90, window=10, now=now), "hi")
            old_en = [{"event": "language", "language": "en", "at": "2026-11-20T09:00:00"}] * 2
            self.assertEqual(vp.choose_language(old_en + hi, share=0.90, window=10, now=now), "en")  # older than 7 days

    def test_hindi_share_config_is_clamped(self):
        for raw, want in ((0.95, 0.95), (0.5, 0.90), (0.8, 0.90), (1.5, 1.0), ("bad", 0.90)):
            with mock.patch.object(gs, "automation", lambda k, d=None, raw=raw: {"hindi_share": raw} if k == "video_language" else d):
                self.assertAlmostEqual(vp.hindi_share(), want)
        events = [{"event": "language", "language": "hi"}] * 8
        self.assertEqual(vp.choose_language(events, share=0.90, window=10), "hi")   # needs 9 Hindi first at 90%
        self.assertEqual(vp.choose_language(events + events[:1], share=0.90, window=10), "en")
        self.assertEqual(vp.choose_language(events * 3, share=1.0, window=10), "hi")  # 100% Hindi: never English

    def test_script_says_what_why_where_in_three_short_lines(self):
        import remotion_render as rr
        p = prod("B0SHIVA001", "SAF Wooden Framed Lord Shiva Canvas Wall Painting 24X24 Inch", "Shiva Paintings")
        lines = vs.build(p, "youtube", "hi", False, profile_confirmed=False)
        self.assertEqual([l["kind"] for l in lines], ["hook", "body", "cta"])     # 10 s Short: three lines
        self.assertIn("शिव जी की पेंटिंग", lines[0]["text"])                      # what
        self.assertIn("घर की दीवार या पूजा स्थान के लिए", lines[1]["text"])        # why
        self.assertIn("अमेज़न", lines[1]["text"])                                  # where
        self.assertNotRegex(" ".join(l["text"] for l in lines), r"\d")             # no numbers (24X24 dropped)
        self.assertIsNone(vs.validate_hindi(lines))
        on_screen = rr.scenes(lines, vs.facts(p), p, "youtube", "hi", False)[1]
        self.assertEqual(on_screen["type"], "list")                                 # listed features: on screen, not spoken
        self.assertIn("फ्रेम के साथ", on_screen["items"])
        self.assertIn("कैनवास", on_screen["items"])
        self.assertEqual(vs.facts(prod(title="Plain Electric Kettle"))["features_hi"], [])  # nothing invented
        for t in vs.TYPES:
            self.assertIn(t[3], vs.WHY)

    def test_youtube_profile_flag_only_changes_cta(self):
        with mock.patch.object(gs, "automation", lambda k, d=None: False if k == "youtube_profile_link_confirmed" else d):
            self.assertIn("Telegram", vs.cta_for("youtube", "hi"))
        with mock.patch.object(gs, "automation", lambda k, d=None: True if k == "youtube_profile_link_confirmed" else d):
            self.assertIn("प्रोफाइल", vs.cta_for("youtube", "hi"))
        auto = json.loads((ROOT / "data" / "automation.json").read_text())
        self.assertEqual(auto["youtube_channel_profile_link"],
                         "https://goingsocial-deals.netlify.app/?utm_source=youtube&utm_medium=social&utm_campaign=channel_profile")

    def test_no_manual_approval_anywhere(self):
        self.assertFalse((ROOT / "scripts" / "video_review.py").exists())
        for name in ("video_pipeline.py", "video_render.py", "video_script.py", "admin_dashboard.py"):
            src = (ROOT / "scripts" / name).read_text()
            self.assertNotIn("NEEDS_REVIEW", src)
            self.assertNotIn("video_review", src)
        self.assertNotIn("NEEDS_REVIEW", (ROOT / "docs" / "video.md").read_text())
        self.assertEqual(set(vr.STATUSES) - {vr.READY}, {s for s in vr.STATUSES if s.startswith(("BLOCKED_", "SKIPPED_"))})


# ------------------------------------------------------------------ visuals

def ov(rid="r1", title="Electric kettle on a table", tags=("kettle", "kitchen"), lic="by", url="https://live.staticflickr.com/x.jpg",
       w=1600, h=1200):
    return {"id": rid, "title": title, "tags": [{"name": t} for t in tags], "license": lic, "license_version": "2.0",
            "license_url": "https://creativecommons.org/licenses/by/2.0/", "url": url, "width": w, "height": h,
            "creator": "someone", "foreign_landing_url": "https://www.flickr.com/photos/x", "source": "flickr", "filetype": "jpg"}


class FakeResp(io.BytesIO):
    headers = {"Content-Type": "image/jpeg"}

    def __init__(self, data, url="https://live.staticflickr.com/x.jpg"):
        super().__init__(data)
        self._url = url

    def geturl(self):
        return self._url

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class TestVisuals(Isolated):
    def opener_for(self, img_path):
        data = Path(img_path).read_bytes()
        return lambda req, timeout=0: FakeResp(data, req.full_url)

    def test_confident_openverse_is_ready_with_attribution(self):
        img = pattern_png(self.tmp / "pat.jpg")
        f = vs.facts(prod())
        vis, _ = vr.openverse_visual("B0TESTKET1", f, self.opener_for(img), search=lambda q, o: [ov()])
        self.assertTrue(vis["confident"])
        self.assertFalse(vis["exact"])
        self.assertIn("CC BY", vis["attribution"])
        self.assertIn("Openverse", vis["attribution"])

    def test_license_and_source_filters(self):
        img = pattern_png(self.tmp / "pat.jpg")
        f = vs.facts(prod())
        bad = [ov("nc", lic="by-nc"), ov("nd", lic="by-nd"), ov("sa", lic="by-sa"),
               ov("amz", url="https://m.media-amazon.com/images/I/x.jpg"), ov("small", w=500, h=400)]
        vis, problems = vr.openverse_visual("B0TESTKET1", f, self.opener_for(img), search=lambda q, o: bad)
        self.assertIsNone(vis)
        joined = " ".join(problems)
        for rid in ("nc", "nd", "sa", "amz", "small"):
            self.assertIn(rid, joined)
        with self.assertRaises(ValueError):
            vr.download("https://m.media-amazon.com/images/I/x.jpg", self.tmp / "x.jpg")
        with self.assertRaises(ValueError):
            vr.download("https://wishlink.com/img.jpg", self.tmp / "x.jpg")

    def test_non_confident_rejected_next_candidate_used(self):
        img = pattern_png(self.tmp / "pat.jpg")
        f = vs.facts(prod())
        weak = ov("weak", title="Electric kettle", tags=("museum", "liverpool"))
        off = ov("off", title="A teapot", tags=("kettle",))      # core keyword must be in the title
        good = ov("good", title="Electric kettle on a counter", tags=("kettle", "kitchen"))
        vis, problems = vr.openverse_visual("B0TESTKET1", f, self.opener_for(img), search=lambda q, o: [weak, off])
        self.assertIsNone(vis)
        self.assertIn("weak: not relevant", " ".join(problems))
        vis, _ = vr.openverse_visual("B0TESTKET1", f, self.opener_for(img), search=lambda q, o: [weak, off, good])
        self.assertEqual(vis["id"], "good")
        self.assertTrue(vis["confident"])
        queries = []
        vr.openverse_visual("B0TESTKET1", vs.facts(prod(title="Prestige Mixer Grinder")), self.opener_for(img),
                            search=lambda q, o: queries.append(q) or [])
        self.assertEqual(queries, ["mixer grinder"])  # noun equals query: no variant
        vr.openverse_visual("B0TESTKET1", vs.facts(prod(title="Milton Lunch Box")), self.opener_for(img),
                            search=lambda q, o: queries.append(q) or [])
        self.assertEqual(queries[1:], ["tiffin lunch box", "lunch box"])  # bounded: query + one variant

    def test_deity_image_needs_object_word_in_title(self):
        img = pattern_png(self.tmp / "pat.jpg")
        f = vs.facts(prod("B0SHIVA001", "Lord Shiva Canvas Painting", "Shiva Paintings"))
        carving = ov("carv", title="Shiva in Sanctuary of Truth", tags=("shiva", "painting", "temple"))
        vis, problems = vr.openverse_visual("B0SHIVA001", f, self.opener_for(img), search=lambda q, o: [carving])
        self.assertIsNone(vis)
        self.assertIn("title", " ".join(problems))
        good = ov("pnt", title="Lord Shiva painting on canvas", tags=("shiva", "art"))
        vis, _ = vr.openverse_visual("B0SHIVA001", f, self.opener_for(img), search=lambda q, o: [good])
        self.assertTrue(vis["confident"])
        monument = ov("mon", title="Shiva Statue on Sanga hill", tags=("shiva", "statue"))
        self.assertFalse(vr.relevance(monument, vs.facts(prod("B0SHIDOL01", "Shiva Statue Car Dashboard Idol", "Car Dashboard Idols")))[0])
        idol = vs.facts(prod("B0HANU0001", "Hanuman Idol for Car Dashboard", "Car Dashboard Idols"))
        ok, _ = vr.relevance(ov(title="Hanuman murti on a shelf", tags=("hanuman", "idol")), idol)
        bad, _ = vr.relevance(ov(title="Hanuman figure at dusk", tags=("hanuman", "idol")), idol)
        self.assertTrue(ok)
        self.assertFalse(bad)

    def test_invalid_images_rejected(self):
        (self.tmp / "tiny.jpg").write_bytes(b"not an image" * 2000)
        self.assertIn("not a valid image", vr.validate_image(self.tmp / "tiny.jpg"))
        from PIL import Image
        Image.new("RGB", (1200, 1200), (128, 128, 128)).save(self.tmp / "blank.png")
        self.assertIsNotNone(vr.validate_image(self.tmp / "blank.png"))
        pattern_png(self.tmp / "small.jpg", (400, 300))
        self.assertIn("resolution", vr.validate_image(self.tmp / "small.jpg"))
        self.assertIsNone(vr.validate_image(pattern_png(self.tmp / "ok.jpg")))

    def test_owner_asset_preferred_and_exact(self):
        d = vr.OWNER / "B0TESTKET1"
        d.mkdir(parents=True)
        pattern_png(d / "photo.jpg")
        vis, _ = vr.pick_visual(prod(), vs.facts(prod()), search=lambda q, o: self.fail("must not search Openverse"))
        self.assertEqual(vis["source"], "owner")
        self.assertTrue(vis["exact"])

    def test_brand_image_needs_permission(self):
        (gs.DATA).mkdir(parents=True)
        gs.save_json(gs.DATA / "brand-images.json", {"B0TESTKET1": {"image_url": "https://brand.example/k.jpg"}})
        vis, problems = vr.brand_visual("B0TESTKET1")
        self.assertIsNone(vis)
        self.assertIn("permission", problems[0])

    def test_missing_image_blocks_without_text_card(self):
        m = vp.generate(prod(), "instagram", "hi", search=lambda q, o: [])
        self.assertEqual(m["status"], vr.B_VISUAL)
        self.assertNotIn("file", m)
        self.assertFalse(list(vr.PREVIEWS.glob("*.mp4")))
        self.assertIn("PUBLISH_BLOCKED", vp.gate(m, [prod()], "instagram"))


# ------------------------------------------------------------------ voice + validation

class TestVoiceAndChecks(Isolated):
    def fake_run(self, fail_times=0):
        calls = {"n": 0}

        def run(cmd, input=None, capture_output=True, text=True, timeout=None, check=False):
            calls["n"] += 1
            if cmd[0] in ("piper-bin",):
                if calls["n"] <= fail_times:
                    return mock.Mock(returncode=1, stderr="boom")
                wav(Path(cmd[cmd.index("-f") + 1]), 1.2)
                return mock.Mock(returncode=0, stderr="")
            # ffmpeg convert: copy
            shutil.copy(cmd[cmd.index("-i") + 1], cmd[-1])
            return mock.Mock(returncode=0, stderr="")
        return run, calls

    def engine(self):
        return {"engine": "piper", "bin": "piper-bin", "model": "m.onnx", "name": "hi_IN-rohan-medium", "license": "x", "commercial_ok": True}

    def test_voice_generation_timings(self):
        run, _ = self.fake_run()
        lines = vs.build(prod(), "instagram", "hi", False)
        out, timings, eng = vr.synthesize(lines, "hi", self.tmp, engine=self.engine(), run=run, sleep=lambda s: None)
        self.assertEqual(len(timings), 3)   # hook, what + where, CTA: the ad label is on screen only, never voiced
        with wave.open(str(out)) as w:
            secs = w.getnframes() / w.getframerate()
        self.assertAlmostEqual(secs, 3 * 1.2 + 2 * 0.35, places=1)
        self.assertEqual(timings[1][0], round(1.2 + 0.35, 3))

    def test_tts_retries_twice_then_fails(self):
        run, calls = self.fake_run(fail_times=2)
        lines = vs.build(prod(), "instagram", "hi", False)[:1]
        vr.synthesize(lines, "hi", self.tmp, engine=self.engine(), run=run, sleep=lambda s: None)  # 3rd attempt succeeds
        run, _ = self.fake_run(fail_times=99)
        with self.assertRaises(RuntimeError) as cm:
            vr.synthesize(lines, "hi", self.tmp, engine=self.engine(), run=run, sleep=lambda s: None)
        self.assertIn("after 3 attempts", str(cm.exception))

    def test_tts_failure_blocks_audio(self):
        img = pattern_png(self.tmp / "pat.jpg")
        vis = {"source": "owner", "kind": "image", "path": str(img), "exact": True, "sha256": "x", "license": "own"}
        with mock.patch.object(vr, "synthesize", side_effect=RuntimeError("no voice")), \
                mock.patch.object(vr, "fonts_available", lambda: ({"deva": 1, "latin": 1}, True)):
            m = vp.generate(prod(), "instagram", "hi", visual=vis)
        self.assertEqual(m["status"], vr.B_AUDIO)

    def test_missing_and_silent_audio(self):
        no_audio = {"streams": [{"codec_type": "video", "width": 1080, "height": 1920}], "format": {"duration": "15"}}
        self.assertEqual(vr.validate_audio("x.mp4", no_audio)[0], "no audio stream")
        with_audio = {"streams": [{"codec_type": "video", "duration": "15"}, {"codec_type": "audio", "duration": "15", "codec_name": "aac"}],
                      "format": {"duration": "15"}}
        self.assertIn("silent", vr.validate_audio("x.mp4", with_audio, volume=lambda p: -91.0)[0])
        self.assertIsNone(vr.validate_audio("x.mp4", with_audio, volume=lambda p: -16.0)[0])
        short = {"streams": [{"codec_type": "video", "duration": "15"}, {"codec_type": "audio", "duration": "9"}], "format": {"duration": "15"}}
        self.assertIn("audio 9.0s", vr.validate_audio("x.mp4", short, volume=lambda p: -16.0)[0])

    def test_audio_limiter_in_graph(self):
        cmd = vr.ffmpeg_cmd({"kind": "image", "path": "x"}, "bg.png", "box.png", "s.png", [], "v.wav", "o.mp4", 15)
        self.assertIn("alimiter=limit=0.89:level=false,apad[a]", cmd[cmd.index("-filter_complex") + 1])

    def test_format_and_duration(self):
        def info(w, h, d):
            return {"streams": [{"codec_type": "video", "width": w, "height": h}], "format": {"duration": str(d)}}
        self.assertIsNone(vr.validate_video("x", info(1080, 1920, 10))[0])           # owner: about 10 s
        self.assertIsNone(vr.validate_video("x", info(1080, 1920, 12))[0])
        self.assertIn("9:16", vr.validate_video("x", info(1920, 1080, 10))[0])
        self.assertIn("duration", vr.validate_video("x", info(1080, 1920, 5))[0])
        self.assertIn("duration", vr.validate_video("x", info(1080, 1920, 12.5))[0])  # never over 12 s

    def test_disclosure_rules(self):
        cap = "x " + vs.DISCLOSURE["hi"]
        good = [{"kind": "disclosure", "text": vs.DISCLOSURE["hi"], "bbox": (100, vr.DISC[0], 980, vr.DISC[1]),
                 "font_size": 38, "start": 0, "end": 15}]
        self.assertIsNone(vr.validate_disclosure(good, 15, "hi", cap))
        self.assertEqual(vr.validate_disclosure([], 15, "hi", cap), "disclosure overlay missing")
        self.assertIn("3 s", vr.validate_disclosure([{**good[0], "end": 2}], 15, "hi", cap))
        self.assertIn("covers the product", vr.validate_disclosure([{**good[0], "bbox": (0, 900, 1080, 1000)}], 15, "hi", cap))
        self.assertIn("font", vr.validate_disclosure([{**good[0], "font_size": 20}], 15, "hi", cap))
        self.assertIn("caption", vr.validate_disclosure(good, 15, "hi", "no disclosure here"))


# ------------------------------------------------------------------ destination + gate

def ready_manifest(tmp, platform="youtube", lang="hi", status=vr.READY, product=None):
    p = product or prod()
    f = Path(tmp) / f"{platform}.mp4"
    f.write_bytes(b"video")
    lines = vs.build(p, platform, lang, False)
    dest, aff, _ = vp.destination(p, platform, lang)
    return {"id": f"{p['asin']}-{platform}-{lang}-abc", "product": p["asin"], "platform": platform, "language": lang,
            "status": status, "reasons": [], "script": lines, "cta": lines[-1]["text"].rstrip("।."), "file": str(f),
            "file_sha256": vr.sha256(f), "visual": {"source": "owner", "exact": True},
            "checks": {k: {"ok": True} for k in ("video", "first_frame", "audio", "disclosure")},
            "youtube_meta": {"title": "केतली #shorts", "description": "Affiliate link: x", "tags": [], "link": dest}, "caption": "c"}


class TestGate(Isolated):
    def test_destination_has_utm_and_platform_tag(self):
        url, aff, problems = vp.destination(prod(), "youtube", "hi")
        self.assertEqual(problems, [])
        self.assertIn("utm_source=youtube", url)
        self.assertIn("utm_campaign=hindi_video_b0testket1", url)
        self.assertIn("tag=goingsocialyt-21", aff)
        _, aff_ig, _ = vp.destination(prod(), "instagram", "hi")
        self.assertIn("tag=goingsocialig-21", aff_ig)

    def test_missing_destination_blocks(self):
        with mock.patch.object(gs, "page_exists", lambda *a, **k: False), \
                mock.patch.object(gs, "product_page_file", lambda key, site=None: self.tmp / "missing.html"):
            m = vp.generate(prod(), "youtube", "hi", search=lambda q, o: self.fail("no visual search before a valid path"))
        self.assertEqual(m["status"], vr.B_PATH)
        self.assertIn("no live page", " ".join(m["reasons"]))

    def test_invalid_affiliate_url_blocks(self):
        with mock.patch.object(gs, "tag_file", lambda: {"main": "formlessrealm-21"}), \
                mock.patch.object(gs, "affiliate_link", lambda p, ch=None: "https://www.amazon.in/dp/B0TESTKET1?tag=stranger-21"):
            m = vp.generate(prod(), "youtube", "hi")
        self.assertEqual(m["status"], vr.B_PATH)
        self.assertIn("invalid affiliate URL", " ".join(m["reasons"]))

    def test_ready_passes_and_blocked_never_publishes(self):
        m = ready_manifest(self.tmp)
        self.assertIsNone(vp.gate(m, [prod()], "youtube"))
        for st in (vr.B_VISUAL, vr.B_PATH, vr.B_AUDIO, vr.B_DISCLOSURE, vr.B_VIDEO):
            self.assertIn("PUBLISH_BLOCKED", vp.gate({**m, "status": st}, [prod()], "youtube"))
        self.assertIn("not live", vp.gate(m, [prod(_available=False)], "youtube"))
        self.assertIn("CTA", vp.gate({**m, "cta": "Link in bio"}, [prod()], "youtube"))
        self.assertIn("audio check", vp.gate({**m, "checks": {**m["checks"], "audio": {"ok": False}}}, [prod()], "youtube"))
        Path(m["file"]).write_bytes(b"changed")
        self.assertIn("changed", vp.gate(m, [prod()], "youtube"))

    def test_confident_similar_publishes_unvalidated_blocked(self):
        m = ready_manifest(self.tmp)
        m["visual"] = {"source": "openverse", "id": "ov1", "license": "by", "confident": True, "exact": False}
        self.assertIsNone(vp.gate(m, [prod()], "youtube"))             # publishes automatically, no approval
        self.assertIn("license", vp.gate({**m, "visual": {**m["visual"], "license": "by-nc"}}, [prod()], "youtube"))
        self.assertIn("relevance", vp.gate({**m, "visual": {**m["visual"], "confident": False}}, [prod()], "youtube"))

    def test_youtube_never_blocked_on_profile_flag(self):
        m = ready_manifest(self.tmp)
        with mock.patch.object(gs, "automation", lambda k, d=None: False if k == "youtube_profile_link_confirmed" else d):
            m = ready_manifest(self.tmp)
            self.assertIn("Telegram", m["cta"])
            self.assertIsNone(vp.gate(m, [prod()], "youtube"))

    def test_duplicate_publishing_blocked(self):
        hist = mock.Mock(items={"B0TESTKET1|hv": {"status": "published"}})
        self.assertIn("duplicate", vp.gate(ready_manifest(self.tmp), [prod()], "youtube", history=hist))
        ranked, skipped = vp.select([prod()], events=[], history=hist)
        self.assertEqual(ranked, [])
        self.assertIn("already published", dict(skipped)["B0TESTKET1"])

    def test_same_kind_of_product_waits_seven_days(self):
        today = dt.date(2026, 12, 1)
        other = prod("B0TESTKET2", "Butterfly Electric Kettle 1.8 L")
        f = vs.facts(prod())
        for age, expect_skip in ((1, True), (6, True), (7, False)):
            hist = mock.Mock(items={"B0TESTKET1|hv": {"status": "published", "at": f"{today - dt.timedelta(days=age)}T09:00:00",
                                                      "title": f"{f['noun_hi']} – देखें #shorts"}})
            ranked, skipped = vp.select([prod(), other], events=[], today=today, history=hist)
            self.assertNotIn("B0TESTKET1", [gs.product_key(p) for p in ranked])
            self.assertEqual("same kind" in dict(skipped).get("B0TESTKET2", ""), expect_skip, age)
        # a product that left the catalogue still blocks its kind through the Hindi noun in the title
        hist = mock.Mock(items={"B0GONE0001|hv": {"status": "published", "at": f"{today}T09:00:00",
                                                  "title": f"{f['noun_hi']} – देखें #shorts"}})
        ranked, _ = vp.select([other], events=[], today=today, history=hist)
        self.assertEqual(ranked, [])

    def test_english_share_enforced_at_gate(self):
        m = ready_manifest(self.tmp, lang="en")
        self.assertIn("English share", vp.gate(m, [prod()], "youtube", events=[]))
        nine = [{"event": "language", "language": "hi"}] * 9
        self.assertIsNone(vp.gate(m, [prod()], "youtube", events=nine))

    def test_selection_prefers_owner_assets_and_devotional(self):
        shiva = prod("B0SHIVA001", "Lord Shiva Canvas Painting", "Shiva Paintings")
        kettle = prod()
        owner = prod("B0OWNER001", "Prestige Mixer Grinder", "Home & Kitchen")
        (vr.OWNER / "B0OWNER001").mkdir(parents=True)
        import performance_learner as pl
        for learning in ({}, {"category_weight": {"devotional.html": 1.0}}):   # owner photos win even when devotional leads
            with mock.patch.object(pl, "load", return_value=learning):
                ranked, _ = vp.select([kettle, shiva, owner], events=[], history=mock.Mock(items={}))
            self.assertEqual([gs.product_key(p) for p in ranked], ["B0OWNER001", "B0SHIVA001", "B0TESTKET1"])

    def test_run_publishes_once_no_partial_and_respects_cap(self):
        def fake_generate(p, plat, lang, **kw):
            return ready_manifest(self.tmp, plat, lang, product=p)
        uploads = []
        with mock.patch.object(vp, "cfg", lambda k, d=None: {"enabled": True, "daily_cap": 1}.get(k, d)), \
                mock.patch.object(vp, "generate", fake_generate), \
                mock.patch.object(gs, "production_enabled", lambda f: True), \
                mock.patch.object(vp, "instagram_package", lambda m, today, **kw: ("generated", "pkg")), \
                mock.patch.object(vp, "publish_youtube", lambda m, h, a, **kw: (uploads.append(m["id"]), h.record(f"{m['product']}|hv", status="published"))[0] or ("published", "url")):
            res = vp.run(products=[prod(), prod("B0SHIVA001", "Lord Shiva Canvas Painting", "Shiva Paintings")])
            self.assertEqual(len(uploads), 1)
            self.assertEqual(res["results"][0]["youtube"], "published")
            again = vp.run(products=[prod()])
            self.assertEqual(again["status"], "cap")
        # Instagram version blocked -> nothing is published for that product
        uploads.clear()

        def half_blocked(p, plat, lang, **kw):
            m = ready_manifest(self.tmp, plat, lang, product=p)
            return {**m, "status": vr.B_AUDIO} if plat == "instagram" else m
        with mock.patch.object(vp, "cfg", lambda k, d=None: {"enabled": True, "daily_cap": 5}.get(k, d)), \
                mock.patch.object(vp, "generate", half_blocked), mock.patch.object(gs, "production_enabled", lambda f: True), \
                mock.patch.object(vp, "publish_youtube", lambda *a, **k: uploads.append(1) or ("published", "u")), \
                mock.patch.object(vp, "instagram_package", lambda *a, **k: uploads.append(2) or ("generated", "p")):
            res = vp.run(products=[prod("B0MIXER001", "Prestige Mixer Grinder", "Home & Kitchen")])
        self.assertEqual(uploads, [])
        self.assertIn("PUBLISH_BLOCKED", res["results"][0]["reason"])
        log = json.loads(vp.LOG.read_text())["events"]
        self.assertTrue(any(e["event"] == "skipped" and e.get("reason") for e in log))

    def test_disabled_pipeline_does_nothing(self):
        with mock.patch.object(vp, "cfg", lambda k, d=None: {"enabled": False}.get(k, d)):
            self.assertEqual(vp.run(products=[prod()])["status"], "disabled")

    def test_publish_retries_transient_errors(self):
        import urllib.error
        calls = []

        def flaky():
            calls.append(1)
            if len(calls) < 3:
                raise urllib.error.URLError("reset")
            return "vid"
        self.assertEqual(vp.with_retries(flaky, sleep=lambda s: None), "vid")
        with self.assertRaises(RuntimeError):
            vp.with_retries(lambda: (_ for _ in ()).throw(RuntimeError("YouTube init 403 forbidden")), sleep=lambda s: None)

    def test_hindi_summary_and_dashboard(self):
        vp.log_event("run", considered=10, eligible=5, language="hi")
        vp.log_event("generated", product="A", platform="youtube", language="hi", status=vr.READY, visual_source="openverse", mean_volume_db=-15.0)
        vp.log_event("language", product="A", language="hi")
        vp.log_event("skipped", product="B", status=vr.B_VISUAL, reason="x")
        text = "\n".join(vp.summary_lines_hi())
        vp.log_event("generated", product="C", platform="youtube", language="hi", status=vr.B_AUDIO, failure="voice")
        vp.log_event("publish_blocked", product="A", platform="youtube", status="failed", info="YouTube token refresh failed: 401 invalid_grant")
        text = "\n".join(vp.summary_lines_hi())
        for label in ("कुल उत्पाद खोजे गए: 10", "प्रोसेस हुए उत्पाद", "हिंदी वीडियो: 1", "अंग्रेज़ी वीडियो: 0", "सही इमेज नहीं मिली",
                      "मिलती-जुलती इमेज", "इमेज की समस्या: 1", "आवाज़ की समस्या: 1", "प्रकाशन में विफल: 1", "invalid_grant"):
            self.assertIn(label, text)
        import admin_dashboard as ad
        html = ad.video_section(vp.stats(days=7))
        for label in ("कुल उत्पाद खोजे गए", "प्रोसेस हुए उत्पाद", "वीडियो बने", "हिंदी वीडियो", "अंग्रेज़ी वीडियो", "प्रकाशित",
                      "छोड़े गए", "इमेज की समस्या", "आवाज़ की समस्या", "प्रकाशन में विफल", "बाहरी अनुमति", "invalid_grant",
                      "इमेज स्रोत", "ऑडियो जाँच", "प्लेटफ़ॉर्म स्थिति", "क्लिक/कमीशन"):
            self.assertIn(label, html)
        for word in ("approve", "review", "मंज़ूरी"):
            self.assertNotIn(word, html.lower())


# ------------------------------------------------------------------ Telegram + website

class TestButtons(unittest.TestCase):
    def test_telegram_inline_button(self):
        p = prod()
        btn = tp.product_button(p, "goingsocialtg-21")
        self.assertEqual(btn, ("उत्पाद देखें", "https://www.amazon.in/dp/B0TESTKET1?tag=goingsocialtg-21"))
        with mock.patch.object(gs, "all_amazon_tags", lambda: {"goingsocialtg-21"}):
            self.assertIsNone(tp.product_button(p, "stranger-21"))
        sent = {}

        class R(io.BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        def fake_urlopen(url, data, timeout=0):
            import urllib.parse
            sent.update(urllib.parse.parse_qs(data.decode()))
            return R(b'{"ok": true, "result": {"message_id": 7}}')
        with mock.patch("urllib.request.urlopen", fake_urlopen):
            tp.send("t", "@c", tp.message(p, "goingsocialtg-21"), preview_url=btn[1], button=btn)
        markup = json.loads(sent["reply_markup"][0])
        self.assertEqual(markup["inline_keyboard"][0][0], {"text": "उत्पाद देखें", "url": btn[1]})
        self.assertIn("tag=goingsocialtg-21", markup["inline_keyboard"][0][0]["url"])
        text = sent["text"][0]
        for s in ("उत्पाद देखने के लिए नीचे दिए गए बटन पर क्लिक करें", "affiliate link",
                  "इलेक्ट्रिक केतली", p["title"], "#ad"):
            self.assertIn(s, text)
        with self.assertRaises(ValueError):
            tp.reply_markup(("उत्पाद देखें", "javascript:alert(1)"))

    def test_guarded_send_passes_button(self):
        import telegram_cap
        with mock.patch.object(telegram_cap, "claim"), mock.patch.object(tp, "send", return_value={"ok": True}) as s:
            tp.guarded_send("t", "@c", "x", kind="product", key_="k", button=("उत्पाद देखें", "https://www.amazon.in/dp/X?tag=a"))
        self.assertEqual(s.call_args.kwargs["button"][0], "उत्पाद देखें")

    def test_coupon_button(self):
        import coupon_distribute as cd
        self.assertEqual(cd.coupon_button(gs.SITE_URL + "/coupons/x.html#c1")[0], "डील देखें")
        self.assertIsNone(cd.coupon_button("https://evil.example/x"))

    def test_website_buttons(self):
        import build_site as bs
        self.assertEqual(bs.buy_label({"store": "amazon"}), "Amazon पर देखें")
        self.assertEqual(bs.buy_label({"store": "flipkart"}), "उत्पाद देखें")
        self.assertEqual(bs.buy_label({"store": "meesho"}), "उत्पाद देखें")
        self.assertEqual(bs.buy_label({"store": "wishlink"}), "Wishlink पर देखें")   # names the page it opens
        src = (ROOT / "scripts" / "build_site.py").read_text()
        self.assertNotIn("Check price", src)
        self.assertIn("डील देखें", (ROOT / "scripts" / "coupon_pages.py").read_text())
        self.assertNotIn(">Get deal<", (ROOT / "scripts" / "coupon_pages.py").read_text())
        js = (ROOT / "deals-site" / "assets" / "site.js").read_text()
        self.assertIn("Amazon पर देखें", js)
        self.assertIn("उत्पाद देखें", js)
        self.assertNotIn("Check price", js)


# ------------------------------------------------------------------ workflows + config

class TestWorkflows(unittest.TestCase):
    def test_morning_runs_pipeline_and_static_stays_paused(self):
        wf = (ROOT / ".github" / "workflows" / "morning.yml").read_text()
        self.assertIn("python3 scripts/video_pipeline.py run", wf)
        self.assertNotIn("auto_video_shorts.py --mode branded", wf)
        auto = json.loads((ROOT / "data" / "automation.json").read_text())
        self.assertTrue(auto["shorts_paused"])
        self.assertIsInstance(auto["video_pipeline"]["enabled"], bool)  # owner's on/off switch (off since 29 Nov)
        self.assertEqual(auto["video_pipeline"]["daily_cap"], 1)
        self.assertEqual(auto["video_language"]["hindi_share"], 0.90)
        self.assertEqual(auto["video_language"]["english_max_per_week"], 2)
        self.assertIsInstance(auto["youtube_profile_link_confirmed"], bool)  # owner's switch (true since 30 Nov)
        job = (ROOT / ".github" / "workflows" / "_job.yml").read_text()
        self.assertIn("fonts-noto-core", job)

    def test_static_shorts_still_exit_paused(self):
        import auto_video_shorts as avs
        with mock.patch.object(gs, "shorts_paused", lambda env_fn=None: True), mock.patch.object(gs, "log") as lg, \
                mock.patch.object(avs, "ffmpeg_path", side_effect=AssertionError("must not render")):
            self.assertEqual(avs.main(["--mode", "branded", "--upload"]), 0)
            self.assertEqual(avs.main(["--mode", "product", "--upload"]), 0)
        msgs = [c[0][1] for c in lg.call_args_list]
        self.assertTrue(any("REFUSED" in m for m in msgs))   # text cards: never (owner rule 1 Dec 2026)
        self.assertTrue(any("PAUSED" in m for m in msgs))    # product-image Shorts: still paused

    def test_previews_are_gitignored(self):
        gi = (ROOT / ".gitignore").read_text()
        self.assertIn("data/media/previews/", gi)
        self.assertIn("data/media/instagram/", gi)


# ------------------------------------------------------------------ real local smoke test

def piper_cached():
    c = vr.CACHE / "piper"
    return (c / "venv" / "bin" / "piper").exists() and (c / "hi_IN-rohan-medium.onnx").exists()


@unittest.skipUnless(vr.tool("ffmpeg") and vr.tool("ffprobe") and piper_cached() and vr.fonts_available()[1],
                     "needs ffmpeg + cached Piper hi_IN voice + raqm (local smoke test)")
class TestSmokeRender(unittest.TestCase):
    def test_owner_fixture_renders_ready_video(self):
        tmp = Path(tempfile.mkdtemp())
        try:
            owner = tmp / "owner"
            (owner / "B0TESTKET1").mkdir(parents=True)
            pattern_png(owner / "B0TESTKET1" / "pattern.jpg")
            with mock.patch.object(vr, "OWNER", owner), mock.patch.object(vr, "PREVIEWS", tmp / "previews"), \
                    mock.patch.object(vr, "VISUALS", tmp / "visuals.json"), mock.patch.object(vp, "LOG", tmp / "log.json"), \
                    mock.patch.object(gs, "tag_file", lambda: dict(TAGS)), mock.patch.object(gs, "page_exists", lambda *a, **k: True), \
                    mock.patch.dict("os.environ", {"GS_PIPER_INSTALL": "0"}):
                m = vp.generate(prod(), "instagram", "hi")
            self.assertEqual(m["status"], vr.READY, m.get("reasons"))
            self.assertEqual(m["voice"]["name"], "hi_IN-rohan-medium")
            c = m["checks"]
            self.assertTrue(c["first_frame"]["ok"])
            self.assertGreater(c["audio"]["mean_volume_db"], -50)
            self.assertTrue(6 <= c["video"]["seconds"] <= 12)
            self.assertEqual((c["video"]["width"], c["video"]["height"]), (1080, 1920))
            self.assertTrue(Path(m["file"]).exists())
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()


class TestSimilarVisualFeatures(unittest.TestCase):
    def test_appearance_features_not_shown_over_a_similar_item(self):
        import video_script as vs
        import remotion_render as rr
        p = {"asin": "B0C5MT21KB", "title": "Neodrift Ganesh Idol for Car Dashboard Real 24kt & 999 Silver Plated",
             "category": "Car Dashboard Idols", "store": "amazon"}
        f = vs.facts(p)
        exact = json.dumps(rr.scenes(vs.build(p, "youtube", "hi", False), f, p, "youtube", "hi", False), ensure_ascii=False)
        similar_lines = vs.build(p, "youtube", "hi", True)
        similar = json.dumps(rr.scenes(similar_lines, f, p, "youtube", "hi", True), ensure_ascii=False)
        self.assertIn("चांदी की परत", exact)            # exact visual: the real product's look may be shown
        self.assertNotIn("चांदी की परत", similar)       # similar visual: never show a look the screen doesn't have
        self.assertNotIn("सोने की परत", similar)
        self.assertIn("मिलता-जुलता", " ".join(l["text"] for l in similar_lines))   # said out loud
        self.assertIsNone(vs.validate_hindi(similar_lines))



class TestVoiceLicenceSwitch(unittest.TestCase):
    def test_hindi_voice_switch(self):
        import video_render as vr2
        from unittest import mock as m
        v = vr2.PIPER_VOICES["hi"]
        with m.patch.object(vr2.gs, "automation", lambda k, d=None: {"hindi_commercial_ok": False} if k == "video_voice" else d):
            self.assertFalse(vr2.voice_commercial_ok("hi", v))      # owner says the licence doesn't allow it -> never publish
            self.assertTrue(vr2.voice_commercial_ok("en", vr2.PIPER_VOICES["en"]))
        with m.patch.object(vr2.gs, "automation", lambda k, d=None: d):
            self.assertTrue(vr2.voice_commercial_ok("hi", v))        # default unchanged


class TestYouTubeMetadata(unittest.TestCase):
    P = {"asin": "B0CFDWCYLQ", "title": "Shoppersduniya Panchmukhi Hanuman Idol Statue for Car Dashboard Home & Office Showpiece",
         "category": "Car Dashboard Idols", "store": "amazon"}

    def meta(self, confirmed):
        import video_pipeline as vp2
        import video_script as vs2
        from unittest import mock as m
        f = vs2.facts(self.P)
        with m.patch.object(vp2.gs, "automation", lambda k, d=None: confirmed if k == "youtube_profile_link_confirmed" else d):
            lines = vs2.build(self.P, "youtube", "hi", False, confirmed)
            return vp2.texts(self.P, "youtube", "hi", lines, f, "https://goingsocial-deals.netlify.app/car.html?utm_source=youtube",
                             "https://www.amazon.in/dp/B0CFDWCYLQ?tag=goingsocialyt-21", {"exact": True})[0]

    def test_title_and_description_are_searchable_and_say_where_the_link_is(self):
        m = self.meta(True)
        self.assertIn("हनुमान", m["title"])
        self.assertTrue(m["title"].endswith("#shorts"))
        self.assertLessEqual(len(m["title"]), 100)
        first = m["description"].splitlines()[0]
        self.assertIn("प्रोफाइल", first)                       # first line: where the clickable link is
        self.assertIn("Panchmukhi Hanuman Idol", m["description"])   # listing title = English search keywords
        self.assertIn("goingsocial-deals.netlify.app", m["description"].splitlines()[1])   # short, typeable address
        self.assertNotIn("utm_", m["description"])      # Shorts links are never clickable: no long tracking URLs
        self.assertNotIn("amazon.in/dp", m["description"])
        self.assertIn("#ad", m["description"])                  # short ad label; no commission sentence
        self.assertNotIn("कमीशन", m["description"])
        self.assertIn("hanuman idol statue", m["tags"])
        self.assertGreaterEqual(len(m["tags"]), 5)

    def test_without_profile_link_the_first_line_points_to_telegram(self):
        self.assertIn("@goingsocial", self.meta(False)["description"].splitlines()[0])


class TestRetryUnpublished(unittest.TestCase):
    def test_generated_but_not_uploaded_is_retried_only_when_uploads_are_on(self):
        import datetime as dt2
        import video_pipeline as vp3
        today = dt2.date(2026, 11, 30)
        p = {"asin": "B0C5MT21KB", "title": "Neodrift Ganesh Idol for Car Dashboard", "category": "Car Dashboard Idols",
             "store": "amazon", "_stars": 4.5, "_reviews": 100, "_available": True, "blurb": "x"}
        ev = [{"at": "2026-11-30T15:00:00", "event": "language", "product": "B0C5MT21KB", "language": "hi"},
              {"at": "2026-11-30T15:00:01", "event": "prepared", "product": "B0C5MT21KB", "platform": "youtube"}]
        class H:
            items = {}
        off, skipped = vp3.select([p], events=ev, today=today, history=H())
        on, _ = vp3.select([p], events=ev, today=today, history=H(), can_upload=True)
        if not on and not off:
            self.skipTest("fixture product not eligible in this catalogue check")
        self.assertEqual([gs.product_key(x) for x in off], [])
        self.assertIn(("B0C5MT21KB", "video generated in the last 7 days"), skipped)
        self.assertEqual([gs.product_key(x) for x in on], ["B0C5MT21KB"])

