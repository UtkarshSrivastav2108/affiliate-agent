# Going Social Deals: status and handover

Last updated: 29 Nov 2026. Read this first in any new session.

## Goal
Fully automated Amazon affiliate engine on channels we own. First target: 3 qualifying Amazon sales (needed within 180 days of Associates signup, or the account closes).

## Where everything lives
| What | Where |
|---|---|
| Project folder (all code + data) | `~/GoingSocial/affiliate-agent/` |
| Website source | `deals-site/` (static HTML) |
| Live website | https://goingsocial-deals.netlify.app (Netlify project `goingsocial-deals`, team "Going Social") |
| Telegram channel | https://t.me/goingsocial (bot `@goingsocialdeals_bot` is admin) |
| Products (verified, 3.5★+) | `data/products.json` |
| Products waiting to be verified | `data/candidates/to-verify.json` |
| Already posted to Telegram | `data/posted.json` |
| Owner's Wishlink picks (pending rating check) | `data/pending-seeds.json` |
| Keys and tokens | `.env` (git-ignored, never commit or paste in chat) |
| Brand assets | `brand/` (gs logo, Pinterest app icon) |
| Reusable workflows | `skills/01..04-*.md` |
| GitHub repo (private, personal account) | UtkarshSrivastav2108/affiliate-agent (being set up) |

## Scripts
| Command | Does |
|---|---|
| `python3 scripts/verify_asins.py in.json out.json 3.5` | Checks each ASIN is live on amazon.in and rated 3.5★+. Stops on 3 captchas in a row and writes `out-pending.json`. One request per ~6 s. |
| `python3 scripts/build_site.py` | Rebuilds picks, devotional and category pages, sitemap.xml, robots.txt from `data/products.json` |
| `netlify deploy --prod --dir deals-site --site <NETLIFY_SITE_ID>` | Publishes the site (costs Netlify credits: 1-2 deploys a day max) |
| `python3 scripts/telegram_post.py --count 2` | Posts the next 2 unposted products to @goingsocial |

## Accounts and IDs (not secret)
- Amazon Associates tracking ID: `formlessrealm-21` (0 sales as of 28 Nov)
- Pinterest app "Going Social Deals Publisher", App ID 1646130: trial access pending. Trial pins are private; Standard access needed.
- Cuelinks: account exists (business email (private)), API key NOT yet found/added. Needed for Flipkart and Meesho links.
- Wishlink: tied to Formless Realm Instagram; no API.

## Rules we follow (protect the accounts)
- No prices, star ratings or Amazon images on the site or in posts (allowed only via PA-API after 3 sales).
- Every page and post carries an affiliate disclosure.
- No automated posting into other people's communities (Reddit/Quora/forums). Drafts only; the owner posts by hand with disclosure.
- No bulk scraping of Amazon. If Amazon shows captchas, stop and retry hours later.
- Never click or buy through our own links.

## Status (29 Nov)
- Website live with 9 pages, 44 verified products, honest copy, sitemap and robots.
- Google Search Console: goingsocial-deals.netlify.app verified (HTML file `deals-site/google9b631e36eabcc5b6.html`, never delete it), sitemap.xml submitted 29 Nov, Success, 9 pages discovered. GSC account: business email (private).
- Telegram: welcome post pinned + 6 product posts (29 Nov). Scheduled posting runs from this Mac via launchd (`~/Library/LaunchAgents/com.goingsocial.telegram-post.plist` → `scripts/run_scheduled_post.sh`, 2 posts at 08/11/14/17/20/23 IST, syncs `posted.json` with GitHub; log in `logs/telegram-post.log`). Only runs while the Mac is awake. GitHub Actions workflow exists but is blocked by a failed payment on the GitHub account; once billing is fixed, unload the Mac job (`launchctl bootout gui/$(id -u) ~/Library/LaunchAgents/com.goingsocial.telegram-post.plist`) to avoid doubling the cadence.
- Formless Realm Instagram bio now links to /devotional.html (29 Nov).
- Repo: https://github.com/UtkarshSrivastav2108/affiliate-agent (private).
- SEO extras being built (not yet deployed): llms.txt, bank-offer calculator, fake-discount guide, 3 buying guides.
- 130 candidate products waiting for verification (Amazon rate-limited us on 29 Nov night).

