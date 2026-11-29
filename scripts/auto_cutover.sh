#!/bin/bash
# Automatic hand-over Mac -> cloud. Called at the end of every Mac telegram-post run (scripts/run_scheduled_post.sh).
# From 1 Dec 2026 (GitHub's free minutes reset on the 1st), while SCHEDULER is not yet "cloud": start the no-op
# runner-check workflow; if GitHub actually runs it, call `scripts/cutover.sh cloud` (enables the cloud workflows,
# then unloads the Mac jobs, this one last). A blocked check costs 0 minutes; a passing one costs 1.
set -u
cd "$(dirname "$0")/.." || exit 0
REPO=UtkarshSrivastav2108/affiliate-agent
[ "$(date +%Y%m%d)" -ge 20261201 ] || exit 0
[ "$(gh variable get SCHEDULER --repo "$REPO" 2>/dev/null)" = "cloud" ] && exit 0
echo "auto-cutover: testing GitHub Actions runner"
gh workflow run runner-check.yml --repo "$REPO" >/dev/null 2>&1 || { echo "auto-cutover: could not start runner check"; exit 0; }
sleep 60
c=$(gh run list --repo "$REPO" --workflow runner-check.yml -L 1 --json conclusion -q '.[0].conclusion' 2>/dev/null)
if [ "$c" = "success" ]; then
  echo "auto-cutover: GitHub runs jobs again -> switching to cloud"
  bash scripts/cutover.sh cloud
else
  echo "auto-cutover: runner not available yet ($c); Mac keeps running the jobs"
fi
