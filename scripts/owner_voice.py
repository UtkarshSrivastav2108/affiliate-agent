#!/usr/bin/env python3
"""The owner's own voice for the Shorts (owner, 2 Dec 2026: "AI आवाज़ नहीं, मेरी आवाज़ use करो").

A ~20 s reference clip of the owner speaking Hindi (cut from his own Wispr Flow dictations, cleaned and levelled) is
the voice prompt for Chatterbox Multilingual (MIT licence), which then speaks any script line in that voice.
The repo is PUBLIC, so the clip is only ever stored encrypted: data/secure/owner-voice.enc (AES-256-GCM, PBKDF2-SHA256
310k, the private-bundle scheme; key = ADMIN_DASH_PASSWORD with a "voice:" prefix, see _key()). Plain copies
live only in data/private/ (git-ignored) during a run. Generated samples leave the cloud encrypted the same way.

  python3 scripts/owner_voice.py seal <ref.wav>                 # owner's machine: write data/secure/owner-voice.enc
  python3 scripts/owner_voice.py open [out.wav]                 # cloud: decrypt to data/private/owner-voice.wav
  python3 scripts/owner_voice.py pack <out.enc> <files...>      # encrypt files (e.g. voice samples) into one blob
  python3 scripts/owner_voice.py unpack <in.enc> <out_dir>      # owner's machine: decrypt such a blob
"""
import base64
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gs_common as gs  # noqa: E402
import private_store as ps  # noqa: E402

SEALED = gs.DATA / "secure" / "owner-voice.enc"
PLAIN = gs.DATA / "private" / "owner-voice.wav"


def _key(env=gs.env):
    """Sealed with ADMIN_DASH_PASSWORD (2 Dec 2026); OWNER_VOICE_KEY overrides, PRIVATE_DATA_KEY is the last resort."""
    for name in ("OWNER_VOICE_KEY", "ADMIN_DASH_PASSWORD", "PRIVATE_DATA_KEY"):
        k = (env(name) or "").strip()
        if len(k) >= 12:
            return k
    return ""


def _secret(env=gs.env):
    k = _key(env)
    if not k:
        raise SystemExit("no PRIVATE_DATA_KEY / ADMIN_DASH_PASSWORD: the owner's voice stays unavailable")
    return "voice:" + k


def encrypt_files(paths, env=gs.env):
    payload = {Path(p).name: base64.b64encode(Path(p).read_bytes()).decode() for p in paths}
    return json.loads(ps._node("encrypt_page.mjs", {"plaintext": json.dumps(payload), "secret": _secret(env)}))


def decrypt_files(blob, env=gs.env):
    files = json.loads(ps._node("decrypt_blob.mjs", {"blob": blob, "secret": _secret(env)}))
    return {name: base64.b64decode(data) for name, data in files.items()}


def seal(ref_wav, env=gs.env):
    blob = encrypt_files([ref_wav], env)
    blob["name"] = "owner-voice.wav"
    SEALED.parent.mkdir(parents=True, exist_ok=True)
    SEALED.write_text(json.dumps(blob) + "\n")
    return SEALED


def open_ref(out=PLAIN, env=gs.env):
    """Decrypted reference path, or None when there is no sealed voice or no key (callers fall back to Piper)."""
    if not SEALED.exists() or not _key(env):
        return None
    try:
        files = decrypt_files(json.loads(SEALED.read_text()), env)
    except Exception:  # noqa: BLE001 - wrong key: no owner voice
        return None
    data = next(iter(files.values()), None)
    if not data:
        return None
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(data)
    return out


def main(argv=None):
    a = argv if argv is not None else sys.argv[1:]
    if not a:
        print(__doc__)
        return 2
    if a[0] == "seal":
        print(seal(a[1]))
    elif a[0] == "open":
        p = open_ref(a[1] if len(a) > 1 else PLAIN)
        print(p or "no owner voice available")
        return 0 if p else 1
    elif a[0] == "pack":
        Path(a[1]).write_text(json.dumps(encrypt_files(a[2:])))
        print(a[1])
    elif a[0] == "unpack":
        out = Path(a[2])
        out.mkdir(parents=True, exist_ok=True)
        for name, data in decrypt_files(json.loads(Path(a[1]).read_text())).items():
            (out / name).write_bytes(data)
            print(out / name)
    return 0


if __name__ == "__main__":
    sys.exit(main())
