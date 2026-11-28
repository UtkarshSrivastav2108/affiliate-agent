---
name: seo-search-console
description: Analyze Google Search Console data for Going Social Deals - high-impression low-CTR pages, queries at positions 8-20, pages with declining or growing clicks, query-to-page mismatches, indexing problems and title/content opportunities - using the GSC API (scripts/gsc_oauth_setup.py, seo_gsc_report.py) or an exported CSV. Use when asked about Search Console, impressions, clicks, CTR, average position, "what is Google showing us for", or which pages to improve first.
---

# seo-search-console

Read `../seo-site-audit/references/going-social-context.md` first.

## Connection (check before anything else)
- API: `GSC_REFRESH_TOKEN` + `GSC_SITE_URL` present in `.env` (check names only, never print values).
  If missing → owner steps: enable "Google Search Console API" in the Google Cloud project, then run
  `python3 scripts/gsc_oauth_setup.py` with the Google account that owns the property
  (read-only scope `webmasters.readonly`).
- Report script: `python3 scripts/seo_gsc_report.py` if it exists (owned by the SEO strategy work);
  otherwise call the Search Analytics API directly in a throwaway script or use `--csv`.
- Degraded mode: owner exports GSC UI → Performance → Search results → Export (Queries + Pages, last
  28 days and previous 28 days). No data at all → write "No Search Console data; nothing to analyze"
  and stop. **Never fill the gap with estimates.**

## Steps
1. Pull last 28 days vs previous 28 days, dimensions page+query (and device if useful). Record the
   exact date ranges.
2. Segment:
   - **CTR opportunities**: pages/queries with impressions well above the site median and CTR below the
     site median at a similar position (use the site's own distribution, not a universal threshold).
   - **Striking distance**: queries at average position ~8–20 with meaningful impressions.
   - **Decliners / risers**: biggest click and impression deltas per page.
   - **Mismatches**: query intent served by the wrong page (e.g. "mahadev painting for living room"
     landing on picks.html instead of the Shiva guide) → candidate for internal links or a better page.
   - **Indexing**: URL Inspection / Pages report issues if available (crawled-not-indexed, duplicate
     without canonical, soft 404).
3. For each opportunity propose one action: title/description rewrite (see seo-content-refresh rules),
   content gap fill, internal link, consolidation. Log title changes to `data/seo/title-changes.json`
   (before/after/date) so impact can be measured 28 days later.

## Output
`reports/seo/search-console-<date>.md` with tables per segment, each row citing its numbers and date
range, plus "Data gaps".

## Success metric
For changed pages: CTR and clicks in the 28 days after the change vs the 28 days before (same query
set), reported as measured deltas — never projected.

## Guardrails
Never invent metrics; low sample sizes (a few impressions) are reported as "too little data" rather
than as trends. Full list in the shared context file.
