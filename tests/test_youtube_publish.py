"""YouTube Shorts publishing guards: validation, channel verification, read-back, duplicates, block file.
No network: every YouTube/ffprobe call is mocked."""
import io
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
import auto_video_shorts as v  # noqa: E402

TAG = "formlessrealm-21"


def prod(asin):
    return {"asin": asin, "title": f"Brass Diya {asin}", "category": "Home Decor", "blurb": "x", "store": "amazon",
            "_stars": 4.3, "_available": True, "image_url": "https://x/y.jpg", "image_source": "pa-api",
            "price_inr": 499, "price_source": "pa-api"}


class Resp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def opener_returning(payload):
    return lambda req, timeout=None: Resp(json.dumps(payload).encode())


class TestChecks(unittest.TestCase):
    def test_meta_requires_shorts_disclosure_and_our_link(self):
        p = prod("B0META0001")
        with mock.patch.object(gs, "env", lambda k, d="": {"AMAZON_TRACKING_ID": TAG}.get(k, d)):
            meta = v.metadata(p, branded=True)
        self.assertIsNone(v.validate_meta(meta))
        self.assertIn("disclosure", v.validate_meta({**meta, "description": "no disclosure"}))
        self.assertIn("#shorts", v.validate_meta({**meta, "title": "Brass Diya"}))
        self.assertIn("our site", v.validate_meta({**meta, "link": "https://amazon.in/dp/x"}))

    def test_video_probe(self):
        tmp = Path(tempfile.mkdtemp())
        try:
            f = tmp / "a.mp4"
            f.write_bytes(b"x" * 60_000)
            ok = {"streams": [{"codec_type": "video", "width": 1080, "height": 1920}, {"codec_type": "audio"}],
                  "format": {"duration": "15.0"}}
            run = lambda info: (lambda *a, **k: mock.Mock(returncode=0, stdout=json.dumps(info)))
            self.assertIsNone(v.validate_video(f, run=run(ok)))
            self.assertIn("vertical", v.validate_video(f, run=run({**ok, "streams": [{"codec_type": "video", "width": 1920, "height": 1080}, {"codec_type": "audio"}]})))
            self.assertIn("audio", v.validate_video(f, run=run({**ok, "streams": ok["streams"][:1]})))
            self.assertIn("duration", v.validate_video(f, run=run({**ok, "format": {"duration": "9"}})))
            self.assertIn("missing", v.validate_video(tmp / "none.mp4", run=run(ok)))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_channel_must_match_and_not_be_for_kids(self):
        ch = lambda cid, kids=False: {"items": [{"id": cid, "snippet": {"title": "Going Social Deals"}, "status": {"madeForKids": kids}}]}
        with mock.patch.object(gs, "env", lambda k, d="": {"YT_CHANNEL_ID": "UCgood"}.get(k, d)):
            self.assertEqual(v.verify_channel("t", opener=opener_returning(ch("UCgood")))[0], "UCgood")
            with self.assertRaisesRegex(RuntimeError, "is not YT_CHANNEL_ID"):
                v.verify_channel("t", opener=opener_returning(ch("UCother")))
            with self.assertRaisesRegex(RuntimeError, "made for kids"):
                v.verify_channel("t", opener=opener_returning(ch("UCgood", kids=True)))
        with mock.patch.object(gs, "env", lambda k, d="": d):
            with self.assertRaisesRegex(RuntimeError, "YT_CHANNEL_ID not set"):
                v.verify_channel("t", opener=opener_returning(ch("UCgood")))

    def test_read_back_states(self):
        st = lambda up, priv: {"items": [{"status": {"uploadStatus": up, "privacyStatus": priv}}]}
        self.assertEqual(v.confirm_upload("id", "t", "public", opener=opener_returning(st("uploaded", "public")))[0], "published")
        self.assertEqual(v.confirm_upload("id", "t", "public", opener=opener_returning(st("uploaded", "private")))[0], "locked_private")
        self.assertEqual(v.confirm_upload("id", "t", "private", opener=opener_returning(st("processed", "private")))[0], "published")
        self.assertEqual(v.confirm_upload("id", "t", "public", opener=opener_returning(st("rejected", "public")))[0], "failed")
        self.assertEqual(v.confirm_upload("id", "t", "public", opener=opener_returning({"items": []}))[0], "failed")


