# Wishlink inbox

Drop a CSV or JSON file of your Wishlink products here. The daily run imports it automatically
(`python3 scripts/wishlink_import.py run`). No JSON editing is needed.

One row per product. Column names are flexible; these work:

| Column | Required | Example |
|---|---|---|
| Product Name | yes | Lord Shiva Trishul with Om & Damru |
| Wishlink Link | yes | https://www.wishlink.com/share/6er8xa (copy "Share" in the Wishlink app) |
| ASIN or Merchant URL | for Amazon products | B0GGRWS65G or https://www.amazon.in/dp/B0GGRWS65G |
| Affiliate Platform | optional | Amazon |
| Category | optional (guessed from the name if empty) | Shiva Paintings |
| Content Type | optional | Instagram Reel |

Images in the file are never used as product photos (Wishlink's icons and Amazon photos are not ours to reuse).
Results: reports/wishlink/<date>.md. Products already on the site are skipped, never duplicated.
