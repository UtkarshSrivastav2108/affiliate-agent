---
name: seo-conversion-analysis
description: Analyze the Going Social Deals visitor journey from organic landing to product discovery, product interaction, affiliate outbound click and (where Associates reports show it) merchant purchase - finding drop-off points from GSC, Umami events (track.js) and Amazon Associates exports, without treating outbound clicks as sales. Use when asked about conversions, click-through to Amazon, which pages earn, revenue per click, funnel drop-off, or why traffic isn't turning into commissions.
---

# seo-conversion-analysis

Read `../seo-site-audit/references/going-social-context.md` first.

## Data (state what's connected before analysing)
| Stage | Source | Status check |
|---|---|---|
| Organic landing | GSC clicks per page (seo-search-console) | `GSC_REFRESH_TOKEN` set or CSV supplied |
| Discovery + interaction | Umami events from `deals-site/track.js` (`outbound`, `affiliate_outbound_clicked`, `search_used`, `filter_applied`, `product_card_clicked`, `product_detail_viewed`, `telegram_cta_*`, …) | `ANALYTICS_UMAMI_WEBSITE_ID` set + deployed; read event names from track.js, don't assume |
| Outbound click | Umami outbound events; Associates "clicks" per tracking ID | — |
| Purchase / commission | Amazon Associates report export → `data/earnings-log.csv` (`scripts/earnings_report.py`) | Owner exports manually |
Missing stage → "unknown", and the funnel stops there.

## Steps
1. Build the funnel per landing page / category for one date range: sessions → product interactions →
   outbound clicks → (Associates) ordered items → commission.
2. Compute only ratios whose inputs exist: outbound CTR = outbound clicks / page views; earnings per
   outbound click = commission / Associates clicks (same tag + period). Say when tags mix channels
   (web vs Telegram) — per-channel tags (`AMAZON_TAG_WEB`, `AMAZON_TAG_TELEGRAM`) are needed to separate.
3. Find drop-offs: high-landing pages with low outbound CTR (card clarity, CTA, relevance), categories
   with clicks but no orders (low-intent traffic or 0% commission items, e.g. earphones on Amazon India),
   search queries with no results.
4. Recommend UX/content fixes tied to the drop-off, each with the metric that should move.

## Output
`reports/seo/conversion-<date>.md`: funnel table with sources and dates, drop-offs, fixes, data gaps.

## Success metric
Measured outbound CTR and earnings per click on fixed pages, before vs after (same window length).

## Guardrails
An outbound click is not a purchase; never invent conversion rates, AOV or commission. Full list in
the shared context file.
