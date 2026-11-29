# OpenSEO audit (29 Nov 2026): verification and fixes

OpenSEO crawled 50 pages and reported 0 critical and 0 warning issues, plus 69 informational findings. Each finding
was checked against the repository and the live site before anything was changed. Lighthouse numbers below come
from the pinned Lighthouse 12.8.2 (`tools/lighthouse`), run locally with simulated mobile 4G or the desktop preset.
They are lab numbers: OpenSEO's 8 timed-out samples are provider timeouts, not site failures, and are not counted.

## Findings → verification → action

| # | OpenSEO finding | Verified? | Action / decision | Result |
|---|---|---|---|---|
| 1 | Homepage CLS 0.165 mobile / 0.204 desktop; devotional 0.167 | Desktop: **yes**, 0.145 locally. The trust bar under the hero moved when the Google web fonts swapped in, because the hero's height depends on its text. Mobile: 0.002 locally and 0.000 on live; OpenSEO's mobile figure was not reproducible. | Google Fonts now load with `display=optional`, so there's no late swap and text never reflows after first paint. The header, drawer and footer logo use a correctly sized 68×54 file (`/logo-68.png`, 6.7 KB instead of 21.8 KB). | Desktop home CLS **0.145 → 0.000**, performance 93 → 100. Every page has CLS ≤ 0.03. |
| 2 | Mobile LCP ≈ 3.0 s | Yes. The LCP element is the hero image on the homepage and text (`<p>`) on most other pages. The render-blocking Google Fonts stylesheet cost about 830 ms (Lighthouse estimate). Hero and category images were larger than phones need (about 217 KB waste). | Added a `<link rel=preload>` for today's hero image only (the LCP resource), one per breakpoint, matching the `<picture>` WebP sources. Added a 720 px hero width and 360 px category-tile widths for real phones at DPR 1.75–2. Self-hosting the fonts was tested and rejected (see A/B). | See the font A/B section below. |
| 3 | 29 clean URLs canonicalize to `.html` | Yes, and it's intentional. Internal links, the sitemap, canonical tags and `og:url` already all used `.html`. Netlify also serves `/about` with a 200; that page carries the `.html` canonical. | Kept `.html` as the single canonical format. **No redirects added**: a forced 301 from `/x` to `/x.html` could interact with Netlify's pretty-URL handling, and it can't be tested without a deploy. Canonical tags already consolidate the variants. | No change needed. Now enforced by `check_site` (see "New automatic checks"). |
| 3b | Product URLs canonicalize to uppercase ASIN `.html` | **Real bug.** Netlify 301-redirects any path containing capitals: `/p/B07LF3PQYF.html` → `/p/b07lf3pqyf`. So every product link and every product canonical pointed at a redirect. | Product pages, links, canonicals, `og:url`, share URLs, the search index and growth/newsletter/push/community links are now lowercase: `/p/b07lf3pqyf.html` (`gs_common.product_page_name`, `build_site.ppath`). Old uppercase links still work through Netlify's existing 301. | 0 uppercase product URLs in the built site. |
| 4 | 18 titles > 60 characters | Yes: homepage 65, picks 63, electronics 61, and product pages up to 65. | Fixed the generator defaults, not the HTML. Homepage: "Going Social Deals: hand-checked picks from Indian stores" (57). Picks: "Hand-checked Amazon India picks \| Going Social Deals" (52). Category titles are capped so that "<label: types> \| brand" stays ≤ 60. Product titles: short name ≤ 39 + brand. | 0 titles > 60 on indexable or noindex pages. |
| 5 | 4 pages skip heading levels | Yes, and on every page, not 4. The mobile drawer used `<h3>` (Shop / Discover / Help) before the page `<h1>`. Listing pages without filters (car, fashion) jumped from `h1` straight to product-card `h3`. | Drawer labels became `<p class="gs-drawer__label">` (same look). Listings have a visually hidden `<h2>Products</h2>` before the grid. | 0 heading skips on 131 pages. |
| 6 | One guide description is 162 characters | Yes: `guides/budget-earbuds-smartwatches-power-banks.html`. | Trimmed to 132 characters, keeping the meaning, in both the page and `scripts/gen_seo_pages.py`. | Fixed. |
| 7 | 17 product URLs are `noindex` | Yes, and intentional: `INDEX_PRODUCT_PAGES = False` in `build_site.py`. | **Kept noindex, follow.** Criteria for indexing are below. `/saved` and `/search` stay noindex. | No change. |

