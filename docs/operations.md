# Operations: scheduled jobs, health checks, alerts, deploy gate

Everything runs from macOS **launchd** on this Mac (Claude Code and Terminal can be closed). Installed
plists live in `~/Library/LaunchAgents/com.goingsocial.*.plist` (copies in `ops/`). Times are IST.

| Job | Schedule | What it does | Log |
|---|---|---|---|
| telegram-post | 08:00 11:00 14:00 17:00 20:00 23:00 | `scripts/run_scheduled_post.sh`: 2 posts to @goingsocial from today's pool, then Telegram-growth promo slots (only if `ENABLE_TELEGRAM_PROMOTION=1`) | `logs/telegram-post.log` |
| discovery | 08:30 | `daily_run.py --only catalog,trending,merge,verify,pool`: trending discovery (`ENABLE_TRENDING`), Amazon verification, daily pool | `logs/job-discovery.log`, `logs/daily-<date>.log` |
| daily | 09:00 | `daily_run.py --only content,build,deploy`: build site + checks; deploy only with `AUTO_DEPLOY=1` | `logs/job-daily.log` |
| feed-check | 09:30 | `feed_check.py`: validates local + live Pinterest RSS feed | `logs/job-feed-check.log` |
| youtube-upload | 11:00 18:00 | `auto_video_shorts.py --mode branded --limit 1 --upload` (uploads only with `YOUTUBE_UPLOAD=1`) | `logs/job-youtube-upload.log` |
| summary | 22:30 | `daily_run.py --only telegram_queue,summary`: daily summary report | `logs/job-summary.log` |

Each `run_job.sh` job writes `<ts> [job] start: …` and `<ts> [job] exit N`; a lock (`data/.job-<job>.lockdir`)
prevents overlapping runs (stale after 3 h). If the Mac is asleep at a scheduled time, launchd runs the job
once when it wakes; if it is shut down, that run is skipped.

## Health check

```
python3 scripts/health_check.py            # writes data/health.json + reports/health-<date>.md, prints it
python3 scripts/health_check.py --alert    # also alerts the owner about NEW issues (one per issue per day)
python3 scripts/health_check.py --strict   # exit 1 if there are issues (for scripts)
```

Status per job:
- **ok**: ran for its latest slot and exited 0.
- **failed**: last run exited non-zero, logged `error:`/a traceback, or started without an exit line (crash).
- **running**: started, lock present, not finished yet.
- **missed**: nothing ran within 45 min after a due slot. "(Mac likely asleep/off)" = no job at all ran in
  that window, so the Mac was probably asleep or off — not a code problem.
- **not_loaded**: the plist is installed but launchd hasn't loaded it (`launchctl bootstrap` it again).
- **never_ran**: installed after its last slot; waiting for the first run (not an issue).

`daily_run` steps (from `data/state.json`): `ERROR: …` = failed (an issue); `skipped (X is off …)` = **off by
flag**, listed separately and never counted as a failure. Switches are shown as 0/1/private/public only and
credentials as set/missing names only — values are never printed.

Other checks: free disk space (< 5 GB = issue), stale locks (> 3 h = issue).

## Alerts

`--alert` uses the existing owner notification path (`daily_run.notify`): a private Telegram message from
@goingsocialdeals_bot **after the owner sends `/start` to the bot once**, otherwise a macOS notification.
Each issue (e.g. `daily:failed`) is alerted at most once per day (`data/health-alerts.json`).

## Pre-deploy gate

```
python3 scripts/predeploy_gate.py [--skip-tests]   # exit 0 = deploy allowed, 1 = blocked
```
Checks: full unittest suite, `check_site.py`, `feed.xml` parses with items, JSON-LD validator
(`.claude/skills/seo-schema-validator/scripts/validate_schema.py`, if present), every amazon.in product link
carries one of our Associates tags. Result in `data/predeploy-gate.json`.

## Re-running a job by hand

```
launchctl kickstart -k gui/$(id -u)/com.goingsocial.daily      # run now
launchctl print gui/$(id -u)/com.goingsocial.daily             # state, last exit
tail -f logs/job-daily.log
```

## Mac sleep

To make the 08:00–09:30 jobs run even if the Mac is asleep (keep it plugged in):
```
sudo pmset repeat wakeorpoweron MTWRFSU 07:55:00
pmset -g sched    # check
```

## Hooks to wire in (for the coordinator)