class TestMainFlow(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        (self.tmp / "products.json").write_text(json.dumps([prod("B0FLOW0001"), prod("B0FLOW0002")]))
        self.envs = {"AMAZON_TRACKING_ID": TAG, "YOUTUBE_UPLOAD": "1", "YT_PRIVACY": "public", "YT_CHANNEL_ID": "UCgood"}
        self.p = [mock.patch.object(gs, "DATA", self.tmp), mock.patch.object(v, "OUT", self.tmp / "videos"),
                  mock.patch.object(v, "BLOCK", self.tmp / "history" / "youtube-block.json"),
                  mock.patch.object(gs, "env", lambda k, d="": self.envs.get(k, d)),
                  mock.patch.object(v, "download_image", lambda u, dst: Path(dst).write_bytes(b"x")),
                  mock.patch.object(v, "ffmpeg_path", lambda: "/usr/bin/ffmpeg"),  # runners without ffmpeg too
                  mock.patch("subprocess.run", return_value=mock.Mock(returncode=0, stderr="")),
                  mock.patch.object(v, "make_overlay", lambda path, *a, **k: path),
                  mock.patch.object(v, "validate_video", lambda path: None),
                  mock.patch.object(v, "yt_access_token", lambda opener=None: "tok"),
                  mock.patch.object(v, "verify_channel", lambda t: ("UCgood", "Going Social Deals"))]
        for x in self.p:
            x.start()

    def tearDown(self):
        for x in self.p:
            x.stop()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def hist(self):
        return json.loads((self.tmp / "history" / "youtube.json").read_text())

    def test_publish_then_no_duplicate(self):
        with mock.patch.object(v, "yt_upload", return_value="VID1") as up, \
                mock.patch.object(v, "confirm_upload", return_value=("published", "public", "uploaded")):
            v.main(["--limit", "1", "--upload"])
            v.main(["--limit", "1", "--upload"])
        self.assertEqual(up.call_count, 2)
        rows = self.hist()
        self.assertEqual(sorted(r["video_id"] for r in rows.values()), ["VID1", "VID1"])  # two different products
        self.assertEqual(len({k.split("|")[0] for k in rows}), 2)
        r = next(iter(rows.values()))
        self.assertEqual((r["status"], r["privacy"], r["url"]), ("published", "public", "https://youtube.com/shorts/VID1"))
        with mock.patch.object(v, "yt_upload") as up2:
            v.main(["--limit", "1", "--upload"])  # both products done: nothing re-uploaded
        up2.assert_not_called()

    def test_locked_private_blocks_further_uploads(self):
        with mock.patch.object(v, "yt_upload", return_value="VIDL"), \
                mock.patch.object(v, "confirm_upload", return_value=("locked_private", "private", "uploaded")):
            v.main(["--limit", "2", "--upload"])
        self.assertTrue((self.tmp / "history" / "youtube-block.json").exists())
        self.assertEqual([r["status"] for r in self.hist().values()], ["locked_private"])
        with mock.patch.object(v, "yt_upload") as up:
            v.main(["--limit", "1", "--upload"])
        up.assert_not_called()

    def test_validation_or_channel_failure_means_no_upload(self):
        with mock.patch.object(v, "validate_video", lambda path: "no audio track"), mock.patch.object(v, "yt_upload") as up:
            v.main(["--limit", "1", "--upload"])
        up.assert_not_called()
        self.assertEqual(next(iter(self.hist().values()))["error"], "no audio track")

        def bad(t):
            raise RuntimeError("token channel UCx is not YT_CHANNEL_ID UCgood")
        with mock.patch.object(v, "verify_channel", bad), mock.patch.object(v, "yt_upload") as up:
            v.main(["--limit", "1", "--upload"])
        up.assert_not_called()

    def test_upload_error_recorded_without_secrets(self):
        with mock.patch.object(v, "yt_upload", side_effect=RuntimeError("YouTube init 403 quotaExceeded: quota")):
            v.main(["--limit", "1", "--upload"])
        r = next(iter(self.hist().values()))
        self.assertEqual((r["status"], r["stage"]), ("failed", "upload"))
        self.assertIn("quotaExceeded", r["error"])


if __name__ == "__main__":
    unittest.main()


class TestOwnerOverride(unittest.TestCase):
    """YT_CHANNEL_CHECK=owner-authorized accepts an upload-only token; insert-response status is used."""
    def test_override_accepts_unreadable_channel(self):
        class E(RuntimeError):
            pass
        def deny(*a, **k):
            raise RuntimeError("YouTube API 403 insufficientPermissions Request had insufficient authentication scopes.")
        with mock.patch.object(gs, "env", lambda k, d="": {"YT_CHANNEL_CHECK": "owner-authorized"}.get(k, d)), \
                mock.patch.object(v, "yt_get", deny):
            self.assertEqual(v.verify_channel("t")[0], "unverified")
        with mock.patch.object(gs, "env", lambda k, d="": d), mock.patch.object(v, "yt_get", deny):
            with self.assertRaises(RuntimeError):
                v.verify_channel("t")