## Product pages: why they stay noindex

Today a product page has only a one-line blurb, a store link and related products. Amazon's rules also forbid
showing prices or ratings unless they come from PA-API or the Creators API, which aren't connected yet. Such a
page adds nothing over the Amazon listing, so it would risk being treated as a thin affiliate page and could
pull down the quality signal of the whole site. Category pages and guides carry the search intent instead.

A product page may become indexable, one page at a time through an allow-list rather than flipping the global
flag, only when **all** of these are true:

1. At least about 150 words of original, product-specific text: who it suits, sizes or variants to choose
   between, what to check before buying, honest limitations. No fabricated experience or reviews.
2. At least one comparison to a relevant alternative on the site, with an internal link.
3. Price and availability come only from PA-API or the Creators API, with a verification time, or aren't
   shown at all.
4. A unique title and description, and the affiliate disclosure is visible.
5. The page isn't a near-duplicate of a category or guide section; one intent maps to one URL.

## Font strategy A/B (interleaved local Lighthouse, median of 3)

Four strategies were measured on identical copies of the built site, interleaved in one session, with 3 runs each:

| Strategy | Home mobile LCP | Devotional mobile LCP | Home desktop CLS (max) |
|---|---|---|---|
| Google Fonts, `display=swap` (the previous setup) | 2.57–2.71 s | 2.04–2.11 s | 0.140 |
| **Google Fonts, `display=optional` (adopted)** | **2.71 s** | **2.11 s** | **0.000** |
| Self-hosted + preload, `optional` | 3.61 s | 2.48 s | 0.000 |
| Self-hosted + preload, `swap` | 3.61 s | 2.48 s | 0.136 |
| Self-hosted, no preload, `swap` | 3.72 s | 2.56 s | 0.140 |

Self-hosting was about 0.9 s worse in this lab. The local server is HTTP/1.1, which penalises extra same-origin
files more than Netlify's HTTP/2 would, so self-hosting could still win on the live site. It needs a live A/B on a
deploy preview before anyone adopts it. `display=optional` gives the CLS fix at no LCP cost, so that's what shipped.

### Before / after (local Lighthouse 12.8.2, same 5 samples, mobile unless marked)

| Page | Perf | LCP | CLS | A11y | SEO |
|---|---|---|---|---|---|
| Home (mobile) | 95 → **97** | 2.71 → **2.41 s** | 0.002 → **0.000** | 100 | 100 |
| Home (desktop) | 93 → **100** | 0.85 → **0.73 s** | **0.145 → 0.000** | 100 | 100 |
| Home & kitchen | 98 → 98 | 2.19 → 2.11 s | 0.024 → 0.023 | 99 → **100** | 100 |
| Devotional | 98 → 98 | 2.11 → 2.04 s | 0.000 | 99 → **100** | 100 |
| Guide (kitchen essentials) | 98 → 99 | 1.95 → 1.88 s | 0.007 | 100 | 100 |

Live, before these changes: home mobile performance 90, LCP 3.43 s, CLS 0.000; devotional performance 97,
LCP 2.03 s. Lab runs vary by about ±0.3 s between sessions; the A/B table above is the like-for-like comparison.

## New automatic checks (`scripts/seo_rules.py`, run by `scripts/check_site.py` in every build, the pre-deploy gate and the SEO agent)

Errors block the deploy gate; the SEO agent reads them as critical issues:
- A canonical that isn't the page's own `.html` path, is on another host, or contains capital letters.
- `og:url` different from the canonical.
- A product link with capital letters.
- A sitemap `<loc>` that isn't exactly the target page's canonical, or contains capital letters.

