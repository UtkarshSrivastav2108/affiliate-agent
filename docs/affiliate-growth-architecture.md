# Affiliate growth architecture

How Going Social turns product demand into affiliate revenue, and which parts run automatically versus need the owner's approval. Stack: static HTML (`deals-site/`) on Netlify, Python standard-library scripts, Telegram Bot API, launchd on the owner's Mac (GitHub Actions as the intended scheduler once billing is fixed). No paid tools.

## Flow
```
Demand discovery ──► Product selection ──► Verification ──► Content ──► Distribution ──► Measurement
(Reddit/Google/IG)   (high-ticket-finder)   (verify_asins)   (site,     (site, Telegram,   (track.js, channel
                                                              guides,    Instagram, manual   tags, earnings log)
                                                              reels)     Reddit replies)
```

## Modules
| Module | Input | Output | Schedule | Human approval | Failure handling | Compliance limits |
|---|---|---|---|---|---|---|
| Demand discovery (`docs/reddit-monitoring-workflow.md`, `research/reddit-search-query-library.md`) | search queries, manual thread URLs | `research/reddit-thread-opportunities.md`, content ideas | weekly + ad hoc | owner picks threads | blocked pages → mark unverified | web search + individual public pages only; no Reddit scraping, no auto-posting |
| Opportunity scoring (`skills/high-ticket-finder.md`) | research file, products | `reports/opportunities-*.md` | weekly | **yes**, before adding products | unknown commission → score 0 | no bulk store scraping |
| Product discovery | category briefs | candidate JSON | as needed | — | — | ASINs only from real URLs |
| Verification (`scripts/verify_asins.py`) | candidate JSON | rated JSON (+ internal `_price_inr`, `_available`, `_commission_note`) | after discovery, one run at a time | — | 3 captchas → stop, write `*-pending.json`, retry hours later | ~6 s between requests; prices never published |
| Site build (`scripts/build_site.py`) | `data/products.json` | category pages, picks, devotional, homepage Popular picks, sitemap, robots, analytics snippet | on change | — | — | no prices/ratings/Amazon images; `rel=sponsored`; disclosure |
| Site checks (`scripts/check_site.py`) | `deals-site/` | pass/fail | before every deploy | — | exit 1 on any error | tag, disclosure, broken links, prices in cards, sitemap |
| Deploy | `deals-site/` | live site | ≤1-2/day (Netlify credits) | **yes** | redeploy previous commit | — |
| Telegram (`scripts/telegram_post.py`) | verified products | 2 posts per run, category rotation | 08/11/14/17/20/23 IST (launchd) | **yes** for schedule changes | error → stop run; posted list prevents duplicates | `#ad · affiliate link`; no prices |
| Instagram (Formless Realm) | devotional picks | reels/captions (drafts) | daily, manual | **yes**, owner posts | — | disclosure; keep art brand separate from general deals |
| Reddit / forums (`skills/reddit-forum-outreach.md`) | thread URL | draft reply + rule check | 3-5/day max | **yes**, owner posts by hand | rule unclear → no link | never automated, disclose affiliation |
| Measurement | clicks, network reports | `data/earnings-log.csv`, `scripts/earnings_report.py` | monthly (weekly once sales start) | owner enters numbers | — | no personal data; Umami optional |

## Measurement design
1. **Amazon tracking ID per channel** (owner creates in Associates Central → Manage Tracking IDs, free, up to 100): suggested `AMAZON_TAG_WEB`, `AMAZON_TAG_TELEGRAM`, plus one for Instagram used in the Linktree/bio if needed. Put them in `.env` (and GitHub Secrets). `build_site.py` and `telegram_post.py` already use them when present, else fall back to `formlessrealm-21`. Amazon's report then shows clicks, orders and earnings per channel: the only reliable conversion data we can get.
2. **Outbound-click events**: `deals-site/track.js` (loaded on every page by `build_site.py`) sends `outbound` events with store, product ID, category, page and source to **Umami Cloud** (free Hobby plan) when `ANALYTICS_UMAMI_WEBSITE_ID` is set in `.env`; inert otherwise. Umami also gives page views and referrers.
3. **Source attribution**: Telegram post links to the site carry `utm_source=telegram&utm_medium=post`; Instagram bio link should use `?utm_source=instagram`. `track.js` remembers the source for the session.
4. **Revenue**: `data/earnings-log.csv` keeps clicks, orders, gross sales, pending, approved and paid separately per network/tag; `scripts/earnings_report.py` prints conversion and EPC. Only "paid" counts as cash.

## Network integration status
| Network | Status | Integration |
|---|---|---|
| Amazon Associates India | active, tag `formlessrealm-21` | links built in code |
| Wishlink | active (owner's links) | `store: "wishlink"` + URL |
| EarnKaro | active (user 5819537); "Make Links" works (fktr.in, myntr.it via linkredirect.in) | manual link conversion; no API assumed; store links in `data/store-links.json` |
| Cuelinks | account exists, login blocked | API key would allow automation |
| Amazon PA-API | locked until 3 sales | would allow live prices/images |

## Open decisions (owner)
- Deploy pending local changes (Popular picks, tracking snippet, favicon tags in templates).
- Create channel tracking IDs; optionally create a free Umami Cloud site.
- Fix GitHub billing → move schedule from launchd to Actions.
