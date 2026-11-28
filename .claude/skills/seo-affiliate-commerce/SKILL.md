---
name: seo-affiliate-commerce
description: Affiliate-site quality audit for Going Social Deals - thin affiliate pages, product cards, product detail pages, category pages, merchant links and tags, affiliate disclosures, product-data accuracy, original value, comparison content and buyer decision support - against Google's helpful-content and spam (thin affiliation, scaled content) policies and Amazon Associates rules. Use when asked whether our pages add enough value, are too thin, comply with affiliate rules, or how to make product/category pages more useful to buyers.
---

# seo-affiliate-commerce

Read `../seo-site-audit/references/going-social-context.md` first.

## Why this skill exists
Google demotes pages that only repeat merchant info with affiliate links ("thin affiliation") and pages
mass-produced to rank ("scaled content abuse"); affiliate links that are properly marked are fine.
Amazon closes Associates accounts for unauthorized prices/images and missing disclosure. Both risks
apply to us; this skill checks them page by page.

## Steps
1. **Inventory**: list every page with product cards (`deals-site/*.html`, `guides/`, product detail
   pages if present) and its product count; map each product to `data/products.json`.
2. **Accuracy** (blocker): every displayed fact (title, blurb, category, type, brand) traces to
   `data/products.json`; no price, rating, discount or availability shown unless it carries an
   authorized `price_source`/source (`pa-api`/`creators-api`/`network-feed`/`earnkaro`) and freshness;
   images come from `scripts/product_images.py` (illustrations are labelled as such).
3. **Links + disclosure** (blocker): `python3 scripts/check_site.py` and
   `.claude/skills/seo-site-audit/scripts/site_audit.py` — tag `formlessrealm-21` (or channel tag) on
   every Amazon link, `rel="sponsored nofollow"`, visible "As an Amazon Associate we earn from qualifying
   purchases", merchant clearly named ("Check price on Amazon"), no wording implying we sell.
4. **Original value per page** — answer for each indexable page:
   - What does a visitor learn here that the Amazon listing doesn't tell them? (selection criteria,
     who it suits, comparison between options, sizing/placement help, when a cheaper option is enough)
   - Is there a reason this page exists separately from another page? (else consolidate/noindex)
   - Would we publish it if search engines didn't exist?
   Pages failing all three → recommend improve, merge or noindex (see seo-content-refresh).
5. **Decision support**: comparison tables use only verified attributes from titles (size, wattage,
   capacity, material); "best for" statements are reasoned from those attributes, never from invented
   testing or reviews.
6. **Product detail pages**: unique, useful copy (not Amazon text verbatim), related products,
   breadcrumb, Product markup without offers/ratings; one-line-blurb pages stay `noindex,follow` until
   they have real content.

## Output
`reports/seo/affiliate-commerce-<date>.md`: per-page verdict (keep / improve / merge / noindex) with
evidence and the specific value to add; blockers first.

## Success metric
0 blocker findings; every indexable product-listing page has documented original value; thin pages
either improved or noindexed.

## Guardrails
Never invent product facts, specs, prices, ratings, reviews or personal testing. Full list in the
shared context file.