## Owner to-do
1. Add `goingsocial-deals.netlify.app` and `t.me/goingsocial` in Amazon Associates → Account Settings → Website and Mobile App List.
2. Put `https://goingsocial-deals.netlify.app/devotional.html` in the Formless Realm Instagram bio.
3. Find the Cuelinks API key and paste it into `.env` as `CUELINKS_API_KEY=`.
4. Tell Claude when Pinterest approves the app.
5. Rotate the Telegram bot token in BotFather (it was pasted in chat) and put the new one in `.env` and GitHub Secrets.
6. Change the Cuelinks password (it was pasted in chat), and Gmail's if it's the same.

---

## Automation system (added 29 Nov 2026, night)

All of the below is **local and uncommitted** unless noted. Nothing here publishes live until its production flag is set in `.env`.

### Scripts
| Script | Responsibility | Default mode |
|---|---|---|
| `scripts/gs_common.py` | shared: .env, NOT_CONFIGURED status, HTTP retries/backoff/429, lock, publish history, product eligibility, affiliate-link validation, logging | — |
| `scripts/daily_run.py` | Business Manager: merge verified → verify next batch → (agents) research/content/social → build → checks → (deploy) → (commit) → daily report + notification | agents/deploy/commit OFF |
| `scripts/verify_asins.py` | live listing + rating + internal price/availability + 0%-commission flag; stops on captchas; writes `*-rejected.json` | — |
| `scripts/build_site.py` / `check_site.py` | pages, homepage Popular picks + price-drop badge, sitemap (all guides auto), analytics snippet / site checks | local |
| `scripts/telegram_post.py` + `run_scheduled_post.sh` | 2 verified products per run, category rotation, UTM on site links, channel tag if set | **live (launchd, approved earlier)** |
| `scripts/auto_video_shorts.py` | 15 s 9:16 Ken Burns Shorts (FFmpeg + Pillow overlay); optional YouTube Data API v3 upload | render local; upload OFF |
| `scripts/auto_pinterest.py` | Pinterest API v5 publisher | **BLOCKED**: Pinterest API trial denied; RSS feed (`deals-site/feed.xml`) is the Pinterest route |
| `scripts/price_drop_watcher.py` | PA-API 5.0 prices (SigV4), history, drop rules, homepage badge, Telegram alert once per drop | NOT_CONFIGURED |
| `scripts/auto_syndicate.py` | Blogger API v3 summary + backlink; Medium adapter | NOT_CONFIGURED |
| `scripts/cuelinks_sync.py` | Cuelinks adapter (endpoint taken from Cuelinks docs via .env, never guessed) | NOT_CONFIGURED |
| `scripts/earnings_report.py` | EPC/conversion from `data/earnings-log.csv` (pending/approved/paid separate) | — |
| `scripts/run_job.sh` | launchd wrapper: lock dir, timestamped logs in `logs/job-<name>.log` | — |
| `agents/*.md` | prompts for headless Claude agents (product research, SEO guide, social drafts) used by daily_run when `ENABLE_AGENTS=1` | OFF |

