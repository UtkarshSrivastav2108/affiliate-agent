#!/usr/bin/env python3
"""Private business data (Amazon Associates imports, earnings log, imported conversions, revenue reports).

- Plain files live in data/private/ (git-ignored: the repo is public).
- So the cloud jobs (which start from a fresh checkout) can still build the encrypted owner dashboard, an
  ENCRYPTED bundle data/secure/private-bundle.enc is committed (AES-256-GCM, PBKDF2-SHA256 310k, same scheme as
  the admin dashboard; key = PRIVATE_DATA_KEY, falling back to ADMIN_DASH_PASSWORD). Without the key it is noise.
- restore(): bundle -> data/private/ when the plain files are missing (start of a cloud run).
- sync():    data/private/ -> bundle (end of a run / after imports).
No key configured: plain files only (nothing written to the repo).
"""
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gs_common as gs  # noqa: E402

FILES = ("associates.json", "earnings-log.csv", "conversions.json", "amazon-channels.json")


def private_dir():
    return gs.DATA / "private"


def bundle_path():
    return gs.DATA / "secure" / "private-bundle.enc"


def key(env=gs.env):
    k = env("PRIVATE_DATA_KEY") or env("ADMIN_DASH_PASSWORD")
    return k if k and len(k) >= 12 else ""


def _node(script, payload):
    node = gs.tool_path("node") or "node"
    r = subprocess.run([node, str(gs.ROOT / "scripts" / script)], input=json.dumps(payload), capture_output=True,
                       text=True, timeout=120)
    if r.returncode != 0:
        raise RuntimeError(f"{script} failed: {r.stderr[-160:]}")
    return r.stdout


def sync(env=gs.env):
    k = key(env)
    if not k:
        return "private bundle: no key (plain files only)"
    files = {n: (private_dir() / n).read_text() for n in FILES if (private_dir() / n).exists()}
    if not files:
        return "private bundle: nothing to store"
    blob = json.loads(_node("encrypt_page.mjs", {"plaintext": json.dumps(files), "secret": "data:" + k}))
    bundle_path().parent.mkdir(parents=True, exist_ok=True)
    bundle_path().write_text(json.dumps(blob) + "\n")
    return f"private bundle: {len(files)} file(s) encrypted"


def restore(env=gs.env, overwrite=False):
    k = key(env)
    if not k or not bundle_path().exists():
        return "private bundle: nothing to restore"
    try:
        files = json.loads(_node("decrypt_blob.mjs", {"blob": json.loads(bundle_path().read_text()), "secret": "data:" + k}))
    except Exception as e:  # noqa: BLE001 - wrong/changed key: keep going without private data
        return f"private bundle: could not decrypt ({str(e)[:80]})"
    private_dir().mkdir(parents=True, exist_ok=True)
    n = 0
    for name, text in files.items():
        p = private_dir() / name
        if name in FILES and (overwrite or not p.exists()):
            p.write_text(text)
            n += 1
    return f"private bundle: {n} file(s) restored"


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "sync"
    print(restore() if cmd == "restore" else sync())
