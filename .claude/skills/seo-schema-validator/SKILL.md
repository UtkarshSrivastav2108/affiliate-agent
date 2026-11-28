---
name: seo-schema-validator
description: Audit and validate structured data (JSON-LD) on Going Social Deals - Organization, WebSite/SearchAction, BreadcrumbList, Article, FAQPage and Product - enforcing affiliate-safe markup with no offers, prices, availability, ratings or reviews. Use when adding or changing schema, before a deploy, when Search Console reports structured-data errors, or when asked whether our markup is correct or eligible for rich results.
---

# seo-schema-validator

Read `../seo-site-audit/references/going-social-context.md` first.

## Measure
`python3 .claude/skills/seo-schema-validator/scripts/validate_schema.py [--json]` (stdlib, read-only)
checks every `<script type="application/ld+json">` in `deals-site/`:
- JSON parses; **forbidden keys anywhere**: `offers`, `price`, `priceCurrency`, `availability`,
  `lowPrice`, `highPrice`, `aggregateRating`, `review` → error.
- Organization/WebSite have name + url; WebSite SearchAction target contains `{search_term_string}` with
  matching `query-input` (and `/search.html?q=` must actually work).
- BreadcrumbList positions 1..n, names, absolute https item URLs.
- Article: headline, author/publisher, ISO 8601 dates.
- Product: name visible on the page, image present; reported as plain markup — without offers/review/
  rating Google shows no product rich result, and that is the honest outcome for us.
- FAQPage: every question visible on the page.

## Steps
1. Run the script; fix errors in the generator (`scripts/build_site.py`, `scripts/gen_seo_pages.py`),
   not in built HTML.
2. Each type must describe what the page visibly contains (Google: structured data must match visible
   content). No merchant listing markup — we don't sell.
3. After deploy (owner's phrase only), spot-check 3–5 URLs in Google's Rich Results Test / Schema.org
   validator and record results with date.
4. If authorized price data ever exists (Creators API), revisit whether Product snippets with offers
   are appropriate — only with visible matching prices and owner approval.

## Output
`reports/seo/schema-<date>.md`: types per page, errors, fixes (file + change), live-validator results.

## Success metric
`validate_schema.py` exit 0; no structured-data errors in Search Console's enhancement reports.

## Guardrails
Never invent ratings, reviews, prices, availability, authors or dates. Full list in the shared context
file.
