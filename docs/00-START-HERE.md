# Going Social Deals: start here

The single reference for this project. Detailed status lives in `STATUS.md`; this page is the map.

## Where everything is
```
~/GoingSocial/affiliate-agent/          ← the whole system (git: UtkarshSrivastav2108/affiliate-agent, private)
├── deals-site/        the website that Netlify serves (goingsocial-deals.netlify.app)
│   ├── index.html, picks.html, devotional.html, home-decor.html, electronics.html, home-kitchen.html,
│   │   grooming.html, car.html, privacy.html          (category pages are generated)
│   ├── sale-*.html    campaign landing pages (only while a campaign is active; local until approved)
│   ├── guides/        buyer guides            bank-offer-calculator.html, fake-discount-guide.html
│   ├── feed.xml       Pinterest RSS feed      pins/p/   branded pin images (one per product)
│   ├── sitemap.xml, robots.txt, llms.txt, track.js (click events), favicon/icon files
│   └── google…html    Search Console verification (never delete)
├── data/              products.json (verified, live) · catalog.json (offer DB + lifecycle) · posted.json (Telegram)
│                      campaigns.json · festivals.json · retailer-sales.json (campaign engine) · performance.json (real numbers, optional)
│                      candidates/ (to verify, EarnKaro batches) · history/ (YouTube, Pinterest, deletions)
│                      archived-products.json · earnings-log.csv · state.json · videos/ (Shorts, git-ignored)
├── scripts/           everything that runs (see table below)
├── skills/            how-to playbooks (deal hunting, SEO guides, Shorts, Reddit drafting, publishing)
├── agents/            prompts for headless Claude agents (OFF: see "Agents" below)
├── docs/              this file, architecture, schedule, Reddit workflow
├── research/          market + commission research, Reddit/community database, global strategy
├── reports/           revenue model, next steps, daily/ reports
├── content/           daily social drafts, Pinterest pin packs
├── brand/             gs logo, YouTube banner, app icon
├── ops/               launchd job definitions (copied into ~/Library/LaunchAgents when installed)
├── tests/             python3 -m unittest discover -s tests
├── .env               all keys and switches (git-ignored; template: .env.example)
└── .secrets/          OAuth client JSON (git-ignored)
```
Logo files for upload: `~/GoingSocial/affiliate-agent/brand/upload-assets/`.

## What runs by itself (launchd, IST; Mac must be awake or it runs on wake)
| Time | Job | Does |
|---|---|---|
| 08:00, 11:00, 14:00, 17:00, 20:00, 23:00 | telegram-post | 2 verified products to @goingsocial |
| 08:30 | discovery | merge + verify next batch from the queue (stops on Amazon captchas) |
| 09:00 | daily | rebuild site + feed, checks, deploy if changed (AUTO_DEPLOY=1), git backup (AUTO_COMMIT=1) |
| 09:30 | feed-check | validates local + live feed.xml |
| 11:00, 18:00 | youtube-upload | 1 branded Short each to "Going Social Deals" (YT_PRIVACY in .env) |
| 22:30 | summary | daily report → reports/daily/ |
Logs: `logs/job-<name>.log`, `logs/telegram-post.log`. Commands: `launchctl list | grep goingsocial`.

## Main scripts
| Script | Use |
|---|---|
| `verify_asins.py in.json out.json 3.5` | check Amazon products (live, rating, internal price/availability, 0% flag) |
| `build_site.py` → `build_feed.py` → `check_site.py` | build pages, feed, run all checks (also: Telegram CTA, under-₹299 page, verified card offers) |
| `research_bank_offers.py [--no-agent] [--merge]` | manual: find card offers (isolated web-only agent), confirm on official pages, merge into `data/bank-offers.json` |
| `bank_offers.py` | list which card offers are shown/hidden and why |
| `daily_run.py [--dry-run] [--only steps]` | the daily pipeline |
| `telegram_post.py --count N [--dry-run]` | post next verified products |
| `auto_video_shorts.py --mode branded --limit 1 [--upload]` | render (and upload) a Short |
| `youtube_oauth_setup.py` | refresh YouTube login (needed about weekly while the Google app is in Testing) |
| `youtube_channel_setup.py --check/--apply` | channel banner/description via API (needs manage scope) |
| `catalog.py sync/report`, `telegram_queue.py`, `daily_summary.py`, `feed_check.py` | status layers and reports |
| `cleanup_unverified_posts.py [--apply]` | remove Telegram posts of products that failed verification |
| `earnings_report.py` | EPC/conversion from data/earnings-log.csv (incl. per campaign) |
| `campaigns.py status/report/annotate/queue/timeline/upcoming` | campaign engine, festival & sale intelligence, Opportunity Report (see docs/campaign-engine.md) |

## Accounts
Amazon tag `formlessrealm-21` · EarnKaro user 5819537 · Netlify project goingsocial-deals · Search Console + Pinterest site claim done · YouTube channel "Going Social Deals" (@goingsocialdeals, Google project 745154371431) · Telegram @goingsocial via @goingsocialdeals_bot · Pinterest business profile pinterest.com/infogoingsocial: API denied, so pins come from the RSS feed (connected, auto-pins daily; guides only, with licensed topic photos) · Cuelinks login blocked.

## Rules that keep the accounts safe
- No Amazon prices/images published until PA-API (after 3 sales). Every page/post has an affiliate disclosure.
- No automated posting into other people's communities; drafts only.
- Products need 3.5★+, available, not 0% commission. Amazon captchas = stop and retry later.
- Never click/buy through our own links. Secrets only in `.env`.

## Agents
Headless Claude agents (product research, guides, social drafts) are built but OFF (`ENABLE_AGENTS=0`): on this Mac their file permissions were not enforced in tests (they could write into the project and read `.env`), which is unsafe for agents that read web pages. Research happens in supervised Claude sessions instead.

## Owner to-do (open)
Amazon Associates: website list + channel tracking IDs · EarnKaro: convert `data/candidates/earnkaro-batches.md` · rotate exposed secrets (Telegram bot token, YouTube client secret, Cuelinks password) · Google API audit for public Shorts.
