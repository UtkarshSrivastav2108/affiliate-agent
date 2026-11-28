# Daily schedule proposal (IST) — for owner approval

Two jobs are already installed and running (approved earlier); everything else is a template in `ops/`, **not loaded**.

| Time (IST) | Label | What runs | Installed? |
|---|---|---|---|
| 08:00, 11:00, 14:00, 17:00, 20:00, 23:00 | com.goingsocial.telegram-post | 2 verified products per run (category rotation) | **yes** |
| 08:30 | com.goingsocial.discovery | `daily_run --only catalog,merge,verify,research` (verify ≤50 ASINs, stops on captcha; research only if ENABLE_AGENTS=1) | proposed |
| 09:00 | com.goingsocial.daily | `daily_run --only content,build,deploy` (deploy only if AUTO_DEPLOY=1 and checks pass) | proposed |
| 09:00, 21:00 | com.goingsocial.price-watcher | PA-API price check (NOT_CONFIGURED until PA-API) | proposed |
| 09:30 | com.goingsocial.feed-check | RSS feed validation, local + live | proposed |
| 10:00 | com.goingsocial.video-shorts | `shorts_review.py --limit 2` (render + validate, no upload) | proposed |
| 11:00, 18:00 | com.goingsocial.youtube-upload | 1 branded Short each, private | **yes** (uploads paused: YOUTUBE_UPLOAD=0 until the right channel is set) |
| 12:00 | com.goingsocial.syndicate | Blogger summary queue (NOT_CONFIGURED) | proposed, low priority |
| 22:30 | com.goingsocial.summary | `daily_run --only telegram_queue,summary` | proposed |
| — | com.goingsocial.pinterest | Pinterest API pins | **blocked** (trial denied; use RSS) — do not install |
| — | com.goingsocial.cuelinks | Cuelinks sync | do not install until API access is confirmed |

Each job runs through `scripts/run_job.sh` (lock per job, timestamped log in `logs/job-<name>.log`); `daily_run` also locks per step subset, so 08:30 and 09:00 never block each other.

## Approve and install (one command per job)
```
cd ~/GoingSocial/affiliate-agent
for L in discovery daily feed-check video-shorts price-watcher summary; do
  cp ops/com.goingsocial.$L.plist ~/Library/LaunchAgents/ && launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.goingsocial.$L.plist
done
```
Test one now: `launchctl kickstart -k gui/$(id -u)/com.goingsocial.feed-check` then `tail logs/job-feed-check.log`.
Remove: `launchctl bootout gui/$(id -u) ~/Library/LaunchAgents/com.goingsocial.<label>.plist`.

## Notes
- The Mac must be awake or will run each missed job once on wake; lid-closed sleep delays everything.
- Switches in `.env` stay OFF until you say so: `ENABLE_AGENTS` (uses your Claude plan), `AUTO_DEPLOY`, `AUTO_COMMIT`.
