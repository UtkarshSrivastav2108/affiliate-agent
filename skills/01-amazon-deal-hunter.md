# Skill 01: Amazon Deal Hunter

Find real, well-rated Amazon India products worth posting, verify each one, and add the survivors to `data/products.json`.

## Rules (Amazon Associates)
- Never scrape amazon.in in bulk (no Goldbox crawling, no headless browsing of search pages). Discovery happens through web search; Amazon itself is touched only to check one product page per candidate, about one request every 2 seconds.
- Prices and Amazon images may not be published (they are allowed only via PA-API, which unlocks after 3 qualifying sales). Prices can be read for internal decisions and shown to the owner in chat, never written into the site or Telegram posts.
- Every link carries the tag from `.env` (`AMAZON_TRACKING_ID`, currently `formlessrealm-21`). Wishlink links (`store: "wishlink"`) are used as-is.
- Never click or buy through our own links.

## Qualification
| Check | Minimum |
|---|---|
| Listing is live (product page returns 200) | required |
| Star rating read from the product page | 3.5 or higher (owner's rule) |
| Prefer | 4.0+, established listings (older ASINs B07/B08/B09 usually have more ratings), under ₹999, many under ₹500 |

New listings with no ratings are rejected even if they look good.

## Steps
1. **Discover.** Launch 2-3 `research-agent` subagents in parallel, one per category group (devotional, home decor, electronics/home, car/gifts/fashion). Each must return a JSON array of `{asin, title, category, blurb, seen_at}` and may only include ASINs it saw in a real amazon.in URL. Give each the list of ASINs already in `data/products.json` to exclude.
2. **Verify.** Save each array to the scratchpad, then:
   `python3 scripts/verify_asins.py <candidates.json> <rated.json> 3.5`
   It drops dead (404) listings and anything under 3.5 stars, and records `_stars`.
3. **Merge.** Append the rated items to `data/products.json`, de-duplicating by ASIN. Keep owner-supplied Wishlink items at the top.
4. **Publish.** Run Skill 03.

## Categories in use
Shiva Paintings, Deity Paintings, Car Dashboard Idols, Keychains, Devotional, Home Decor, Electronics, Home & Kitchen, Personal Care, Car Accessories, Gifts & Decor, Fashion, Beauty.
