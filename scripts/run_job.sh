#!/bin/bash
# launchd wrapper: run one automation job with a lock (no overlapping runs) and timestamped logs.
# Usage: run_job.sh <job-name> <script.py> [args...]
# Secrets are read by the Python scripts from .env; nothing sensitive lives in plist files.
set -u
JOB="$1"; shift
ROOT="/Users/utkarshsrivastav/GoingSocial/affiliate-agent"
cd "$ROOT" || exit 1
export PATH="/opt/homebrew/bin:/usr/bin:/bin"
PY=/opt/homebrew/opt/python@3.14/libexec/bin/python3
mkdir -p logs
LOCK="$ROOT/data/.job-$JOB.lockdir"
if ! mkdir "$LOCK" 2>/dev/null; then
  # stale lock (older than 3 h) is cleared, otherwise skip this run
  if [ -n "$(find "$LOCK" -maxdepth 0 -mmin +180 2>/dev/null)" ]; then rm -rf "$LOCK"; mkdir "$LOCK"; else
    echo "$(date '+%F %T') [$JOB] previous run still active; skipping" >> "logs/job-$JOB.log"; exit 0; fi
fi
trap 'rm -rf "$LOCK"' EXIT
{
  echo "$(date '+%F %T') [$JOB] start: $*"
  "$PY" "$@" 2>&1 | while IFS= read -r line; do echo "$(date '+%F %T') [$JOB] $line"; done
  echo "$(date '+%F %T') [$JOB] exit ${PIPESTATUS[0]}"
} >> "logs/job-$JOB.log"