1. `scripts/daily_run.py` — add a step and register it:
   ```python
   def step_health(state, ctx):
       out = run([PY, "scripts/health_check.py", "--alert", "--quiet"], check=False)
       return "health check written (reports/health-%s.md)" % TODAY
   ```
   and add `"health"` to `STEPS` right before `"summary"`.
2. Summary job (22:30) — `ops/com.goingsocial.summary.plist` ProgramArguments `--only` value:
   `telegram_queue,health,summary` (then re-copy + `launchctl bootout/bootstrap` the same label; no new job).
3. Deploy gate — in `step_build` (after `check_site.py` passes), add:
   ```python
   gate = run([PY, "scripts/predeploy_gate.py"], check=False)
   if "DEPLOY BLOCKED" in gate:
       raise RuntimeError("pre-deploy gate failed; deploy blocked:\n" + gate[-800:])
   ```
   (`step_deploy` already skips when the build step did not report OK.)

## Cloud scheduler (GitHub Actions) — the live scheduler since 29 Nov 2026

Everything runs on GitHub with the Mac off. The repo is **public**, so GitHub-hosted minutes are free and unlimited
(owner decision: zero budget). The Mac launchd jobs are unloaded; do not reload them while `SCHEDULER=cloud`.

| Workflow | When (IST) | What |
|---|---|---|
| `telegram.yml` | 09, 13, 17, 21 | 3 products per run (12/day) + Telegram promo slots |
| `seo-agent.yml` | 08:15, 14:15 | SEO agent runs 1 and 2 |
| `morning.yml` | 08:30 | catalog/verify/pool -> full daily run (content, build, gate, deploy, growth, community, SEO report, revenue) -> feed check -> Short #1 -> AI trends (max 15 min) |
| `summary.yml` (Evening run) | 21:30 | SEO agent run 3 + daily summary -> Short #2 -> queue, insights, health, summary |

Security (public repo):
- No key is in the repo or its history (gitleaks clean; `.env` and `.secrets/` are git-ignored). The only flagged
  value is the IndexNow key, which is public by design (served at `deals-site/<key>.txt`).
- All keys live in one encrypted secret, `DOTENV` (= the whole `.env`). `_job.yml` writes it to `.env`, masks
  every value with `::add-mask::` so no log line can show a key, and deletes `.env` before committing state.
- Workflows trigger only on `schedule` / `workflow_dispatch` (no pull_request triggers), so outsiders can't run
  them; fork PRs need approval; default token permission is read-only.
- Commits use the GitHub noreply address; the pre-public history is kept privately in
  `affiliate-agent-private-archive` and `~/GoingSocial/affiliate-agent-prepublic-backup.bundle`.

Operations:
- After any `.env` change: `scripts/cutover.sh secrets`. Status: `scripts/cutover.sh status`.
- Before working locally: `git pull` (the cloud commits data/ and reports/ after every job).
- AI agents (trending, community discovery, Telegram growth, influencers) need the `CLAUDE_CODE_OAUTH_TOKEN`
  secret (`claude setup-token`); without it they skip.
- `scripts/actions_budget.py` meters minutes; the repo variable `ACTIONS_BUDGET_MIN` is 100000 while public.
  If the repo ever goes private again, delete that variable (default 1000 of the free 2,000).
- Back to the Mac: `scripts/cutover.sh mac`.


## Posting limits and pauses (29 Nov 2026)
- **Telegram (@goingsocial): max 5 posts/day in total** across product, coupon and own-promo posts — one shared
  ledger `data/history/telegram-daily.json` (`scripts/telegram_cap.py`), claimed inside the send path. Order per
  run: a live coupon (max 1/day) → 1 curated product → promo slot. Fewer good items = fewer posts.
  Change with `TELEGRAM_DAILY_CAP` (env) or `data/automation.json` `telegram_daily_cap`. Partner-channel promo posts
  are other channels with their own caps.
- **Static YouTube Shorts: PAUSED** (`data/automation.json` `"shorts_paused": true`). `auto_video_shorts.py` exits
  without rendering or uploading; workflows keep the step. Resume: set it to false (or env `SHORTS_PAUSED=0`).
  Nothing was deleted.
