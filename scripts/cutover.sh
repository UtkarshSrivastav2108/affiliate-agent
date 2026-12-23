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
WORKFLOWS=(telegram.yml morning.yml summary.yml)  # runner-check.yml stays enabled (manual only)
MAC_JOBS=(discovery daily feed-check summary youtube-upload seo-agent telegram-post)  # telegram-post last: auto_cutover.sh runs inside it
UID_=$(id -u)

status() {
  echo "== SCHEDULER variable: $(gh variable get SCHEDULER --repo "$REPO" 2>/dev/null || echo '(unset = mac)')"
  echo "== GitHub workflows"; gh workflow list --repo "$REPO" --all
  echo "== Recent cloud runs"; gh run list --repo "$REPO" --limit 8 || true
  echo "== Mac launchd jobs"; launchctl list | awk '/goingsocial/{print "  loaded:", $3}' || true
  echo "== GitHub secrets"; gh secret list --repo "$REPO" | awk '{print "  " $1}'
}

# Keys the cloud jobs cannot run without. A new laptop with a partial .env must never overwrite the working cloud
# secret (it would silently break deploys/posting). Override only on purpose: FORCE_SECRETS=1 scripts/cutover.sh secrets
REQUIRED_KEYS=(AMAZON_TRACKING_ID TELEGRAM_BOT_TOKEN TELEGRAM_CHANNEL NETLIFY_AUTH_TOKEN NETLIFY_SITE_ID
               GA4_MEASUREMENT_ID GTM_CONTAINER_ID ADMIN_DASH_PATH ADMIN_DASH_USER ADMIN_DASH_PASSWORD)

secrets() {
  test -s .env || { echo ".env missing"; exit 1; }
  missing=()
  for k in "${REQUIRED_KEYS[@]}"; do grep -qE "^${k}=.+" .env || missing+=("$k"); done
  if [ ${#missing[@]} -gt 0 ] && [ "${FORCE_SECRETS:-0}" != "1" ]; then
    echo "NOT uploaded: .env is missing ${missing[*]}"
    echo "(the cloud keeps its current DOTENV secret; restore the full .env first, or FORCE_SECRETS=1 if intended)"
    exit 1
  fi
  # The Mac's .env keeps AUTO_DEPLOY=0 (its old copy must not overwrite the live site); the cloud must publish.
  sed 's/^AUTO_DEPLOY=.*/AUTO_DEPLOY=1/' .env | gh secret set DOTENV --repo "$REPO" && echo "DOTENV secret updated from .env"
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
    git add data reports deals-site content 2>/dev/null || true
    git diff --cached --quiet || git commit -qm "Sync state before cloud cutover"
    git pull -q --rebase --autostash && git push -q
    gh variable set SCHEDULER --repo "$REPO" --body cloud
    for w in "${WORKFLOWS[@]}"; do gh workflow enable "$w" --repo "$REPO" && echo "cloud workflow enabled: $w"; done
    echo "Cloud is now the scheduler (runs with the Mac off). Mac jobs are being unloaded."
    command -v osascript >/dev/null && osascript -e 'display notification "All Going Social jobs now run on GitHub (cloud)" with title "Going Social"' 2>/dev/null || true
    for j in "${MAC_JOBS[@]}"; do launchctl bootout "gui/$UID_/com.goingsocial.$j" 2>/dev/null && echo "Mac job stopped: $j" || true; done
    ;;
  test)
    for w in runner-check.yml telegram.yml; do gh workflow run "$w" --repo "$REPO" && echo "started: $w"; done
    echo "morning.yml / summary.yml run on their schedule (or start by hand: gh workflow run morning.yml --repo $REPO)"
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
