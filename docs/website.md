# Website (deals-site) — design system & build

- Generator: `scripts/build_site.py` (+ `scripts/site_layout.py` shared head/header/nav/footer, `scripts/product_images.py` images).
- Assets: `deals-site/assets/site.css` (tokens light/dark, components) and `site.js` (theme, search, filters/sort/URL state,
  saved, recently viewed, share, back-to-top, events). Pure logic tested with `node --test tests/js/site.test.mjs`.
- Pages: home, picks, category pages, trending, campaigns, `p/<ASIN>.html` (noindex,follow until ~150 words own content,
  `INDEX_PRODUCT_PAGES`), `search.html`/`saved.html` (noindex), guides hub, about (method + contact form), affiliate
  disclosure, terms; hand-written pages get the shared layout via markers (`GSHEAD`, `GSHEADER`, `GSFOOTER`).
- Data honesty: no Amazon prices/ratings/images unless from Amazon's API; price filter/sort and price display appear only
  with fresh authorized prices; brands only from `data/brands.json`; "Newest" only when added dates differ.
- Config-gated: newsletter form (`NEWSLETTER_FORM_URL` or `BREVO_FORM_ACTION_URL`, optional `NEWSLETTER_LISTS="Label=id,..."`),
  web push (`ONESIGNAL_APP_ID`) — not rendered when unset.
- Checks: `scripts/check_site.py` (layout, canonical, JSON-LD forbidden keys, duplicate titles, search index, images,
  forms/push gating, sitemap vs noindex). Cache headers: `deals-site/_headers`.

## Homepage banners and social cards (owner images)
- Put images in `~/Downloads/gsd-banners/` and run `python3 scripts/ingest_banners.py`, then `python3 scripts/build_site.py`.
  Originals are never modified. The script strips metadata, makes WebP and JPG (two or three widths) with a content hash in the file name, and writes `deals-site/assets/banners.json`.
- Names:
  - `hero-desktop*.{jpg,png}`: any number of variants, wide, roughly 1.7–2.7:1, subject on the right. They rotate one per day; `hero-desktop-alt2` comes first.
  - `hero-mobile.jpg`: portrait, used for every variant on phones. When it is missing, a right-side crop of each desktop image is made automatically.
  - `cat-<devotional|home-decor|kitchen|electronics|grooming|car|fashion|gifts>.jpg`: category tiles, up to 1200px.
  - `og-default.jpg`: social share image, cropped to 1200×630.
  - `seasonal-*.jpg`: ingested only with `--with-seasonal`. They show only inside their season window (see `banners.season_windows`).
  - Low-res collage crops in `from-collage/` are used for category tiles only, and only until a full-size file with the same name appears.
- Missing images mean the page renders the old design. No placeholder art is ever used.
- Hero layout:
  - Desktop: the image is full-bleed, anchored top-right so the painting is never cut. A scrim sits only on the text side; it is stronger in dark mode.
  - Phones: the image sits above the text.
- Social cards: `scripts/banners.ensure_og` makes a 1200×630 JPEG per product (the product-type tile, rendered once with headless Chrome, plus the title). Every page uses a raster `og:image`, and indexable pages carry `max-image-preview:large` for Google Discover. `check_site.py` enforces both, and also checks that the IndexNow key file is present.

## Analytics: GA4 / GTM with consent (scripts/analytics_tags.py)

Config at build time (`.env`), nothing is rendered when no valid ID is set:

| Variable | Meaning |
|---|---|
| `GTM_CONTAINER_ID` | `GTM-…` container. Currently `GTM-W64LKZMV` = the GA4 data stream's **Google tag** (GA4 config lives inside it). |
| `GA4_MEASUREMENT_ID` | `G-…` (currently `G-W5QDSLC8MR`, for reference). |
| `GA4_VIA` | `gtm` (current): load **only** the Google tag / GTM container — GA4 page views come from inside it. `gtag`: load `gtag/js?id=G-…` directly and **don't** also add a GA4 Configuration/Google tag for that ID in GTM (that would double-count page views). |
| `GTM_NOSCRIPT` | GTM `<noscript>` iframe after `<body>` (default on when GTM is set; `0` = off). It only runs for visitors without JavaScript, who cannot see the consent bar. |

How it works (Google Consent Mode v2, basic mode — India DPDP notice + consent):
1. Inline `<head>` script, right after `<meta charset>`: `dataLayer`/`gtag` stub and
   `gtag('consent','default', {analytics_storage, ad_storage, ad_user_data, ad_personalization: 'denied'})`.
2. `/consent.js` (deferred) shows a small, accessible bar (Decline / Accept, link to privacy.html#analytics), sitting
   above the sticky Telegram bar (`--gs-cta-h`). **No Google script is requested before "Accept".** Accept →
   `gtag('consent','update',{analytics_storage:'granted'})` (ad_* stay denied: no ads on this site), then the Google tag
   loads (`gtm.js?id=…` + `gtag('js', new Date())`). The choice is remembered in localStorage (`gs_consent`); privacy
   page has "Change analytics choice".
3. `track.js` forwards every site event (affiliate_outbound_clicked, search_used, search_result_clicked, filter_applied,
   sort_changed, product_card_clicked, product_detail_viewed, wishlist_added, collection_clicked, theme_toggle,
   newsletter/push, telegram_cta_*, under299_*, bank_offer_*) **only after consent**:
   `gtag('event', name, params)` (GA4 receives it once) + `dataLayer.push({event: 'gs_' + name, ...})` for future GTM
   triggers (the `gs_` prefix means GA4 doesn't count it twice unless you deliberately add a trigger). No PII: page path,
   ids, categories, counts (search sends the query length, never the text).
4. `check_site.py` fails the build if a Google tag appears without an ID, if consent defaults are missing/late, or if a
   Google script is loaded directly in `<head>`.

GA4 receives standard names (track.js GA_NAME map): affiliate_click, view_item, select_item, search, view_category;
coupons.js sends view_deal. Owner setup in GA4 (one-time): Admin → Events → mark **affiliate_click** as a key event. Optionally register
custom dimensions for `store`, `category`, `placement`, `source`. In GTM: don't add another GA4 tag for G-W5QDSLC8MR
while `GA4_VIA=gtm` already loads the stream's Google tag.
