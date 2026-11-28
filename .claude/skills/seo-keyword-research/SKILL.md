---
name: seo-keyword-research
description: Keyword discovery, search-intent classification, clustering, product/category keyword-to-page mapping, competitor keyword gaps and long-tail research for Going Social Deals (India, English/Hinglish/Hindi), prioritised by relevance and business value, without inventing search volume or difficulty. Use when asked for keywords, what people search for, keyword clusters, which page should target which query, or to update data/seo/keyword-map.json.
---

# seo-keyword-research

Read `../seo-site-audit/references/going-social-context.md` first.

## Inputs
- Catalog: `data/products.json` (41 verified products at time of writing), categories, product types
  (`scripts/product_images.py: product_type`).
- Existing map: `data/seo/keyword-map.json` + its autocomplete evidence file; validator
  `python3 scripts/seo_keyword_map.py --check` (rejects volume/difficulty/traffic/position fields).
- Evidence sources, in order of trust: GSC queries (seo-search-console) > Google autocomplete and
  "People also ask" read live > Google Trends (relative only) > Amazon.in category names > SERP reading.
- Paid tools (Semrush/Ahrefs/SE Ranking) are NOT connected → volume, KD and CPC are "unknown".

## Steps
1. **Seed** from catalog nouns + use cases (e.g. "shiva painting for living room", "electric kettle 1.5
   litre", "car dashboard idol hanuman", "gift for housewarming under 1000"), including natural Hinglish/
   Hindi phrasings Indians type.
2. **Expand** with autocomplete (a–z suffixes, "best/under/for/vs"), PAA questions, GSC queries. Save
   raw evidence (query, source, date) separately from the analysed shortlist; never edit raw rows.
3. **Classify intent**: transactional/commercial ("best", "buy", "under ₹"), comparison ("vs"),
   informational ("how to choose", "which wall"), navigational (brand). Skip sensitive/religious-ritual
   advice queries where we can't add trustworthy value.
4. **Cluster** by shared intent + same best page (one cluster → one URL; avoids cannibalisation).
5. **Map** each cluster to an existing page or a proposed page with a clear purpose; only propose pages
   we can make genuinely useful with verified products (no doorway variants like "kettle in Pune").
6. **Prioritise** with explicit, visible inputs: relevance to catalog (do we list matching products?),
   intent closeness to purchase, evidence strength (GSC > autocomplete), commission rate category (from
   `scripts/daily_run.py` COMMISSION map — business value, not ranking), effort. Show the formula; no
   magic score.
7. **Competitor gap** (degraded): read the top results for priority clusters, note formats and missing
   angles; without a paid tool there is no keyword-gap export — say so.

## Output
Update `data/seo/keyword-map.json` (keep its schema; run the validator) and write
`reports/seo/keyword-research-<date>.md`: clusters, intent, target URL, evidence + date, priority inputs.

## Success metric
Mapped clusters gaining GSC impressions on their target URL within 4–8 weeks of a page change
(measured, not promised); zero clusters mapped to two URLs.

## Guardrails
Never invent volumes, difficulty, CPC, traffic or positions; label Trends as relative interest. Full
list in the shared context file.
