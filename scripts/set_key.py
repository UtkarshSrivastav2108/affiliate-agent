#!/usr/bin/env python3
"""Add or replace one credential safely: hidden prompt -> .env -> encrypted GitHub secret (DOTENV).
The value is never printed, logged or committed. Never paste keys into chat.

  python3 scripts/set_key.py CUELINKS_API_KEY
  python3 scripts/set_key.py ADMITAD_CLIENT_ID
  python3 scripts/set_key.py ADMITAD_CLIENT_SECRET
  python3 scripts/set_key.py VCOMMISSION_API_KEY
  python3 scripts/set_key.py AMAZON_TAG_TELEGRAM        (tracking IDs are not secret, but stored the same way)
"""
import getpass
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ENV = ROOT / ".env"
NAME_RE = re.compile(r"^[A-Z][A-Z0-9_]{2,60}$")


def set_env(name, value, path=ENV):
    lines = path.read_text().splitlines() if path.exists() else []
    lines = [l for l in lines if not l.startswith(name + "=")] + [f"{name}={value}"]
    path.write_text("\n".join(lines) + "\n")
    path.chmod(0o600)


def main(argv=None):
    argv = argv if argv is not None else sys.argv[1:]
    if len(argv) != 1 or not NAME_RE.match(argv[0]):
        print(__doc__)
        return 2
    name = argv[0]
    value = getpass.getpass(f"Paste {name} (input hidden), then Enter: ").strip()
    if not value or "\n" in value or len(value) > 4000:
        print("Nothing saved (empty or invalid value).")
        return 1
    set_env(name, value)
    print(f"Saved {name} to .env ({len(value)} characters; value not shown).")
    r = subprocess.run(["bash", "scripts/cutover.sh", "secrets"], cwd=ROOT, capture_output=True, text=True)
    print("Cloud secret updated." if r.returncode == 0 and "DOTENV secret updated" in r.stdout
          else "Could not update the GitHub secret now; run: bash scripts/cutover.sh secrets")
    return 0


if __name__ == "__main__":
    sys.exit(main())
