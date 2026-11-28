#!/bin/bash
# Switch scheduling between this Mac (launchd) and GitHub Actions (cloud), never both at once.
#   scripts/cutover.sh cloud   -> sync data to GitHub, enable cloud workflows, unload Mac jobs
#   scripts/cutover.sh mac     -> disable cloud workflows, pull data, reload Mac jobs
#   scripts/cutover.sh status  -> show both sides
set -euo pipefail
cd "$(dirname "$0")/.."
REPO=UtkarshSrivastav2108/affiliate-agent
WORKFLOWS=(telegram.yml discovery.yml daily.yml summary.yml)
MAC_JOBS=(telegram-post discovery daily feed-check summary youtube-upload)
UID_=$(id -u)

status() {
  echo "== GitHub workflows"; gh workflow list --repo "$REPO" --all
  echo "== Mac launchd jobs"; launchctl list | awk '/goingsocial/{print "  loaded:", $3}' || true
  echo "== GitHub secrets"; gh secret list --repo "$REPO" | awk '{print "  " $1}'
}

case "${1:-status}" in
  cloud)
    gh secret list --repo "$REPO" | grep -q CLAUDE_CODE_OAUTH_TOKEN || { echo "missing secret CLAUDE_CODE_OAUTH_TOKEN (run: claude setup-token)"; exit 1; }
    for j in "${MAC_JOBS[@]}"; do launchctl bootout "gui/$UID_/com.goingsocial.$j" 2>/dev/null && echo "Mac job stopped: $j" || true; done
    git add data reports deals-site 2>/dev/null || true
    git diff --cached --quiet || git commit -qm "Sync state before cloud cutover"
    git pull -q --rebase && git push -q
    for w in "${WORKFLOWS[@]}"; do gh workflow enable "$w" --repo "$REPO" && echo "cloud workflow enabled: $w"; done
    echo "Cloud is now the scheduler. Test: gh workflow run telegram.yml --repo $REPO"
    ;;
  mac)
    for w in "${WORKFLOWS[@]}"; do gh workflow disable "$w" --repo "$REPO" && echo "cloud workflow disabled: $w"; done
    git pull -q --rebase
    for j in "${MAC_JOBS[@]}"; do
      cp "ops/com.goingsocial.$j.plist" ~/Library/LaunchAgents/ 2>/dev/null || continue
      launchctl bootstrap "gui/$UID_" ~/Library/LaunchAgents/com.goingsocial.$j.plist 2>/dev/null && echo "Mac job loaded: $j" || true
    done
    ;;
  status) status ;;
  *) echo "usage: $0 cloud|mac|status"; exit 2 ;;
esac