- Pinterest (1 Dec 2026): profile pinterest.com/infogoingsocial reads deals-site/feed.xml daily and creates a pin for each
  NEW item. Text-only product/coupon cards got 0 views, so the feed now carries photo pins from scripts/pin_plan.py:
  up to 3 per buying guide (title on publish day, FAQ question 1 three days later, FAQ question 2 six days later) and one
  per category / Hindi landing page (one a day from 1 Dec), 1000x1500 pins in deals-site/pins/g, each released on its
  own day so Pinterest gets fresh pins daily. scripts/guide_photos.py (morning) finds an openly licensed TOPIC photo per
  guide on Openverse (CC0/PD/CC BY; never a photo presented as the product) and Claude must confirm the photo clearly shows
  the topic. OWNER RULE (1 Dec 2026): every pin, reel and Short must have a real image, never text-only, so a guide
  without a photo is simply not pinned yet, product/coupon text cards are never in the feed, and auto_video_shorts.py
  refuses --mode branded. Credits: pin description + /image-credits.html. feed_check.py reads the profile's public RSS
  and warns when no new pin appears for 3 days although the feed has newer items.
- Learning loop (1 Dec 2026): scripts/performance_learner.py runs before every SEO agent run. It reads YouTube views per
  Short (public channel feed), Telegram views per post (t.me/s/goingsocial), GA4 store clicks and sessions, Pinterest pins,
  and Search Console. It writes data/seo/learning.json (category weights + product boosts) and reports/seo/<date>/learning.md.
  guide_writer (topic order among equals), pin_plan (category pin schedule, fixed once in data/seo/pin-schedule.json) and
  video_pipeline (Short ranking) read it. The SEO agent itself still keeps Lighthouse/structure at 100 and runs gsc_optimizer.
- Owner pack (1 Dec 2026): scripts/story_pack.py (morning) sends the owner's private Telegram chat one ready Formless
  Realm story (1080x1920: licensed checked photo, Hindi guide question, "#ad · affiliate link", arrow for the link sticker,
  credit) with the sticker URL, plus 2 ready Quora answers. Nothing is sent until the owner sends /start to the bot.
  Dec 1-7 were delivered by hand (~/Downloads/Formless Stories/Dec-week-1) and are marked in data/history/story-pack.json.
- Facebook Page (1 Dec 2026): meta_publish.py publishes photo pins only (--source pins, from pin_plan + guide_photos;
  caption = Hindi/English text + clickable guide link with utm_source=facebook + "#ad · affiliate link" + photo credit).
  The calendar/bundles sources (product text cards) are refused by the owner rule. Nothing posts until the owner
  connects Meta (docs/growth/meta-setup.md -> scripts/meta_oauth_setup.py) and ENABLE_META=1 + META_PUBLISH=1 are set.
  @formless.realm_ is never auto-posted by this adapter (ig_ok False for pins).
- Reddit/Quora: drafts only. Reddit closed new API access (Oct 2026); Quora has no posting API (only Ads/Conversion APIs).
  Drafts never contain the word "commission" (validate_draft rejects it). Empty discovery days log what the agent said.
- Analytics + private data: see `docs/analytics.md`.

## Video language rule (owner, 29 Nov 2026)

- Reels / Shorts are **mostly Hindi**: on-screen text in Devanagari and Hindi voice/captions. English only occasionally
  (at most 2 per week). Config: `data/automation.json` -> `video_language`.
