"""Backup scheduler stays in sync with the GitHub workflow crons; token sync never leaks the value. No network."""
import json
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import netlify_env  # noqa: E402


def cron_slots():
    out = set()
    for wf in (ROOT / ".github" / "workflows").glob("*.yml"):
        for cron in re.findall(r'cron:\s*"([^"]+)"', wf.read_text()):
            minute, hours = cron.split()[:2]
            for h in hours.split(","):
                out.add((wf.name, f"{int(h):02d}:{int(minute):02d}"))
    return out


class TestScheduleParity(unittest.TestCase):
    def test_function_slots_equal_workflow_crons(self):
        js = (ROOT / "netlify" / "functions" / "dispatch.mjs").read_text()
        slots = set(re.findall(r'\["([a-z-]+\.yml)",\s*"(\d\d:\d\d)"\]', js))
        self.assertEqual(slots, cron_slots())


class TestNetlifyEnvSync(unittest.TestCase):
    def test_sync_puts_value_to_functions_scope_and_never_returns_it(self):
        sent = []

        class Resp:
            def __init__(self, status, body):
                self.status, self.body = status, body

            def read(self):
                return json.dumps(self.body).encode()

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        def opener(req, timeout=None):
            sent.append((req.get_method(), req.full_url, req.data))
            if req.full_url.endswith("/sites/site123"):
                return Resp(200, {"account_id": "acc9"})
            return Resp(200, {})

        env = {"NETLIFY_AUTH_TOKEN": "nf", "NETLIFY_SITE_ID": "site123", "GH_DISPATCH_TOKEN": "github_pat_SECRET"}.get
        out = netlify_env.sync(opener=opener, env=lambda k, d="": env(k, d) or d)
        self.assertEqual(out, {"GH_DISPATCH_TOKEN": "set"})
        self.assertNotIn("SECRET", json.dumps(out))
        method, url, data = sent[-1]
        self.assertEqual(method, "PUT")
        self.assertIn("/accounts/acc9/env/GH_DISPATCH_TOKEN?site_id=site123", url)
        self.assertNotIn("scopes", json.loads(data))  # free plan: scoped env vars are refused (403)
        self.assertEqual(json.loads(data)["values"][0]["context"], "all")

    def test_missing_token_is_reported_not_sent(self):
        env = {"NETLIFY_AUTH_TOKEN": "nf", "NETLIFY_SITE_ID": "s"}.get
        calls = []

        class R:
            status = 200

            def read(self):
                return b'{"account_id": "a"}'

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        out = netlify_env.sync(opener=lambda req, timeout=None: calls.append(req) or R(),
                               env=lambda k, d="": env(k, d) or d)
        self.assertEqual(out, {"GH_DISPATCH_TOKEN": "not in .env"})
        self.assertEqual(len(calls), 1)  # only the site lookup


if __name__ == "__main__":
    unittest.main()
