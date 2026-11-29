# Analytics and private data (29 Nov 2026)

## GA4 (website behaviour)
- Tag: GTM-W64LKZMV → GA4 G-W5QDSLC8MR, property **566100170** (`data/analytics.json`). Consent-gated: GA4 only
  counts visitors who accept the consent bar, so all GA4 numbers are a lower bound.
- GA4 event names (since 29 Nov 2026; track.js maps the site's internal names, one GA4 event per interaction):
  `affiliate_click` (every store click incl. `/go/` coupon redirects — **mark as key event in GA4**; params item_id,
  merchant, affiliate_network, affiliate_tag, link_placement, item_category, page_location), `view_item` (product
  page), `select_item` (card / search-result click), `search` (query length only, never the text), `view_category`
  (category page), `view_deal` (coupon card seen), plus `coupon_copy/reveal/get_deal`, `ig_landing_view`,
  `ig_category_click`. Earlier name `affiliate_outbound_clicked` is still counted by ga4_report.py.
- Google tags load only on the production host (goingsocial-deals.netlify.app), never on deploy previews/localhost.
- Health: the encrypted admin dashboard has an "SEO & analytics health" section (scripts/seo_health.py): Google's own
  index status of every sitemap URL (URL Inspection API, refreshed in the morning seo_report step), indexable/noindex
  counts, canonical/sitemap issues, Search Console clicks/impressions, GA4 (when connected) and tracking checks.
  Unavailable data shows "Not connected" / "No data available", never zeros.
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
