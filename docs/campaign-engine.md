# Campaign engine + festival & retail-sale intelligence

One system: `scripts/campaigns.py` over four data files. Built 29 Nov 2026; local only until the owner says **"Deploy the campaign pages."**

## Data
| File | What | Rules |
|---|---|---|
| `data/festivals.json` | India + global calendar. `fixed` (same date every year), `rules` (Mother's/Father's Day, Black Friday, Cyber Monday, Easter/Good Friday — computed for any year), `dated` (lunar/religious dates per year with a source), `seasons` (wedding, back-to-school) | Status: **fixed/computed**, **verified** (official: DoPT holiday list O.M. 16.07.2026, Drikpanchang), **reported** (several calendars agree), **predicted** (unconfirmed/conflicting). Dated entries cover Jan–Nov 2027; lunar dates are never copied into another year. |
| `data/retailer-sales.json` | Amazon, Flipkart, Myntra, Nykaa, AJIO, Tata CLiQ, Croma, Meesho events | Confidence: **confirmed / reported / expected / historical_pattern / cancelled / completed**, source URL, last verified. Dates null unless a source gives them. No discounts/coupons/bank offers stored. Only confirmed/reported sales with a start date can be active. |
| `data/campaigns.json` | Campaigns (retail_sale, festival, evergreen) with retailers, categories, channels, priority, page slug, daily limits, cooldowns | Status computed every run: upcoming / active / expired / paused (override). |
| `data/catalog.json` | Offer database (one record per product; lifecycle states from `catalog.py`) + `offer` block written by `campaigns.py annotate` | Fields: offer_id (stable identity: `amzn:<ASIN>` or normalised URL), name, category, retailer, affiliate source/URL, source URL, price_current/original/discount (**null unless PA-API/network feed**), rating, review_count, availability, verified_at, expiry, campaign_ids, content_status, last_published_at per channel, clicks/orders/commission (from `data/performance.json` only). |
| `data/history/publish-log.json` | Every publish event (channel, product, campaign, URL, content hash, time) for future publishers | Feeds cooldowns + duplicate detection. |
| `data/performance.json` (optional) | Real per-product clicks/orders/commission from network reports | Drives the EPC part of scoring and the revenue section. Never estimated. |

## Logic
- **Status:** retail campaigns follow their sale (active only for confirmed/reported dates; `expected_end` lets a reported sale with no announced end expire on its own). Festival campaigns are active from `window_days_before` until the event ends. Evergreen campaigns are always active. `under-499` is paused: price bands need verified prices.
- **Membership:** verified products (3.5★+, available, our link, not 0% commission) whose category and store match the campaign.
- **Scoring:** `daily_run.score` (commission rate, audience fit, rating/reviews, price band) + campaign priority × 0.1 + EPC boost from real performance (capped).
- **Selection (`select`)**: highest-priority active campaigns first, round-robin, per-campaign cap = its daily limit for the channel, skipping anything blocked by:
- **Cooldowns:** same product on a channel within 7 days, same URL, same content (hash), campaign cooldown (configurable), minimum gap between posts on a channel (2 h), channel daily limit. Per channel (Telegram history doesn't block Pinterest).
- **Prep timeline:** T-60 research/config · T-30 products, keywords, price history · T-14 landing page + drafts (blocked if no verified offers) · T-7 verify announcement + links · T-3 recheck availability · T0 live · T+1 report.
- **Landing pages:** `build_site.py` writes a page for each active campaign with a page slug and ≥ 4 verified products (`deals-site/sale-*.html`, festival pages like `maha-shivratri.html` when their window opens); removes the page when the campaign is no longer active; adds it to the sitemap. No prices or discounts.
- **Opportunity report:** appended to `reports/daily/summary-YYYY-MM-DD.md` by the 22:30 summary job (also `python3 scripts/campaigns.py report`).

## Hooks (no new launchd jobs)
- 08:30 discovery → `catalog` step runs `catalog.py sync` + `campaigns.py annotate`.
- 09:00 daily → `build` step builds campaign pages and feed (deploy only if AUTO_DEPLOY=1; currently 0).
- 22:30 summary → `telegram_queue` step also writes `data/queues/campaign-telegram-YYYY-MM-DD.json` (prepare-only); summary includes the Opportunity Report.
- For other modules: `campaigns.upcoming_categories(days)` / `python3 scripts/campaigns.py upcoming --days 30`.

## Attribution plan (clicks → orders → commission per campaign and channel)
1. **Amazon tracking IDs** (Associates Central → Manage Tracking IDs, free): one per channel (`AMAZON_TAG_WEB`, `AMAZON_TAG_TELEGRAM`, `AMAZON_TAG_PINTEREST`, `AMAZON_TAG_YOUTUBE`) and optionally per big campaign (`AMAZON_TAG_<CAMPAIGN_ID>`, e.g. `AMAZON_TAG_MAHA_SHIVRATRI_2027`). Campaign pages already use the campaign tag when it exists. Amazon's report by tracking ID is the source of truth for orders and commission.
2. **UTM** on links into the site (Telegram `utm_source=telegram`, Pinterest `utm_source=pinterest&utm_medium=rss`, YouTube `utm_source=youtube`).
3. **track.js** sends outbound-click events (store, product, category, page, source) to Umami once `ANALYTICS_UMAMI_WEBSITE_ID` is set.
4. **Reports:** enter monthly network numbers in `data/earnings-log.csv` (now has a `campaign` column); `earnings_report.py` prints campaign-level conversion and EPC. Per-product numbers go in `data/performance.json` to drive scoring.
