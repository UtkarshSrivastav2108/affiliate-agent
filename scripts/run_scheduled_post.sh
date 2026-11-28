#!/bin/bash
# Scheduled Telegram posting from this Mac (used while GitHub Actions is blocked by billing).
# Run by launchd: ~/Library/LaunchAgents/com.goingsocial.telegram-post.plist
# Syncs data/posted.json with GitHub before and after posting so nothing is posted twice.
# DRY_RUN=1 previews without posting or pushing.
set -u
cd "$(dirname "$0")/.." || exit 1
export PATH="/opt/homebrew/bin:/usr/bin:/bin:$PATH"
PY=/opt/homebrew/opt/python@3.14/libexec/bin/python3
echo "=== $(date '+%Y-%m-%d %H:%M:%S %Z') ==="

git pull -q --rebase --autostash || echo "warn: git pull failed, posting with local state"

if [ "${DRY_RUN:-0}" = "1" ]; then
  "$PY" scripts/telegram_post.py --count 2 --dry-run
  exit 0
fi

"$PY" scripts/telegram_post.py --count 2 || { echo "error: telegram_post failed"; exit 1; }

AUTO_COMMIT=$(grep -E '^AUTO_COMMIT=' .env 2>/dev/null | cut -d= -f2 | cut -d' ' -f1)
if [ "$AUTO_COMMIT" != "1" ]; then
  echo "AUTO_COMMIT is off: posted.json kept local (not committed or pushed)"
elif ! git diff --quiet -- data/posted.json; then
  git add data/posted.json data/history/telegram-times.json 2>/dev/null
  git commit -qm "Scheduled post from Mac ($(date '+%d %b %H:%M'))"
  git push -q || echo "warn: git push failed; will sync next run"
fi