Warnings never block:
- Title > 60 or description > 160 characters, on indexable pages.
- Heading-order skips, including a first heading that isn't `h1`.
- An `<img>` without width and height.
- An internal link that uses the extensionless form of an existing `.html` page.

Tests: `tests/test_seo_rules.py` (11 tests).

## Page → keyword map (main pages)

Volumes and difficulty are **OpenSEO third-party estimates for India**, not Google data, and are no promise of
traffic. Detailed clusters stay in `data/seo/keyword-map.json` (`docs/seo/keyword-map.md`); this table only adds
the OpenSEO keywords to the pages that already serve that intent, so no new pages compete with each other.

| Page | Intent / type | Primary keyword (est. vol / KD) | Supporting | Unique value | Conversion goal |
|---|---|---|---|---|---|
| `/` | Navigational and broad commercial hub | home essentials (90,500 / 11) | useful finds India, hand-checked picks | Curated, hand-checked picks across categories; trust promises | Category click → product → store click |
| `/home-kitchen.html` | Commercial listing | kitchen gadgets (5,400 / 2) | kitchen gadgets utensils (9,900 / 7), useful kitchen gadgets (590 / 19), kitchen gadgets latest (590 / 12) | Practical picks with type filters | Store click |
| `/guides/kitchen-essentials-for-new-homes.html` | Informational / commercial guide | unique kitchen gadgets (390 / 5) | 10 best kitchen gadgets on Amazon India (480 / 15) | Selection criteria for a new kitchen, linked picks | Guide → product store click |
| `/home-decor.html` | Commercial listing | room decor (74,000 / 12) | wall decor (60,500 / 16), home decor products online (1,300 / 42), home decor products India (170 / 29) | Decor picks for Indian homes | Store click |
| `/devotional.html` | Commercial listing | pooja items online (no OpenSEO volume) | pooja room decor, devotional gifts | Devotional and pooja picks | Store click |
| `/guides/shiva-paintings-for-home.html` | Best-for guide | mahadev painting for living room (see keyword-map.json) | shiva painting vastu | Size, framed vs unframed, wall-width guidance | Store click |
| `/picks.html` | All-products listing | Amazon India finds (no estimate) | budget gifts under ₹500 | Search, filter and sort across everything | Store click |

Not targeted directly: "home decor" and "home decor items" (135,000 each, KD 44–48). These are dominated by
marketplaces. Revisit only once Search Console shows the decor pages earning impressions.

Content directions in the handoff (small Indian homes, housewarming and festival gifts, winter room heaters)
become guides only when a Search Console query or a clear gap justifies them. No thin pages.

## Organization schema (`sameAs`)

The homepage Organization JSON-LD lists only the brand's verifiable profile: `https://t.me/goingsocial`. Other
profile URLs now come from `data/brand-profiles.json`, which `site_layout.same_as()` reads (empty values are
ignored). The repository doesn't contain these URLs, so **the owner needs to confirm and fill them in**:

