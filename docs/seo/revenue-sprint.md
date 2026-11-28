# ₹3,00,000 in 30 days: the math, the gap, and what moves revenue soonest (29 Nov 2026)

> **Update 29 Nov 2026:** target date moved to **28 Feb 2027** (secondary 1 Feb 2027). The live numbers now come from `scripts/revenue_model.py` → `reports/revenue-model-<date>.md` (official Nov 2026 fee schedule, 91 days → ₹3,297/day; base scenario ≈103 orders/day ≈2,062 outbound clicks/day ≈8,250 visitors/day — all estimates/assumptions, labelled there). Commission earned in a month is paid ~60 days after month end, so commission earned by February is paid around April. Figures below are the original 30-day analysis.


Labels: **actual** = measured data; **assumption** = a labelled input you can replace with real numbers later; **derived** = calculated from the two. Nothing here is a projection or a promise.

## 1. Target

- ₹3,00,000 commission in 30 days = **₹10,000 commission per day** (derived).
- Commission, not sales: on Amazon India we earn a percentage of qualifying orders, and only after the returns window. Pending is not cash.

## 2. Average commission per order

**Blended rate from our catalog (derived):** 41 verified products, equally weighted, with the Amazon India category rates already in the repo (`scripts/daily_run.py` COMMISSION map, `reports/revenue-model.md`):

| Category | Products | Rate used |
|---|---|---|
| Home & Kitchen | 12 | 3.2% |
| Electronics | 8 | 2.24% (earphones under ₹3,000 pay 0%; removed from the catalog) |
| Home Decor | 8 | 3.61% |
| Personal Care | 5 | 5.0% (repo value; confirm on the Associates fee page) |
| Shiva Paintings | 4 | 5.0% |
| Car Dashboard Idols | 3 | 5.0% |
| Keychains | 1 | 5.0% |
| **Blended (equal weight)** | 41 | **3.66%** |

Notes:
- Equal weighting is an **assumption**: real orders will skew toward whatever sells.
- The Amazon cookie lasts **24 hours** and commission applies to the **whole cart** bought in that window, at each item's own category rate. So the average order value (AOV) below includes other items people add.
- **AOV is an assumption**: we can't publish or verify Amazon prices yet, so there is no measured AOV.

## 3. Scenarios

| | Conservative | Base | Optimistic |
|---|---|---|---|
| Blended commission rate (assumption) | 3.0% | 3.66% (catalog mix) | 5.0% (devotional/personal-care heavy) |
| AOV incl. cart (assumption) | ₹600 | ₹800 | ₹1,000 |
| **Commission per order** (derived) | ₹18 | ₹29.3 | ₹50 |
| Orders needed per day (derived) | 556 | 342 | 200 |
| Orders needed in 30 days | 16,667 | 10,246 | 6,000 |
| Click → order conversion (assumption) | 1.5% | 2% | 3% |
| **Outbound clicks needed per day** (derived) | 37,037 | 17,077 | 6,667 |
| Outbound clicks in 30 days | 11.1 lakh | 5.1 lakh | 2 lakh |
| Visitor → outbound click rate (assumption) | 15% | 25% | 35% |
| **Visitors needed per day** (derived) | 2,46,914 | 68,306 | 19,048 |
| Visitors in 30 days | 74 lakh | 20.5 lakh | 5.7 lakh |

## 4. Where we actually are (actual data only)

| Metric | Value | Source |
|---|---|---|
| Amazon outbound clicks, November (all channels) | 16 (≈0.5/day) | `data/earnings-log.csv`, Associates dashboard 28 Nov |
| Amazon orders / commission | 0 / ₹0 | same |
| EarnKaro | ₹30 "profit", likely a signup bonus (unverified) | same |
| Telegram subscribers | 2 | owner's screenshot, 29 Nov |
| Website visitors, outbound clicks | unavailable: no analytics connected | `scripts/seo_daily_report.py` |
| Organic search clicks/impressions | unavailable: Search Console API not connected | same |

**The gap, plainly:** the base scenario needs ~17,000 outbound clicks a day. We have about 0.5 a day, roughly 30,000× less. ₹3 lakh in the next 30 days is **not reachable** from this base through SEO: new pages on a `*.netlify.app` subdomain typically take months to earn steady search traffic, and we have no audience large enough to send 17,000 clicks a day. Saying otherwise would be a fabricated projection.

What is realistic to aim for in 30 days: the first **3 qualifying Amazon sales** (needed within 180 days of signup to keep the Associates account), working measurement, and the first organic impressions.

## 5. Levers that can move revenue soonest

