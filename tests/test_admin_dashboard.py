"""Private admin dashboard: config rules, encrypted page (decrypts only with the right login, via WebCrypto),
old copies removed, private folder git-ignored and skipped by site checks."""
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import admin_dashboard as ad  # noqa: E402
import gs_common as gs  # noqa: E402

DECRYPT = r"""
const [blobArg, secret] = process.argv.slice(-2); const B = JSON.parse(blobArg);
const b64 = s => Uint8Array.from(Buffer.from(s, 'base64'));
const s = globalThis.crypto.subtle;
const base = await s.importKey('raw', new TextEncoder().encode(secret), 'PBKDF2', false, ['deriveKey']);
const key = await s.deriveKey({name:'PBKDF2', salt:b64(B.salt), iterations:B.iter, hash:'SHA-256'}, base, {name:'AES-GCM', length:256}, false, ['decrypt']);
try { const pt = await s.decrypt({name:'AES-GCM', iv:b64(B.iv)}, key, b64(B.data)); console.log('OK:' + new TextDecoder().decode(pt)); }
catch (e) { console.log('FAIL'); }
"""


def env(vals):
    return lambda k, d="": vals.get(k, d)


@unittest.skipUnless(gs.tool_path("node"), "node not installed")
class TestAdminDashboard(unittest.TestCase):
    def test_config_requires_path_user_and_strong_password(self):
        self.assertIsNone(ad.config(env({})))
        self.assertIsNone(ad.config(env({"ADMIN_DASH_PATH": "short", "ADMIN_DASH_USER": "me", "ADMIN_DASH_PASSWORD": "x" * 20})))
        self.assertIsNone(ad.config(env({"ADMIN_DASH_PATH": "a1b2c3d4e5f6g7", "ADMIN_DASH_USER": "me", "ADMIN_DASH_PASSWORD": "short"})))
        self.assertIsNotNone(ad.config(env({"ADMIN_DASH_PATH": "a1b2c3d4e5f6g7", "ADMIN_DASH_USER": "me", "ADMIN_DASH_PASSWORD": "x" * 12})))

    def test_encrypted_page_opens_only_with_the_right_login(self):
        blob = ad.encrypt("<h1>secret revenue ₹1,234</h1>", "owner:correct horse battery")
        self.assertNotIn("secret revenue", json.dumps(blob))
        run = lambda secret: subprocess.run([gs.tool_path("node"), "--input-type=module", "-e", DECRYPT, json.dumps(blob), secret],
                                            capture_output=True, text=True, timeout=120).stdout.strip()
        self.assertEqual(run("owner:correct horse battery"), "OK:<h1>secret revenue ₹1,234</h1>")
        self.assertEqual(run("owner:wrong password!!"), "FAIL")
        self.assertEqual(run("intruder:correct horse battery"), "FAIL")

    def test_write_and_remove(self):
        site = Path(tempfile.mkdtemp())
        try:
            vals = {"ADMIN_DASH_PATH": "a1b2c3d4e5f6g7", "ADMIN_DASH_USER": "me", "ADMIN_DASH_PASSWORD": "a-long-pass-123"}
            with mock.patch.object(ad, "gather", lambda today=None: {"md": "x", "live": [], "db": {"networks": [], "campaigns": []},
                                                                      "notes": [], "refresh": "", "today": "2026-12-01"}):
                ad.write(site, env(vals))
                page = (site / "zz-a1b2c3d4e5f6g7" / "index.html").read_text()
                self.assertIn('content="noindex,nofollow,noarchive"', page)
                self.assertIn('type="password"', page)
                self.assertNotIn("Going Social Deals — admin", page)       # only ciphertext in the file
                ad.write(site, env({}))                                     # switched off -> removed
                self.assertFalse((site / "zz-a1b2c3d4e5f6g7").exists())
        finally:
            shutil.rmtree(site, ignore_errors=True)

    def test_private_folder_is_gitignored(self):
        self.assertIn("deals-site/zz-*/", (ROOT / ".gitignore").read_text())
