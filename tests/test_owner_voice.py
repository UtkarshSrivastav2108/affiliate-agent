"""Owner's voice is only ever stored and shipped encrypted (public repo)."""
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import owner_voice as ov  # noqa: E402


@unittest.skipUnless(shutil.which("node"), "needs node for the AES helpers")
class OwnerVoice(unittest.TestCase):
    def test_pack_roundtrip_and_wrong_key(self):
        env = {"OWNER_VOICE_KEY": "test-key-123456789"}.get
        with tempfile.TemporaryDirectory() as td:
            f = Path(td) / "a.wav"
            f.write_bytes(b"RIFF....WAVEfake-audio")
            blob = ov.encrypt_files([f], env=lambda k, d="": env(k) or d)
            self.assertNotIn("fake-audio", json.dumps(blob))
            self.assertEqual(ov.decrypt_files(blob, env=lambda k, d="": env(k) or d), {"a.wav": f.read_bytes()})
            with self.assertRaises(Exception):
                ov.decrypt_files(blob, env=lambda k, d="": "another-key-12345" if k == "OWNER_VOICE_KEY" else d)

    def test_sealed_file_is_not_plain_audio(self):
        if ov.SEALED.exists():
            text = ov.SEALED.read_text()
            self.assertNotIn("RIFF", text)
            self.assertEqual(set(json.loads(text)) >= {"salt", "iv", "data"}, True)

    def test_no_key_means_no_voice(self):
        self.assertIsNone(ov.open_ref(env=lambda k, d="": ""))


if __name__ == "__main__":
    unittest.main()