### Environment variables (`.env`, git-ignored; never in plists)
| Variable | Used by | Status |
|---|---|---|
| AMAZON_TRACKING_ID | all | set |
| AMAZON_TAG_WEB / AMAZON_TAG_TELEGRAM / AMAZON_TAG_PINTEREST / AMAZON_TAG_YOUTUBE | per-channel Amazon reports | **owner to create in Associates** |
| TELEGRAM_BOT_TOKEN / TELEGRAM_CHANNEL | Telegram, alerts | set (rotate token: it was pasted in chat) |
| NETLIFY_SITE_ID | deploy | set |
| ANALYTICS_UMAMI_WEBSITE_ID | track.js page views + outbound events | owner: free Umami Cloud site |
| PINTEREST_ACCESS_TOKEN, PINTEREST_BOARD_ID, PINTEREST_PUBLISH=1 | auto_pinterest | API trial **denied**; not used |
| YT_CLIENT_ID, YT_CLIENT_SECRET, YT_REFRESH_TOKEN, YT_PRIVACY, YOUTUBE_UPLOAD | YouTube upload | set 29 Nov; Data API enabled in project 745154371431; **1 private test upload succeeded** (https://youtube.com/shorts/wCZkn6Wzkic) but it landed on the account's default channel "Little Glow Tales" → **YOUTUBE_UPLOAD=0 (paused)** until the owner renames that channel or creates a Going Social brand channel and re-runs `scripts/youtube_oauth_setup.py`. App in Testing: refresh token expires every 7 days. Rotate the client secret (pasted in chat). |
| PAAPI_ACCESS_KEY, PAAPI_SECRET_KEY, PAAPI_PARTNER_TAG, PRICE_DROP_PCT, PRICE_ALERTS=1 | price watcher | locked until 3 sales |
| BLOGGER_BLOG_ID, BLOGGER_CLIENT_ID, BLOGGER_CLIENT_SECRET, BLOGGER_REFRESH_TOKEN, BLOGGER_PUBLISH=1 | syndication | not set |
| MEDIUM_TOKEN, MEDIUM_USER_ID, MEDIUM_PUBLISH=1 | syndication | Medium no longer issues new API tokens (unverified for this account) |
| CUELINKS_API_KEY, CUELINKS_API_BASE, CUELINKS_DEALS_PATH (+ CUELINKS_FIELD_*) | cuelinks_sync | login blocked |
| ENABLE_AGENTS=1, AUTO_DEPLOY=1, AUTO_COMMIT=1, VERIFY_BATCH | daily_run switches | OFF |

### launchd jobs
| Label | When (IST) | Installed? |
|---|---|---|
| com.goingsocial.telegram-post | 08, 11, 14, 17, 20, 23:00 | **yes, running** |
| com.goingsocial.discovery | 08:30 | proposed template (`daily_run --only catalog,merge,verify,research`) |
| com.goingsocial.daily | 09:00 | proposed template (`daily_run --only content,build,deploy`) |
| com.goingsocial.price-watcher | 09:00, 21:00 | proposed template (NOT_CONFIGURED until PA-API) |
| com.goingsocial.feed-check | 09:30 | proposed template (RSS local + live) |
| com.goingsocial.pinterest | — | **blocked** (API trial denied); do not install |
| com.goingsocial.video-shorts | 10:00 | proposed template (`shorts_review.py --limit 2`, no upload) |
| com.goingsocial.youtube-upload | 11:00, 18:00 (1 branded Short each, private) | **yes, installed 29 Nov**; uploads paused by YOUTUBE_UPLOAD=0 (wrong channel) |
| com.goingsocial.syndicate | 12:00 | template only |
| com.goingsocial.cuelinks | 13:00 | template only; don't install until API confirmed |
| com.goingsocial.summary | 22:30 | proposed template (`daily_run --only telegram_queue,summary`) |

Install one: `cp ops/<label>.plist ~/Library/LaunchAgents/ && launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/<label>.plist`
Run now: `launchctl kickstart -k gui/$(id -u)/<label>` · Inspect: `launchctl print gui/$(id -u)/<label>` and `logs/job-<name>.log` · Remove: `launchctl bootout gui/$(id -u) ~/Library/LaunchAgents/<label>.plist`
Mac reliability: laptop sleeps with the lid closed; launchd runs a missed calendar job once on wake. Always-on options (not done, need approval): fix GitHub Actions billing (free minutes for the Python jobs; headless Claude agents would then need a paid API key), or a small VPS (paid).

### Monitoring and recovery
- Logs: `logs/daily-YYYY-MM-DD.log`, `logs/job-<name>.log`, `logs/telegram-post.log`, per-script logs (`logs/<script>.log`).
- Daily report: `reports/daily/YYYY-MM-DD.md`; notification via Telegram DM once the owner sends `/start` to @goingsocialdeals_bot (else macOS notification).
- Retries: HTTP 429/5xx with exponential backoff; daily_run retries each step once; Amazon captchas stop verification and requeue items.
- Idempotency: `data/posted.json`, `data/history/<channel>.json`, `data/videos/manifest.json`, `data/state.json` (merged files, last deploy hash), lock files.

### Checklist (implemented / locally tested / API validated / live)
| Feature | Code | Local tests | API validated | Live |
|---|---|---|---|---|
| Site build, checks, Popular picks, favicon, tracking snippet | ✅ | ✅ | n/a | ✅ deployed 29 Nov |
| Telegram posting (verified, rotation) | ✅ | ✅ dry run | ✅ | ✅ |
| Daily orchestrator | ✅ | ✅ dry run | n/a | ❌ not scheduled |
| Verification + rejection reasons + scoring | ✅ | ✅ | n/a (page check) | runs locally |
| Shorts render | ✅ | ✅ real FFmpeg render 1080×1920 15 s | n/a | ❌ no licensed product images yet |
| YouTube upload | ✅ | ✅ mocked | ✅ real upload endpoint (1 private upload) | private only; paused (wrong channel) |
| Pinterest API pins | ✅ | ✅ mocked + dry run | ❌ trial denied | ❌ (RSS feed is the route) |
| Price watcher + badge + alerts | ✅ | ✅ mocked | ❌ (no PA-API) | ❌ |
| Syndication (Blogger) | ✅ | ✅ mocked + dry run | ❌ | ❌ |
| Cuelinks | adapter | ✅ | ❌ | ❌ |
| Outbound click tracking | ✅ | ✅ headless Chrome | ❌ (no Umami ID) | snippet live, inert |
| Pinterest site claim meta tag | ✅ | — | — | ✅ deployed 29 Nov |
| Pinterest RSS feed (44 products, branded pins) | ✅ | ✅ | ✅ live feed valid, images 200 | ✅ deployed 29 Nov (owner connects it in Pinterest) |

Tests: `python3 -m unittest discover -s tests -v` (20 tests, all external APIs mocked).

---

## Daily operating system (29 Nov 2026, ~02:00) — local, uncommitted

| Piece | File | What it does | Tested |
|---|---|---|---|
| Lifecycle states | `scripts/catalog.py` → `data/catalog.json` | discovered / pending_verification / verified / approved / published / expired / rejected with `status_at`, `source`, history, channels; idempotent `sync` (2nd run = 0 changes). Current: 44 published (site; 6 also on Telegram), 131 pending verification (**131 of the Telegram posts were sent before verification**, flagged `published_unverified`), 30 discovered (EarnKaro, awaiting conversion), 8 rejected | ✅ |
| Telegram drafts | `scripts/telegram_queue.py` → `data/queues/telegram-YYYY-MM-DD.json` | the next 12 posts the approved poster will send (same rotation/format), warning on possible 0%-commission items; nothing sent | ✅ |
| Shorts review | `scripts/shorts_review.py` → `data/videos/review/` | branded render + validation (1080×1920, 14.5–15.5 s, H.264 + audio, >100 KB); skips uploaded/reviewed items; never uploads | ✅ (2 ready; rendered before the latest safe-zone template change, re-render to refresh) |
| Feed check | `scripts/feed_check.py` | RSS 2.0 validity, domain, duplicates; live GET of our feed + 3 images; result in `data/state.json` | ✅ live: 200, 44 items, images 3/3 |
| Daily summary | `scripts/daily_summary.py` → `reports/daily/summary-YYYY-MM-DD.md` | Local / Tested / API verified / Deployed / Published matrix, EarnKaro awaiting-conversion list, next posts, errors, approvals | ✅ |
| Orchestrator | `scripts/daily_run.py` | new steps: catalog, feed_check, telegram_queue, shorts_review, summary; one lock per `--only` subset | ✅ dry run |
| Schedule proposal | `docs/schedule-proposal.md`, `ops/*.plist` | 08:30 discovery+verify, 09:00 site+RSS, 09:00/21:00 price, 09:30 feed check, 10:00 shorts review, 22:30 summary — **not loaded** | plutil ✅ |
| Env template | `.env.example` (names only) | every variable used; `.env`, `.secrets/`, `data/videos/`, logs git-ignored | ✅ |

Tests: `python3 -m unittest discover -s tests -v` → 27 tests, OK (all externals mocked; one real local FFmpeg render).
Secrets to rotate (were pasted in chat): Telegram bot token, YouTube OAuth client secret, Cuelinks password (and Gmail if shared).


---

## Campaign engine + festival/sale intelligence (29 Nov 2026, local, not deployed)
Details: `docs/campaign-engine.md`. Approval phrase to publish the pages: **"Deploy the campaign pages."**
- New: `scripts/campaigns.py`, `data/campaigns.json` (11 campaigns), `data/festivals.json` (12 fixed + 7 rule-based + 26 dated 2027 entries + 3 seasons), `data/retailer-sales.json` (21 events), `tests/test_campaign_engine.py` (17 tests), `docs/campaign-engine.md`.
- Changed: `build_site.py` (campaign landing pages + sitemap), `daily_run.py` (catalog step annotates offers; telegram_queue step writes a campaign queue), `daily_summary.py` (Opportunity Report section), `earnings_report.py` + `data/earnings-log.csv` (campaign column).
- Active today: amazon-black-friday-2026 (sale reported from 27 Nov, end not announced → auto-expires after 30 Nov), 4 evergreen campaigns. Upcoming: Christmas gifting (window opens 4 Dec), Amazon Republic Day (historical pattern only), Maha Shivratri 2027 (6 Mar, verified; window opens 4 Feb), Diwali 2027 (29 Oct, verified). Paused: under-₹499 (needs verified prices). Tracking only: Cyber Monday.
- Local page built: `deals-site/sale-amazon-black-friday.html` (41 products). Not deployed (AUTO_DEPLOY=0).
- Prices/discounts: none shown anywhere (no authorized price source until PA-API).
- Switches at handover: AUTO_DEPLOY=0, AUTO_COMMIT=0, ENABLE_AGENTS=0; YouTube set by main session (YOUTUBE_UPLOAD=0, YT_PRIVACY=private).
- Tests: 44/44 pass (`python3 -m unittest discover -s tests`), `daily_run.py --dry-run` OK, `check_site.py` OK.

## Conversion engine (29 Nov 2026, ~03:00) — local only, not deployed, not committed
- **Sticky Telegram CTA** `deals-site/cta.js`: added by `build_site.py` between `<!-- TGCTA:START/END -->` on every page except `CTA_EXCLUDE` (`privacy.html`). Fixed bottom bar, safe-area inset, pads `<body>` by its height, hidden while a form field has focus (calculator inputs), dismiss = sessionStorage for the session. Events: `telegram_cta_impression/_click/_dismiss`.
- **Under ₹299** `scripts/under299.py` → `deals-site/under-299.html`. Only `price_inr` ≤ 299 with `price_source` pa-api / network-feed / earnkaro (Amazon: pa-api only), `price_verified_at` (or `price_at`) ≤ 48 h old, our affiliate link, not unavailable. `_price_inr` (scraped) is never used. 0 products → no page; 1–2 → noindex, not in sitemap, not linked; ≥3 → sitemap + homepage/footer links. Browser also hides cards older than 48 h. Status: `data/under-299-status.json` (29 Nov: **0 eligible** — 41/41 Amazon products have no verified price).
  - To get products on it: convert the Meesho/Flipkart items in `data/candidates/earnkaro-to-convert.json` to EarnKaro links and add them to `data/products.json` with `price_inr`, `price_source: "earnkaro"`, `price_verified_at` (time you saw the price). Or PA-API prices after 3 sales.
- **Card offers** `data/bank-offers.json` + `scripts/bank_offers.py`, injected into `bank-offer-calculator.html` between `<!-- BANK_OFFERS:START/END -->`. Only `status: verified`, unexpired, with official `source_url` + `last_verified` are shown; comparison ranks by the shopper's saving only. `affiliate_url` stays null unless the owner adds one. Research: `python3 scripts/research_bank_offers.py` (isolated WebSearch/WebFetch-only agent + preflight; then the script itself fetches the official page and marks "verified" only if bank, figure and end date are on it). `--merge` copies results into `data/bank-offers.json`.
- **Events** (track.js → `window.gsTrack` → Umami if configured): outbound, telegram_cta_*, under299_product_click, under299_share, bank_offer_calculator_use (amount band only), bank_offer_affiliate_click.
- Fixed: analytics snippet is now injected after campaign/trending pages are written (they were missing track.js).
- Tests: `tests/test_conversion_engine.py`. `check_site.py` also enforces deal-card price sources, under-299 noindex rule, CTA exclusion and verified-only offers.