- Audience is Tier 2/3 and often not comfortable reading: prefer visuals and voice over text.
- Static text-card Shorts stay paused; restart only with real product footage (the owner's own clips). Amazon/network
  product images may not be used in videos.
- YouTube does not make links in Shorts descriptions clickable: the clickable link lives on the channel profile.

## Product images, Wishlink and SEO health (29 Nov 2026)
- **Images** (`images` step, morning run, before build): `amazon_creators.py refresh` (official Amazon image URLs,
  cached ≤ 24 h, never downloaded; NOT_CONFIGURED until the Associates account qualifies for the Creators API and
  `AMAZON_CREATORS_CLIENT_ID/SECRET` are set), `image_library.py acquire --limit 15` (owner photos: `owner-photos/<ASIN>.jpg` → cleaned, GPS removed,
  website + video copies; `owner-import` / `owner-add` / `owner-status`, docs/owner-actions.md §3; otherwise a CC0/PDM/CC BY "Similar item"
  photo via the Openverse API — strict relevance: the photo title must name the product type; misses are remembered
  14 days), `image_library.py validate`. Resolver order (product_images.py): owner → product feed → Creators API →
  brand with permission → licensed similar item (labelled, credited on the product page + /image-credits.html) →
  compact "Photo on <store>" panel. Report: reports/missing-images.md.
- **Wishlink** (`wishlink` step after merge): no Wishlink API/export exists and its terms forbid scraping, so only
  links the owner supplies are imported: CSV/JSON in `data/wishlink/inbox/` or `store: "wishlink"` seeds. Exact
  Wishlink links kept; dedupe by ASIN/link; never Wishlink's content-type icons as photos.
- **SEO health**: `seo_health.py inspect` runs inside the morning `seo_report` step (read-only GSC scope).

## Google Web Stories (1 Dec 2026)
- `scripts/web_stories.py`, called by `build_site.catalog_guide`: every guide with a checked licensed photo
  (`guide_photos.py`, the same photos as its pins) gets `deals-site/stories/<slug>.html`, a 7-page AMP story
  (cover, intro, 2 tips, 2 FAQs, end page). The end page links to the guide. Stories are in the sitemap, and each
  guide page links to its story (▶ वेब स्टोरी में देखें / See it as a Web Story). Old stories are removed when their guide goes.
- Why: Google shows Web Stories in Search and Discover, most likely in the US, India and Brazil.
- Google's content policy rules we keep (checked by `check_site.py` and `tests/test_web_stories.py`):
  - No store or affiliate links, products or prices in a story ("overly commercial").
  - Live text of at most 180 characters per page, never burned into images.
  - Photos never stretched more than 1.25×.
  - Credits on the end page.
  - Valid AMP and self-canonical.
- The layout, analytics and Telegram-CTA injectors and the SEO agent skip AMP stories, because AMP allows no
  custom scripts. To redraw every background, bump `LAYOUT_V`. To check validity:
  `npx amphtml-validator deals-site/stories/*.html` (all PASS on 1 Dec).
- **Shorts variety**: `video_pipeline.select` skips a product of the same kind (same Hindi/English noun) as a
  Short published in the last 7 days. On 30 Nov and 1 Dec two different incense products got the same title and
  script, and YouTube shows repeats less. Products with owner photos are exempt.

## Facebook Page agent (1 Dec 2026)
- Owner: Facebook is the main Tier 2/3 channel, with 20-25 posts/day as the target. The agent posts only on the
  **Going Social Deals Page** (Graph API). Formless Realm is a personal profile in professional mode, and the
  Graph API cannot post to profiles. Browser automation there would break Facebook's terms. If the owner creates
  a "Formless Realm" Page, add it as a second Page.
- `.github/workflows/facebook.yml` runs every hour 07:45-23:45 IST (02:15-18:15 UTC; the backup dispatcher has
  the same slots and starts only the latest due slot per workflow). Each run calls
  `meta_publish.py publish --source facebook --max 2`.
- **Daily cap** (`daily_cap`) ramps for a new Page: 12/day in week 1, 18/day in week 2, then 25/day. The start is
  the first automatic post, stored in `data/meta/fb-first-post.json`. Override with `META_DAILY_CAP_FB`.
- **Pause:** a Meta spam/policy answer (code 368, "temporarily blocked") pauses Facebook for 48 h via
  `data/meta/fb-pause.json`.
- **Mix** (`daily_mix`, never a long run of one kind):
  - the daily Telegram invite, on the owner's banner, with 3 tagged Amazon links;
  - Formless Realm Wishlink reels (`data/wishlink-links.json`, link posts, Wishlink's own preview);
  - Amazon product link posts (Amazon's own share card, `tag` = `amazon_tag('facebook')`);
  - photo pins.
  Link posts have a 7-day cooldown each; 145 candidates on 1 Dec. Captions carry Hindi lines, Telegram, Wishlink,
  `#ad · affiliate link` and search hashtags. Never the word "commission", never prices.
- **Reels:** the daily Hindi Short also goes to the Page as a Reel, uploaded from the local MP4 through the Reels
  Publishing API (`video_pipeline.facebook_reel` → `meta_publish.publish_fb_reel`).
- Silent until `ENABLE_META=1`, `META_PUBLISH=1`, `META_PAGE_ID` and `META_LONG_LIVED_TOKEN` are set
  (`scripts/meta_oauth_setup.py`), then `bash scripts/cutover.sh secrets`.
- The owner's Page SEO and setup kit is in `~/Downloads/Going Social Facebook/`.
- **Until the token exists, the Page is posted from the owner's Mac** (local only, not in this repo):
  `~/GoingSocial/meta-tools` schedules the day's `daily_mix` posts in Meta Business Suite with the owner's saved
  login. Launchd job `com.goingsocial.fbschedule` runs at 21:30 and is capped at 12/day. The first post went out
  1 Dec 2026. **Unload that job before setting ENABLE_META=1**, or every post goes out twice.
  Meta developer registration hit a Facebook security hold on 1 Dec. Retry on or after 4 Dec.

## Owner actions & new laptop
- Steps only the owner can do: docs/owner-actions.md
- Restore on a new laptop: docs/new-laptop.md

## Shorts brain: the Content Agent loop in the product Shorts (2 Dec 2026)

The owner's Content Agent (`going-social/content-agent`: research -> hooks -> script + fact check -> video -> frame
check -> publish -> learn) now runs inside the daily Hindi product Shorts through `scripts/shorts_brain.py`:

- `research` (morning.yml): public channel feeds of big Hindi Shorts channels (`SEED_CHANNELS`, plus channels a
  WebSearch-only agent finds every 14 days). A video with 3x+ its channel's median views is an outlier; its title goes
  to `data/media/hook-bank.json` with a hook pattern. Channels whose typical Short gets < 300 views are dropped.
- hook (inside `video_pipeline.py run`): today's pattern (learned weight, untried patterns first, never the same twice
  in a row) -> a no-tools agent writes 3 Hindi hooks from the product's own facts -> deterministic checks (Hindi, no
  numbers/price/rating/superlatives/promises/mystery effects, names the product) -> no-tools fact check. Nothing
  passes -> the old "<product> ढूंढ रहे हैं?" line stays.
