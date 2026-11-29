#!/bin/bash
# Switch scheduling between this Mac (launchd) and GitHub Actions (cloud), never both at once.
#   scripts/cutover.sh secrets -> upload .env as the DOTENV secret (encrypted; values never printed)
#   scripts/cutover.sh cloud   -> secrets + sync data to GitHub, SCHEDULER=cloud, enable workflows, unload Mac jobs
#   scripts/cutover.sh mac     -> SCHEDULER=mac, disable workflows, pull data, reload Mac jobs
#   scripts/cutover.sh test    -> run every cloud workflow once now (after `cloud`)
#   scripts/cutover.sh status  -> show both sides
# Cloud workflows only run while the repo variable SCHEDULER is "cloud" (.github/workflows/_job.yml).
set -euo pipefail
cd "$(dirname "$0")/.."
REPO=UtkarshSrivastav2108/affiliate-agent
WORKFLOWS=(telegram.yml morning.yml youtube.yml seo-agent.yml summary.yml)
MAC_JOBS=(telegram-post discovery daily feed-check summary youtube-upload seo-agent)
UID_=$(id -u)

status() {
  echo "== SCHEDULER variable: $(gh variable get SCHEDULER --repo "$REPO" 2>/dev/null || echo '(unset = mac)')"
  echo "== GitHub workflows"; gh workflow list --repo "$REPO" --all
  echo "== Recent cloud runs"; gh run list --repo "$REPO" --limit 8 || true
  echo "== Mac launchd jobs"; launchctl list | awk '/goingsocial/{print "  loaded:", $3}' || true
  echo "== GitHub secrets"; gh secret list --repo "$REPO" | awk '{print "  " $1}'
}

secrets() {
  test -s .env || { echo ".env missing"; exit 1; }
  gh secret set DOTENV --repo "$REPO" < .env && echo "DOTENV secret updated from .env"
  if ! gh secret list --repo "$REPO" | grep -q CLAUDE_CODE_OAUTH_TOKEN; then
    echo "note: CLAUDE_CODE_OAUTH_TOKEN not set -> the AI discovery agents (trending, community, Telegram growth,"
    echo "      influencers) skip in the cloud; everything else runs. Fix once: claude setup-token, then"
    echo "      gh secret set CLAUDE_CODE_OAUTH_TOKEN --repo $REPO   (paste the token when asked)"
  fi
}

case "${1:-status}" in
  secrets) secrets ;;
  cloud)
    secrets
    for j in "${MAC_JOBS[@]}"; do launchctl bootout "gui/$UID_/com.goingsocial.$j" 2>/dev/null && echo "Mac job stopped: $j" || true; done
    git add data reports deals-site content 2>/dev/null || true
    git diff --cached --quiet || git commit -qm "Sync state before cloud cutover"
    git pull -q --rebase --autostash && git push -q
    gh variable set SCHEDULER --repo "$REPO" --body cloud
    for w in "${WORKFLOWS[@]}"; do gh workflow enable "$w" --repo "$REPO" && echo "cloud workflow enabled: $w"; done
    echo "Cloud is now the scheduler (runs with the Mac off). Check: scripts/cutover.sh test, then scripts/cutover.sh status"
    ;;
  test)
    for w in telegram.yml summary.yml; do gh workflow run "$w" --repo "$REPO" && echo "started: $w"; done
    echo "morning/youtube/seo-agent run on their schedule (or: gh workflow run morning.yml --repo $REPO)"
    ;;
  mac)
    gh variable set SCHEDULER --repo "$REPO" --body mac
    for w in "${WORKFLOWS[@]}"; do gh workflow disable "$w" --repo "$REPO" 2>/dev/null && echo "cloud workflow disabled: $w" || true; done
    git pull -q --rebase --autostash
    for j in "${MAC_JOBS[@]}"; do
      cp "ops/com.goingsocial.$j.plist" ~/Library/LaunchAgents/ 2>/dev/null || continue
      launchctl bootstrap "gui/$UID_" ~/Library/LaunchAgents/com.goingsocial.$j.plist 2>/dev/null && echo "Mac job loaded: $j" || true
    done
    ;;
  status) status ;;
  *) echo "usage: $0 secrets|cloud|test|mac|status"; exit 2 ;;
esac