| Lever | Why it matters | When it can pay |
|---|---|---|
| **3 qualifying Amazon sales** | Without them, the Associates account closes at the 180-day review. | Days. The Formless Realm devotional audience (1,566 followers) plus Telegram is the fastest route. |
| **~10 sales in 30 days → Creators API** | Unlocks real product photos and prices: better cards, budget pages, Under ₹299, price-drop alerts. | Weeks. |
| **Distribution we own** | Telegram (now with real Amazon photo previews), Pinterest RSS (connected 29 Nov, 41 pins), YouTube Shorts (after channel verification). | Days to weeks; doesn't depend on Google ranking. |
| **Existing pages + 2 new guides** | Housewarming/wedding gifts (wedding season) and the mixer-grinder guide match real autocomplete demand. | 4–12 weeks for search traffic. |
| **Higher commission per order** | Devotional and personal care at 5% vs electronics at 2.24%. Networks (EarnKaro, Meesho) have their own rates: use the rates shown in your dashboard, not ours. | Immediate on any sale. |
| **Higher-ticket items** | Commission per order scales with AOV (mixer grinders, smartwatches, large paintings). | Immediate on any sale. |
| **Custom domain** (if you own one) | More trust and click-through than `*.netlify.app`; ranking signals stay with your own domain long term. | Weeks; set it up early because SEO history builds on the domain. |
| **Measurement** | Umami + Search Console + per-channel tracking IDs show which lever works. | Immediately after setup. |

## 6. 30-day action plan

| # | Task | Impact | Evidence | Effort | Priority | Depends on | Success metric |
|---|---|---|---|---|---|---|---|
| 1 | Connect Umami (free Hobby) and an API key | High (measurement) | No outbound data today | 20 min (owner) | P1 | Owner account | Daily report shows outbound clicks as "actual" |
| 2 | Create per-channel Amazon tracking IDs (web, Telegram, Pinterest, YouTube) | High (attribution) | 16 November clicks can't be split by channel | 10 min (owner) | P1 | Associates dashboard | Associates report split by tag |
| 3 | Connect the Search Console API (`gsc_oauth_setup.py`) | Medium | No organic data visible | 15 min (owner) | P1 | Enable API in the Cloud project | GSC report status "ok" |
| 4 | Deploy the current site improvements (images, Telegram bar, search/filters when ready) | High | Live site still has the old cards | Owner approval | P1 | "Deploy the campaign pages." | Live pages pass check_site |
| 5 | Push devotional picks to the Formless Realm audience (bio link to Telegram/site, stories) | High (first 3 sales) | 1,566 followers in the devotional niche | Ongoing, manual | P1 | Owner | Amazon orders ≥3 |
| 6 | Write the housewarming/wedding gift guide | Medium | Cluster `housewarming-gifts` (autocomplete) + wedding season | 1 day | P1 | Website agent's templates | Indexed; impressions in GSC within 4 weeks |
| 7 | Write the mixer-grinder guide | Medium | Cluster `mixer-grinder` | 1 day | P2 | Listing facts confirmed | Indexed; impressions |
| 8 | Buddha statue and car-dashboard-idol guides | Medium | Clusters incl. Hinglish queries | 1 day each | P2 | — | Indexed; impressions |
| 9 | Expand Shiva guide FAQ (vastu) and add a power-bank "how to choose" section | Low–Medium | `shiva-painting-vastu`, `power-bank` clusters | 2 h | P2 | — | Impressions for those queries |
| 10 | YouTube Shorts daily (after channel verification) | Medium | Product Shorts render and pass checks | Owner setup | P2 | Re-auth + API audit | Public Shorts with URLs; views |
| 11 | Pinterest: watch RSS pins; optional manual SiteStripe pins with real photos | Medium | RSS connected 29 Nov | 15 min/week | P2 | — | Pin impressions and outbound clicks |
| 12 | Resubmit sitemap and request indexing for new guides | Low | Standard after deploy | 10 min | P2 | Task 4 | Pages show as indexed |
| 13 | Decide on a custom domain | Medium (long term) | Trust/CTR on a subdomain | Owner decision | P3 | Owner owns a domain | Domain live with HTTPS + 301 from netlify.app |
| 14 | Monthly CTR loop (`ctr-process.md`) | Medium | Needs 4 weeks of GSC data | 2 h/month | P3 | Task 3 | CTR up on changed pages |

Review the plan weekly against `docs/seo/daily/<date>.md`. Replace every assumption in section 3 with measured values as soon as the first orders arrive (real AOV, real conversion).