- Going Social Deals YouTube channel URL (`YT_CHANNEL_ID` isn't set either)
- Facebook Page "Going Social Deals" URL
- Pinterest profile URL (the domain is verified with `p:domain_verify`, but the profile URL isn't in the repo)
- WhatsApp Channel URL, if any

@formless.realm_ is deliberately excluded: it's a different brand. There's no LocalBusiness schema and no address,
because the business is online-only and isn't eligible for a Google Business Profile.

## Expanded brief (A–G): what was checked and changed

**A. Homepage**
- Title: "Handpicked Home & Lifestyle Finds | Going Social Deals" (54). The suggested direction ("… in India | Going
  Social Deals") was 62 characters, so "in India" was dropped. The site covers home, kitchen, devotional,
  electronics, car, grooming and fashion, so "home & lifestyle" fits.
- Description, factual: "Handpicked home, kitchen, devotional and lifestyle finds from Amazon India, checked before we
  list them. Compare picks and see today's price on the store." All 110 products are Amazon India, so there's no
  multi-retailer claim, and no claim of lowest prices, discounts or verified deals.
- One H1 with logical H2s, verified by the new heading check.
- The trust box now says what the site is: "an independent site that picks … from Amazon India. We are not the
  seller …" It links the affiliate disclosure next to the existing editorial method ("Why trust these picks",
  "How we pick").
- Category and guide links, OG and Twitter tags were already present.

**B. Category pages**
- Each of the 7 category pages has a unique title (≤ 60) and description built from its real inventory (top
  product types and count), one H1, and a lede naming what's most popular.
- New `CATEGORY_COMPARE`: what to compare before buying. This is general guidance only (size, material, battery,
  warranty), not product claims.
- New `CATEGORY_GUIDES`: links to the matching guide, plus "How to spot a fake discount".
- Related categories were already present.

**C. Product pages**
- Canonical is now lowercase (see 3b). Visible breadcrumbs and BreadcrumbList were already there.
- Buy links already used `rel="sponsored nofollow noopener"`; tags and IDs are unchanged.
- A disclosure sentence sits next to the buy button and now links `/affiliate-disclosure.html`.
- Editorial text comes only from our data: the blurb, our own guide notes (EDITORIAL), category, type, brand,
  store and the date the listing was checked.
- Image alt is empty on purpose. Every card image is a type illustration (an SVG tile labelled "Illustration"),
  not a product photo, and the product name is the adjacent heading. Real photos (PA-API) automatically get the
  product name as alt (`product_images.media_html`).
- Pages stay noindex (criteria above).

**D. Structured data** (validator: 130 pages with JSON-LD, 0 errors, 0 warnings; 0 duplicate blocks of one type on a page; no offers, ratings or reviews anywhere)
- Home: WebSite with SearchAction (`/search.html?q=` works; site.js reads `q`) and Organization (`sameAs`, below).
- BreadcrumbList on 129 pages.
- New **ItemList** on the 10 indexable listings (categories, picks, trending, campaigns): the visible products in
  page order, each with its name and our detail URL.
- **Removed the Product JSON-LD** from product pages. Google needs `offers`, `review` or `aggregateRating` for a
  valid Product item, and we have none we may show. Those pages are noindex, so there's no rich-result loss.
- FAQPage (5 pages) and Article (4 guides) were left as they were. FAQ rich results are limited to government and
  health sites, so the FAQPage markup is harmless but brings no rich result.

**E. Technical**
- `robots.txt`: allow all plus the sitemap.
- The sitemap has 21 canonical, indexable URLs and excludes search, saved, products and the 404 page. It's now
  checked against each page's canonical.
- `/search` and `/saved` are noindex and not in the sitemap.
- Filter and sort state lives in the query string or client-side, and the canonical is always the base page.
- **New `/404.html`**: noindex, offers search, categories and guides. Netlify serves it with HTTP 404 (missing paths
  already return 404 live; check the branded page after deploy).
- Trailing slash: `/picks/` returns a 301 to `/picks`, which serves the page with the `.html` canonical.

**F. Content clusters** (one page per cluster; the detailed cluster file is `data/seo/keyword-map.json`). Proposed new guides, with the user need each answers and whether the inventory supports it:

| Proposed guide | User need | Inventory today | Verdict |
|---|---|---|---|
| Room decor for Indian homes: what works in a living room, bedroom and entrance | "room decor" (74,000 / 12), "wall decor" (60,500 / 16): what to buy for which room | 53 decor products across 20 types (wall clocks, shelves, string lights, moon lamps, cushion covers, vases…) | **Supported; highest-priority next guide** (no page serves this intent now) |
| Useful kitchen gadgets for everyday Indian cooking | "kitchen gadgets" (5,400 / 2): which gadgets actually help | 17 kitchen items, mostly appliances; only 1 true gadget (vegetable chopper) | Not yet. The existing kitchen-essentials guide covers the intent; widen the inventory first |
| Pooja room essentials | A checklist for a home pooja space | 2 incense, 2 malas, 1 wall art, 7 idols, 7 Shiva paintings | Partly. The Shiva guide covers paintings; a checklist would be thin. Proposal only |
| Gifts under ₹500 / home decor by budget | Price-band shopping | **0 products with verified prices** (Amazon prices only via PA-API) | Blocked until PA-API or the Creators API is live. Can't be written honestly |
| Choosing a room heater for an Indian winter | Seasonal comparison | 2 heaters | Too thin. Proposal only |

**G. Search Console baseline** (`scripts/seo_gsc_report.py`, `data/seo/gsc-2026-11-29.json`, API source)
- Period 30 Oct – 26 Nov 2026: **0 clicks, 0 impressions, 0 queries, 0 pages**.
- Sitemap: downloaded 28 Nov, 14 URLs submitted, 0 indexed (per the main session's GSC check). The sitemap now has
  21 URLs; Google picks them up on its next fetch.
- This is the true starting point. Every later report compares against it. Volumes in this document are third-party
  estimates, not Search Console data.

## Changes that affect URLs, indexation or affiliate links (risk)

| Change | Risk | Mitigation |
|---|---|---|
| Product URLs become lowercase (`/p/b0xxxx.html`) | Low. Old uppercase URLs (in older Telegram, newsletter or Pinterest posts) still work through Netlify's own 301 to the lowercase pretty URL, which serves the new file. Product pages are noindex, so there's no ranking effect. | `check_site` now fails any uppercase product link, canonical or sitemap entry |
| Product JSON-LD removed | None for search (the pages are noindex); it removes an invalid Product item | None needed |
| New `/404.html` | Low. It replaces Netlify's default 404 body; the status stays 404 | Check one missing URL after deploy (`curl -I`) |
| Homepage and category titles, descriptions and copy | Low. Factual; no claims beyond our data | Duplicate-title and description checks still run |
| Affiliate links | **No change** (same tags, same `rel`) | `link_audit`: 1,474 links, 0 errors |

## Remaining high-impact tasks
1. Get pages indexed. Connect Search Console in OpenSEO, resubmit the sitemap, then request indexing for the
   homepage, the 7 category pages and the 3 guides. Indexing is currently 0.
2. Write the room-decor guide (above): the biggest gap with real inventory behind it.
3. Connect PA-API or the Creators API (needs about 10 sales in 30 days). That unlocks verified prices, real
   photos with alt text, price-band guides, and possibly indexable product pages under the criteria above.
4. Live A/B of self-hosted fonts on a deploy preview (could save about 800 ms of render-blocking on real
   networks).
5. Mark `affiliate_outbound_clicked` as a GA4 key event and report store clicks per organic landing page.

## Pending (owner)

- **Connect Google Search Console and GA4 in OpenSEO** (project integrations), and run `scripts/gsc_oauth_setup.py`
  for the SEO agent's own Search Console reports. Until then there's no first-party query, CTR or position data.
- **OpenSEO AI-visibility credits:** the weekly ChatGPT tracker (15 prompts, about 30 credits per check, next
  check 7 Dec) is configured. The 90-credit baseline was refused for insufficient credits and wasn't retried.
- In GA4, mark `affiliate_outbound_clicked` as a key event, then track store clicks per organic landing page.
- Fill in `data/brand-profiles.json` (see above).

## Validation run (29 Nov 2026)

- Full test suite: 312 tests OK, including 11 new tests in `tests/test_seo_rules.py`.
- `scripts/predeploy_gate.py`: tests, site, feed (108 items), schema, tags, and links (1,474 affiliate links, 0 errors) all PASS.
- `scripts/check_site.py`: 133 pages OK, 0 errors, 0 warnings, with the new rules active.
- JSON-LD validator: 0 errors, 0 warnings.
- Sitemap: 21 URLs, each equal to its page's canonical.
