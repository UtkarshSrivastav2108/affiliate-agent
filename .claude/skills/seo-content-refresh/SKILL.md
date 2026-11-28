---
name: seo-content-refresh
description: Decide which Going Social Deals pages to improve, consolidate, update, redirect or noindex, and rewrite titles/meta descriptions for CTR, based on Search Console data, product-catalog changes and page quality - never refreshing dates without meaningful changes. Use when asked to refresh content, fix low-CTR pages, prune or merge thin pages, update a guide after products changed, or clean up cannibalisation.
---

# seo-content-refresh

Read `../seo-site-audit/references/going-social-context.md` first.

## Inputs
- GSC report (seo-search-console) — CTR/decline/mismatch segments. Without GSC: quality-only mode.
- Catalog changes: products added/archived (`data/products.json`, `data/archived-products.json`),
  products a guide mentions that are no longer verified (guides in `deals-site/guides/` reference ASINs).
- Quality signals: `seo-affiliate-commerce` verdicts, `site_audit.py` thin/duplicate findings.

## Decision rules (one action per page)
| Situation | Action |
|---|---|
| Useful page, wrong/weak title for the queries it gets | Rewrite title + description (below) |
| Mentions archived/unverified products | Update products and copy; only then change `dateModified` |
| Two pages compete for one cluster | Consolidate into the stronger URL + 301 redirect (Netlify `_redirects`) |
| Thin page with no unique purpose | Improve with real value, or `noindex,follow`, or remove + redirect |
| Seasonal campaign page after the event | Already removed by build_site when inactive; ensure no internal links point to it |
| Strong page | Leave it alone |

## Title / description rewrite rules
Accurate to the page; lead with what the searcher wants (benefit or answer); include the main query
naturally once; ≤ ~60 chars title, ~140–160 description; brand at the end; no clickbait, ALL CAPS,
fake urgency, prices or claims we can't support. Log every change in `data/seo/title-changes.json`
(page, before, after, date, reason) and re-measure after 28 days.

## Dates
Change visible "Updated" dates and `dateModified` only when content materially changed (products,
recommendations, facts) — never as a freshness trick.

## Output
`reports/seo/content-refresh-<date>.md`: page → action → evidence → exact change; redirect list;
title-change log entries.

## Success metric
Measured CTR/click change on rewritten pages (same queries, 28 days before vs after); fewer duplicate/
thin findings in `site_audit.py`.

## Guardrails
Never invent metrics or fake freshness. Full list in the shared context file.
