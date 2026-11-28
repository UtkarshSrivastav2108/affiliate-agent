---
name: seo-site-audit
description: Technical SEO audit of the Going Social Deals static site (deals-site/) - crawlability, indexability, sitemap, robots.txt, canonicals, redirects, broken links, duplicate titles/descriptions, thin and orphan pages, internal linking, mobile usability, Core Web Vitals and structured data, ranked by impact. Use when asked for an SEO audit, site health check, "why isn't the site indexed", pre-deploy SEO check, or after a redesign of goingsocial-deals.netlify.app.
---

# seo-site-audit

Read `references/going-social-context.md` first (project facts, data sources, guardrails).

## Inputs
- Built site `deals-site/` (always). Run `python3 scripts/build_site.py` first only if the owner asked
  for a fresh build; never deploy.
- Optional: GSC index coverage / Performance export (see seo-search-console), PageSpeed results.

## Steps
1. **Measure, don't eyeball** (all read-only, no network):
   - `python3 .claude/skills/seo-site-audit/scripts/site_audit.py --markdown` — titles, descriptions,
     canonicals, meta robots, H1, OG tags, thin pages (<250 visible words = review flag, not a rule),
     img alt, rel=sponsored, disclosure, duplicate titles/descriptions, sitemap vs files, robots.txt.
   - `python3 .claude/skills/seo-internal-linking/scripts/link_graph.py` — orphans, depth, broken links.
   - `python3 .claude/skills/seo-schema-validator/scripts/validate_schema.py` — JSON-LD.
   - `python3 scripts/check_site.py` — project rules (affiliate tag, images, prices, feed).
2. **Redirects / URLs**: check `deals-site/_redirects` or `netlify.toml` if present; confirm old URLs
   (e.g. `/picks.html#ASIN` anchors, guide paths) still resolve; Netlify pretty URLs mean `/picks` and
   `/picks.html` are the same page — canonical must pick one consistently.
3. **Search/filter URLs**: `?q=` / filter query pages must be `noindex,follow` or canonical to the base
   page and stay out of the sitemap.
4. **Mobile + CWV**: headless Chrome at 360/390/414 px (iframe-wrapper trick for true widths) for
   overflow and tap targets; PageSpeed Insights / Lighthouse for LCP, INP, CLS. Field data for a new,
   low-traffic site is usually unavailable — say so instead of quoting lab numbers as field data.
5. **Rank findings** by impact: blockers to crawling/indexing first, then duplicate/canonical problems,
   then thin/orphan pages on money pages, then polish.

## Output
`reports/seo/site-audit-<date>.md`: summary counts, ranked findings table (severity, page, evidence,
fix, effort), what was checked live vs locally, data gaps.

## Success metric
Zero errors from `site_audit.py`, `link_graph.py` (no orphans/broken), `validate_schema.py` and
`check_site.py`; every indexable page in the sitemap; GSC "Indexed" count rising after deploy (only
once GSC data exists).

## Guardrails
Never invent metrics, never promise rankings, no fake schema, no deploys from this skill — full list in
`references/going-social-context.md`.
