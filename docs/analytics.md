# Analytics and private data (29 Nov 2026)

## GA4 (website behaviour)
- Tag: GTM-W64LKZMV → GA4 G-W5QDSLC8MR, property **566100170** (`data/analytics.json`). Consent-gated: GA4 only
  counts visitors who accept the consent bar, so all GA4 numbers are a lower bound.
- Events we send (track.js `gsTrack`): `affiliate_outbound_clicked` (every store click, mark as key event in GA4),
  `product_card_clicked`, coupon events (`coupon_view/copy/reveal/get_deal`), `ig_landing_view`, `ig_category_click`.
- **Reading GA4 back (Data API)** — `scripts/ga4_report.py` (runReport, read-only). One-time setup:
  1. Google Cloud project 745154371431 → APIs & Services → enable **Google Analytics Data API** (done 29 Nov).
  2. `cd ~/GoingSocial/affiliate-agent && python3 scripts/ga4_oauth_setup.py` → sign in with the Google account
     that can view the GA4 property → it saves `GA4_REFRESH_TOKEN` and `GA4_PROPERTY_ID` to `.env`.
  3. `bash scripts/cutover.sh secrets` (copies them into the encrypted cloud secret).
  Without the token every GA4 consumer shows "GA4 not connected" — never invented numbers.

## Instagram link-in-bio
- Page: `https://goingsocial-deals.netlify.app/ig.html?utm_source=instagram&utm_medium=social&utm_campaign=devotional_products`
  (noindex, not in the sitemap). Amazon links use the Instagram tracking ID **goingsocialig-21**
  (`data/tracking-ids.json` / `AMAZON_TAG_INSTAGRAM`).

## Amazon Associates (no API)
- Download reports in Associates Central (Orders / Earnings / Tracking ID summary, CSV) into
  `data/private/amazon-imports/` (or the old `data/revenue/imports/`, now git-ignored), then
  `python3 scripts/associates_import.py` (the daily run does it too). Files are deduplicated by hash; a re-download
  of the same period replaces it. Amazon reports are per **tracking ID** (web / telegram / youtube / instagram),
  never per page or post.

## Private business data
- Revenue, commission and imported reports live in `data/private/` and `reports/private/` (git-ignored; the
  repository is public). The cloud reads them from `data/secure/private-bundle.enc` — AES-256-GCM, key
  `PRIVATE_DATA_KEY` (falls back to `ADMIN_DASH_PASSWORD`). `scripts/private_store.py restore|sync`; the daily run
  restores at start and re-encrypts at the end. They are shown only in the encrypted owner dashboard.
