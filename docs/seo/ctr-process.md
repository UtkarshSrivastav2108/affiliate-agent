# Monthly title & description improvement loop

Search results CTR depends on whether the title and description match what the searcher wanted. Change them based on Search Console data, one batch per month, and measure.

## When

First run once Search Console has **4 full weeks** of data (`python3 scripts/seo_gsc_report.py`), then monthly. Don't change a page again within 28 days of its last change; you'd lose the measurement.

## Steps

1. Run `python3 scripts/seo_gsc_report.py`. Read `docs/seo/gsc-report-<date>.md`:
   - **High impressions, low CTR** (≥100 impressions, CTR < 2%): rewrite title and description first.
   - **Striking distance** (positions 8–20): improve the matching section and internal links, not only the title.
   - **Content gaps:** add real queries to `data/seo/keyword-map.json` if our products fit.
2. For each page (max 5 per month), look at its top queries in GSC. Is the page answering them?
3. Write the new title (≤60 characters where possible) and description (≤155):
   - Accurate: only what the page actually contains. If the page has no prices, don't promise "price list".
   - Benefit-led: say what the reader gets ("how to choose", "which size fits your wall").
   - Use the searcher's words when natural (from GSC queries), once. No stuffing, no clickbait, no "best ever", no fake urgency, no years we haven't updated for.
   - Brand at the end: `| Going Social Deals`.
4. Log every change in `data/seo/title-changes.json` before deploying:
   ```json
   {"page": "/guides/shiva-paintings-for-home.html", "date": "2026-12-28",
    "title_before": "...", "title_after": "...", "description_before": "...", "description_after": "...",
    "reason": "1,200 impressions, CTR 0.8%, top query 'mahadev painting for living room'",
    "baseline": {"impressions": 1200, "clicks": 10, "ctr": 0.008, "position": 7.4, "period": "28d"},
    "result": null}
   ```
5. Deploy (owner says "Deploy the campaign pages."), then request re-indexing of changed pages in Search Console.
6. After 28 days, fill `result` with the same 28-day metrics. Keep the change if CTR improved at a similar position; otherwise revert or try again.

## Rules

- Titles and H1 can differ, but must describe the same page.
- One page per query cluster: if two pages compete for the same queries, merge them or make their intents different.
- Never change a title to claim prices, discounts, ratings or testing we don't have.
