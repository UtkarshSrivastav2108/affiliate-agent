# SEO page architecture (29 Nov 2026)

Goal: fewer, better pages. Every indexable page has a clear purpose, real products from `data/products.json`, and something a shopper can't get from the store listing alone (how to choose, who it suits, limitations). Demand evidence for each page: `docs/seo/keyword-map.md`.

## Hierarchy

```
Home (/)
├── Categories: /devotional, /home-decor, /home-kitchen, /electronics, /grooming, /car   (≥3 products each)
│   └── Collections: /picks (all), /trending (daily pool), active campaign pages (e.g. /sale-amazon-black-friday)
├── Guides: /guides/<topic>.html        (buying guides and gift guides; one query cluster each)
│   └── link to the categories and products they use
├── Tools: /bank-offer-calculator, /fake-discount-guide
├── Budget: /under-299 (only when ≥3 products have verified prices; built by scripts/under299.py)
└── Product pages: /p/<asin>.html (if the website agent ships them)
```

## Indexing policy

| Page type | Index? | Rule |
|---|---|---|
| Home, category pages | index | Category page needs ≥3 products and its own intro (already enforced by build_site: empty categories are deleted). |
| Guides | index | Must target one cluster, use ≥3 real products (or explain why fewer), include selection criteria and limitations. |
| /picks, /trending | index | Self-canonical. /trending changes daily, so it gets no special SEO work. |
| Campaign pages | index while active | Deleted when the campaign ends. Ask the site agent for a Netlify `_redirects` 301 to the matching category, so links don't 404. |
| /under-299 | index only with ≥3 verified-price products | Already implemented (noindex below 3, page not written at 0). |
| Search results (/search.html?q=) | **noindex, follow** | Infinite query space; never in the sitemap. |
| Filter/sort URLs (?category=, ?sort=) | canonical to the clean page | Same HTML, canonical without parameters. Never in the sitemap. |
| Product pages /p/<asin> | **noindex, follow** until each has ≥150 words of our own text | Today blurbs are one line: indexing 41 near-empty pages is thin content. Index a product page once it has buyer considerations (who it suits, size/fit, limitations) written from verified listing facts. |
| Privacy, about, disclosure | index | Trust pages; keep them linked from the footer. |

The sitemap lists **only indexable pages** (build_site already generates it; guides are added automatically).

## Internal-linking rules

1. Every guide links to its category page(s) near the top and to 2 related guides at the end.
2. Every category page links to the guides that use its products (a "How to choose" block above the grid).
3. Product cards link to the product page (when indexable) and to the store. The store link is always `rel="sponsored nofollow"`.
4. Breadcrumbs on every page below Home (BreadcrumbList structured data).
5. Anchor text describes the target ("how to choose a mixer grinder"), never "click here".
6. Every indexable page is reachable from Home within 3 clicks through normal `<a href>` links, not only through JavaScript.
7. Footer: categories, guides hub, trust pages.

## Orphan and thin-page policy

- **Orphan:** an indexable page that no other indexable page links to. Fix by linking it from its category and a related guide, or noindex it.
- **Thin:** an indexable page with fewer than 3 products and no original guidance, or a page whose text could sit on the store listing unchanged. Improve it within 30 days or noindex it.
- **Review monthly** with the Search Console report (`scripts/seo_gsc_report.py`): pages with zero impressions after 90 days are candidates to merge into a stronger page.

## Next guides to write (fewer, better)

Ranked by evidence strength × products we actually have × season. None of them need prices; budget wording ("under ₹1,000") stays out until prices are verified.