- frame check: 6-frame contact sheet, Read-only agent; `"ok": false` blocks the Short (status BLOCKED_VIDEO).
- `learn` (morning.yml): 3 days after upload, views vs our channel median from the public feed: >= 1.5x = hit
  (pattern weight +1), <= 0.5x = flop (weight -1 and one lesson every later hook must obey).
- Off switch: `data/automation.json` `shorts_brain.enabled`. Tests never start agents (`video_pipeline.BRAIN` is only
  switched on by the CLI `run`). No approval step anywhere.

### Animated engine (Remotion, 2 Dec 2026)

`data/automation.json` `video_pipeline.engine: "remotion"` renders the product Shorts with the Content Agent's video
engine (`video/remotion/`, "box world" cards in a bhakti palette, word-by-word Devanagari captions) through
`scripts/remotion_render.py`: hook card over the product photo -> product card -> list (what it is for + listed
features) -> CTA card over the photo. Frame 0 is the untouched product photo in `vr.BOX` (first_frame_matches still
runs), `#ad` stays top-right for the whole Short, the similar-item label shows on photo scenes. Same Piper voice,
same validators, same AI frame check. Workflows run `npm ci` in `video/remotion`; any install or render failure
falls back to the ffmpeg still renderer. Preview locally: `cd video/remotion && npx remotion studio src/index.ts`.
Remotion's licence is free for individuals and companies of up to 3 people.

### Length rule (owner, 2 Dec 2026): every Short about 10 s, never over 12 s

`video_render.MIN_SECS, MAX_SECS = 6, 12`. The script is three short lines (`video_script.build`): hook -> what it is
for + where (a similar photo is said out loud: "फोटो मिलता-जुलता है, असली अमेज़न पर है") -> short CTA ("लिंक चैनल
प्रोफाइल में है"). Listed features are shown on screen (animated list card), not spoken. Agent hooks are 4-8 words
(<= 48 characters); if a hook still pushes the voice past 12 s, the default hook is used and re-voiced. Over a similar
photo, hooks never name a material or finish (पीतल, चांदी, कैनवास...).

## Blogger articles (2 Dec 2026)
- Blog: goingsocialofficial.blogspot.com ("Going Social Deals – हिंदी गाइड"), keys BLOGGER_* in .env/DOTENV.
- `scripts/blogger_writer.py` (workflow `blogger.yml`, 06:30 / 12:30 / 18:30 IST, dispatcher slots added): one
  ORIGINAL Hindi article per real Google search from data/seo/keyword-map.json (~600 searches), 450+ words, 3+ H2,
  FAQ, labels, title with the search words; no prices/ratings/"commission"/links in the text; ends with links to
  our guide and product pages (never Amazon). Daily cap ramps 4 -> 7 -> 10 (data/automation.json blogger_writer).
  Log: data/seo/blogger-log.json. `python3 scripts/blogger_writer.py next` shows the next searches.
- `scripts/auto_syndicate.py` (daily_run growth_publish) separately posts one short guide summary a day.
