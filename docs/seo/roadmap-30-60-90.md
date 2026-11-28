# Organic growth roadmap: 30 / 60 / 90 days (from 29 Nov 2026)

No traffic numbers are promised. Each phase ends with a check against real data (Search Console, Umami, Associates reports), and the next phase adapts to it.

## Days 1–30: foundations and measurement

- Technical: deploy the redesign (search, filters, images, structured data) once approved; check_site clean; sitemap lists only indexable pages; noindex search and thin product pages (`architecture.md`).
- Search Console API connected; first `seo_gsc_report.py` run; sitemap resubmitted; new pages submitted for indexing.
- Umami analytics live with events; per-channel Amazon tracking IDs.
- Content: housewarming/wedding gift guide and mixer-grinder guide (top 2 outlines in `architecture.md`); Shiva guide FAQ; power-bank section.
- Category pages: unique intros and links to their guides.
- Exit check: pages indexed? Any impressions? Outbound click rate per page?

## Days 31–60: build on real demand

- Write the next guides from `architecture.md` (Buddha statue, car dashboard idols, hair dryers, gifts for men), but **reorder by Search Console impressions**, not by our guess.
- Comparison content only where GSC or autocomplete shows "vs" queries for products we actually list.
- Internal-linking pass: every guide ↔ category ↔ related guide; fix orphans.
- First CTR loop (`ctr-process.md`) on pages with ≥100 impressions and CTR <2%.
- Refresh guides that rank 8–20 (striking distance) with better sections, not more words.
- If verified prices arrive (Creators API after ~10 sales/30 days, or network feeds): budget pages and the Under ₹299 page become possible.

## Days 61–90: double down, prune

- Expand clusters that earn impressions and outbound clicks; stop investing in ones that don't.
- Identify categories with the best outbound CTR and (from Associates reports) actual conversions; add products there.
- Merge or noindex pages with zero impressions after 90 days.
- Measure revenue per outbound click by page and channel (`seo_daily_report.py`), and shift effort to the best ones.

## Measurement setup

**Umami Cloud (free Hobby plan):**
1. Sign up at cloud.umami.is and add a website: `goingsocial-deals.netlify.app`.
2. Copy the Website ID into `.env` as `ANALYTICS_UMAMI_WEBSITE_ID=` (the name build_site already reads). The next build adds the script to every page; `track.js` sends events through it.
3. For the daily report: Umami Settings → API keys → create one → `.env` as `UMAMI_API_KEY=`.
4. Deploy, then confirm events appear in Umami.

**Events sent today** (no personal data):
- `track.js`: `outbound`, `telegram_cta_impression`, `telegram_cta_click`, `telegram_cta_dismiss`, `under299_product_click`, `under299_share`, `bank_offer_calculator_use`, `bank_offer_affiliate_click`
- Redesigned `site.js` (website agent, in progress): `search_used`, `search_result_clicked`, `filter_applied`, `sort_changed`, `product_card_clicked`, `product_detail_viewed`, `affiliate_outbound_clicked`, `wishlist_added`, `collection_clicked`, `theme_toggle`

Note: `outbound` and `affiliate_outbound_clicked` both mean an outbound store click. The daily report uses the larger of the two to avoid double counting; ideally only one fires per click.

**Conversion truth:** an outbound click is not a sale. Orders, commission (pending/approved/paid) and conversion come only from the Amazon Associates and network reports. Copy them monthly into `data/earnings-log.csv` (per tracking ID) so the daily report can compute revenue per outbound click.