| # | Proposed page | Cluster(s) | Products | Original value | Blocked by |
|---|---|---|---|---|---|
| 1 | /guides/griha-pravesh-housewarming-gift-ideas.html | housewarming-gifts, wedding-gifts | 9 across décor, devotional, kitchen | Gifts grouped by relationship (family, friends, colleagues) and home type; what not to gift (duplicate kitchen items); framed vs unframed devotional art as gifts | "under 500" variants need verified prices |
| 2 | /guides/how-to-choose-mixer-grinder.html | mixer-grinder | 3 Prestige 750W (Astra 5 jars, Iris 3 jars + juicer, Star 3 jars) | Jar count vs cooking style, juicer jar or not, 750W for Indian grinding, noise/space, when a chopper is enough | "under 3000" needs verified prices |
| 3 | /guides/buddha-statue-for-home.html | buddha-statue-home, buddha-vastu | 3 (resin sitting, resin meditating, brass sleeping) | Pose meanings as commonly described, material (resin vs brass) for weight/indoor use, size vs shelf, placement customs | none |
| 4 | /guides/car-dashboard-idols.html | car-dashboard-idols (incl. Hinglish) | 3 (Shiva statue, Panchmukhi Hanuman, Hanuman + Ganesha) | Size vs dashboard, how it is fixed (check listing), heat, keep view/airbag area clear, gifting | more products would help |
| 5 | /guides/hair-dryer-buying-guide.html | hair-dryer | 3 (Nova 8100, Nova 8105 hot/cold, Havells HD1903) | Foldable for travel, heat settings, 1200W for home use, who needs a diffuser (none listed) | "under 1000" needs verified prices |
| 6 | /guides/gifts-for-men-india.html | gifts-for-men | 7 (trimmers, smartwatches, power bank, speaker, car idol, keychain) | By recipient (father, brother, car lover) and use | budget wording needs prices |

Improve existing pages before adding more: add "how to choose a power bank" to the electronics guide, a vastu FAQ to the Shiva guide (traditional beliefs only), and a printable checklist to the kitchen guide.

### Outline 1: Griha pravesh & housewarming gift ideas (India)

- **Title:** Griha pravesh gift ideas: thoughtful housewarming gifts for Indian homes | Going Social Deals
- **Meta description:** Housewarming gift ideas for family and friends, from Mahadev wall art to kitchen essentials, with what suits which home and what to avoid.
- **H1:** Griha pravesh gift ideas that people actually use
- Lede: who this is for (guests at a griha pravesh or housewarming, wedding season), how we chose (products we list, well rated by buyers on Amazon India, useful in a new home), and an affiliate disclosure.
- **Quick picks table:** gift, best for (relationship and home), why.
- **Sections:**
  1. Devotional gifts: framed Shiva canvas (SAF CR-273/272), large Tamatina canvas; tip: ask about wall space, and framed is easier to gift.
  2. Décor that fits any home: Buddha statues (resin sitting, brass sleeping), wall clocks, moon lamp. Note: wall clock placement customs vary.
  3. Practical kitchen gifts: Pigeon kettle, CELLO storage set of 24, Prestige mixer grinder (check if the family already has one).
  4. Wedding gifts: a short section reusing the same products for couples.
  5. What to avoid: duplicate appliances, very large paintings without knowing the wall, sharp objects if the family avoids them traditionally (as custom, not a rule).
- **FAQ:** only real questions from the cluster ("what to gift at griha pravesh", "griha pravesh gift for family").
- Internal links: /home-decor, /home-kitchen, /devotional, /guides/shiva-paintings-for-home, /guides/buddha-statue-for-home.
- Structured data: Article + BreadcrumbList. No Product offers.

### Outline 2: How to choose a mixer grinder (Indian kitchens)

- **Title:** How to choose a mixer grinder for an Indian kitchen: jars, wattage, juicer | Going Social Deals
- **Meta description:** 750W, 3 or 5 jars, juicer or not: a plain guide to picking a mixer grinder for daily Indian cooking, with three Prestige options compared.
- **H1:** How to choose a mixer grinder
- Lede: what matters (wattage for wet and dry grinding, jar set, juicer jar, warranty, noise and counter space). Disclosure.
- **Decision table:** the three Prestige 750W models by jar set and juicer jar, and who each suits (small family / chutney and batter / juice).
- **Sections:**
  1. Wattage: what 750W means for idli/dosa batter and dry masala, and when 500W is enough. Explain only; don't claim performance.
  2. Jars: liquidising, dry/grinding, chutney, juicer; 3 vs 5 jars.
  3. Juicer jar vs a separate juicer.
  4. Practical checks before buying: warranty terms on the listing, jar material, lid lock, overload protection (only if the listing states it).
  5. When you don't need one: a manual chopper (Pigeon) for chopping; a kettle is not a substitute.
- **FAQ:** "how to choose mixer grinder for home", "mixer grinder for juice".
- Internal links: /home-kitchen, /guides/kitchen-essentials-for-new-homes.
- Needs before publishing: confirm each model's jar list and warranty from the listing (owner or Creators API), with the date checked.
