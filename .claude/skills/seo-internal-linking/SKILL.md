---
name: seo-internal-linking
description: Internal-link analysis for Going Social Deals - orphan pages, weak category connections, missing contextual links between guides, categories and products, important pages buried too deep, and anchor-text opportunities - using a read-only link-graph script over deals-site/. Use when asked about internal links, orphan pages, site structure, crawl depth, "how do pages connect", or where to link a new guide from.
---

# seo-internal-linking

Read `../seo-site-audit/references/going-social-context.md` first.

## Measure
`python3 .claude/skills/seo-internal-linking/scripts/link_graph.py [--json]` (stdlib, read-only):
inbound links per page, click depth from the homepage, orphans (indexable, zero inbound), unreachable
pages, depth > 3, broken internal links, top anchor texts per target. Netlify pretty URLs are resolved.

## Steps
1. Run the script; note the snapshot date (the site changes often).
2. **Orphans / unreachable**: every indexable page needs at least one crawlable `<a href>` from a
   relevant page (campaign pages from the homepage while active; guides from their category pages).
   JS-only navigation (search, filters) does not count.
3. **Hub structure**: home → categories → guides/collections → product pages. Each category links to its
   guides; each guide links to its category and to the products it discusses; product pages link back to
   category + 3–6 related products.
4. **Contextual links**: use `data/seo/keyword-map.json` to connect pages that serve related clusters
   (e.g. Shiva paintings guide ↔ devotional ↔ car dashboard idols). Anchor text = what the target page is
   about, varied and natural; no exact-match stuffing, no sitewide footer link farms.
5. **Depth**: money pages (top categories, best guides) within 2 clicks of the homepage.
6. Express fixes as changes to the generator (`scripts/build_site.py` templates/related sections) or to
   specific guide files — not one-off hand edits to generated output.

## Output
`reports/seo/internal-linking-<date>.md`: orphan/unreachable list, proposed links (from → to, anchor,
reason), depth fixes, generator changes needed.

## Success metric
`link_graph.py` reports 0 orphans, 0 unreachable, 0 broken; all indexable pages at depth ≤ 3.

## Guardrails
Never invent metrics; links must help users, not just crawlers. Full list in the shared context file.
