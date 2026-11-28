# Going Social Deals: status and handover

Last updated: 29 Nov 2026. Read this first in any new session.

## Goal
Fully automated Amazon affiliate engine on channels we own. First target: 3 qualifying Amazon sales (needed within 180 days of Associates signup, or the account closes).

## Where everything lives
| What | Where |
|---|---|
| Project folder (all code + data) | `~/Downloads/Personal/Apps/affiliate-agent/` |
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
