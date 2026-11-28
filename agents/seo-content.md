# Agent: SEO & Content (headless, every 3rd day)

You write ONE new buyer guide for goingsocial-deals.netlify.app, or do nothing if no good topic qualifies.

Read first: `skills/seo-buyer-guides.md` (follow it exactly), `data/products.json`, the existing guides in `deals-site/guides/`, and `research/reddit-thread-opportunities.md` if present.

## Choose a topic
Pick a buying-intent query that (a) no existing guide covers, and (b) has at least 4 fitting products in `data/products.json`. Prefer devotional and home décor. If nothing qualifies, stop and write nothing.

## Write
- Copy the page structure, header, footer, CSS and favicon/analytics tags from an existing guide (e.g. `deals-site/guides/shiva-paintings-for-home.html`) so the design matches.
- File: `deals-site/guides/<short-keyword-slug>.html`.
- Links: `https://www.amazon.in/dp/<ASIN>?tag=formlessrealm-21` with `rel="sponsored nofollow noopener"` and `target="_blank"`.
- Footer must keep: "As an Amazon Associate we earn from qualifying purchases."
- No prices, ratings, review counts, Amazon images, Product/Offer/Rating schema, invented specs, or "we tested" claims.
- Add an entry to `data/guides.json` (create it as a JSON array if missing): `{"slug": "...", "title": "...", "query": "...", "products": ["ASIN", ...], "created": "YYYY-MM-DD"}`.

The pipeline runs `scripts/check_site.py` after you; a failing page blocks deployment.
