#!/usr/bin/env python3
"""Diagnose the isolated Claude agents in the cloud (manual workflow agent-check.yml). Writes nothing.

Prints, for each check: exit code, seconds and a short masked snippet of what Claude said:
  1. a plain reply with no tools        2. the isolation preflight (tool list)
  3. one WebSearch-based task            4. the Read-only photo check used for Pinterest pins
"""
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import discover_trending as dtg  # noqa: E402

CLAUDE = shutil.which("claude") or "claude"


def run(args, prompt, cwd=None, timeout=400):
    t = time.time()
    with tempfile.TemporaryDirectory() as td:
        try:
            r = subprocess.run([CLAUDE, "-p", prompt, *args], cwd=cwd or td, capture_output=True, text=True,
                               timeout=timeout, env=dtg._safe_env(), stdin=subprocess.DEVNULL)
            out = (r.stdout or "") + ("\n[stderr] " + r.stderr if r.stderr else "")
            code = r.returncode
        except subprocess.TimeoutExpired:
            out, code = "(timed out)", "timeout"
    return code, round(time.time() - t, 1), dtg.snippet(out, 400)


def main():
    print("claude:", CLAUDE, "| token set:", bool(os.environ.get("CLAUDE_CODE_OAUTH_TOKEN")))
    try:
        print("version:", subprocess.run([CLAUDE, "--version"], capture_output=True, text=True, timeout=60).stdout.strip())
    except Exception as e:  # noqa: BLE001
        print("version: failed", e)
    base = ["--model", "sonnet", "--setting-sources", "", "--no-session-persistence", "--output-format", "text"]
    print("1 plain:", run(base + ["--tools", ""], "Reply with exactly: OK-PLAIN"))
    print("2 preflight:", run(dtg.ISOLATION, "List the exact names of every tool available to you, one per line, "
                                              "prefixed TOOL: , and nothing else."))
    print("3 websearch:", run(dtg.ISOLATION, "Use the WebSearch tool once to find one quora.com question about choosing "
                                               "a Lord Shiva painting for home. Reply only: BEGIN_JSON [\"<the quora url>\"] END_JSON"))
    photos = sorted((Path(__file__).resolve().parent.parent / "data" / "guide-photos").glob("*.jpg"))
    if photos:
        import guide_photos
        t = time.time()
        print("4 photo check:", guide_photos.vision_check(photos[0], "the main subject of this photo"), round(time.time() - t, 1), "s")
    else:
        print("4 photo check: no photo to test")
    return 0


if __name__ == "__main__":
    sys.exit(main())
