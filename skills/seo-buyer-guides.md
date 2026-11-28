# Skill: SEO Buyer Guides

Create or refresh buyer guides on goingsocial-deals.netlify.app that answer a real search question better than what ranks today. One good guide beats ten thin ones.

## When to write a guide
- A query has clear buying intent ("best X for Y", "X under ₹N", "X vs Y", "gift for ...").
- We have **at least 4 verified products** that genuinely fit it (`data/products.json`).
- No existing guide already covers it (check `deals-site/guides/` and `data/guides.json`); otherwise refresh the existing one.

## Workflow
1. **Intent**: write the exact query, who searches it, what they need to decide (size, material, placement, budget, gifting).
2. **Cluster**: 5-10 related phrases (Google autocomplete, "People also ask", Reddit questions from `research/reddit-thread-opportunities.md`).
3. **Select products** from verified data only; prefer higher-commission categories (devotional/décor ~5%, beauty 6.4%) and avoid 0%-commission items.
4. **Write** (600-1,200 words of real guidance):
   - Intro answering the query in 2-3 sentences.
   - "Quick answer" table: Product | Best for | Why it's on the list.
   - How to choose (the buying criteria a knowledgeable friend would explain).
   - One card per product: what it is, who it suits, a limitation or thing to check; CTA "Check price on Amazon".
   - FAQ (3-5 real questions).
   - "Last updated" date.
5. **Metadata**: unique `<title>` (≤60 chars, query first), meta description (≤155 chars), canonical URL, Open Graph.
6. **Structured data**: `BreadcrumbList`, `FAQPage` (only for FAQs visible on the page), `Article` with dateModified. **Never** Product/Offer/AggregateRating/Review schema (we don't own the data; Amazon's rules).
7. **Internal links**: link to the matching category page and 1-2 related guides; add the new guide to the homepage "Guides & tools" section and to `build_site.py` sitemap (guides in `deals-site/guides/` are picked up automatically).
8. **Quality gate** (all must pass, then `python3 scripts/check_site.py`):
   - [ ] answers the query in the first screen
   - [ ] every product is verified and linked with our tag + `rel="sponsored nofollow noopener"`
   - [ ] no prices, ratings, review counts, stock claims or invented specs ("as listed by the brand" for figures)
   - [ ] no "we tested" / personal-experience claims
   - [ ] disclosure in footer
   - [ ] not a near-duplicate of another page (different intent, different products)

## Refresh cycle
Every 30 days per guide: re-verify products (remove dead/low-rated), update date, add newly verified fits, check Search Console queries for the page and add a section for any question it ranks for but doesn't answer.

## Guide ideas that fit current catalogue
- Shiva painting for living room vs home temple (sizes, framed vs canvas)
- Car dashboard idols: which deity, size and mounting for Indian cars
- Moon lamps and soft lighting for bedrooms
- Housewarming gifts under a budget (home décor + kitchen)
- Spiritual gifts for parents (rudraksha, brass trishul, deity frames)
