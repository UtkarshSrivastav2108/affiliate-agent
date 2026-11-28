# Revenue sprint — how it works

Goal: ₹3,00,000 Amazon commission, target date **28 Feb 2027** (secondary 1 Feb 2027). A stretch target, not a promise.
Amazon India pays commission **about 60 days after the end of the month** it was earned in (minimum ₹2,500;
smaller amounts roll over) — so commission earned by February is paid around April.
Sources: [fee schedule](https://affiliate-program.amazon.in/help/node/topic/GRXPHT8U84RAYDXZ) (TABLE 1, Nov 2026),
[when does the month end / payment timing](https://affiliate-program.amazon.in/help/node/topic/GKAW759DTHJ9SWE3),
[minimum threshold](https://affiliate-program.amazon.in/help/node/topic/GJCKWFEECYW25FGJ).

## Pieces
| Script | Output | What it does |
|---|---|---|
| `scripts/associates_import.py` | `data/revenue/associates.json`, rows in `data/earnings-log.csv` | Imports Associates report downloads (actual sales data) |
| `scripts/revenue_model.py` | `data/revenue/model-<date>.json`, `reports/revenue-model-<date>.md` | Per-product economics + traffic needed for ₹3L |
| `scripts/focus_products.py` | `data/revenue/focus-<date>.json`, `focus-latest.json` | Top 10 products with a reason per factor; `daily_pool.py` ranks them +15 so Telegram/content prefer them |
| `scripts/link_audit.py` | `reports/link-audit-<date>.md`, `data/revenue/link-audit-latest.json` | Checks every affiliate link in every channel; exit 1 on errors |
| `scripts/revenue_daily_report.py` | `reports/revenue/<date>.md` | Daily revenue sprint report: actuals, products, channels, top 3 actions |
| `data/revenue/fee-schedule.json` | — | Official rates + our category mapping (likely/uncertain) |
| `data/revenue/experiments.json` | — | 6 measurable experiments (see experiments.md) |

Labels everywhere: **actual** (Amazon data) · **estimate** (from internal verification data, e.g. the price seen when we
verified a listing — never published) · **assumption** (scenario inputs) · **unavailable** (no data, never guessed).

## Owner — one-time / recurring steps
1. **Download reports (daily or weekly, 2 min):** Associates Central → **Reports** → choose the date range →
   **Orders** report → **Download** (CSV). Also download the **Earnings** report and the tracking-ID summary if offered.
   Put the files in `data/revenue/imports/` (XLSX: open and *Save as CSV*). The daily job imports them; a file is
   never imported twice. Dates like 03/04/2026 are read as month/day (Amazon's format) — tell me if yours differ.
2. **Create one tracking ID per channel (once, 5 min):** Associates Central → your account menu (top right) →
   **Manage Tracking IDs** → *Add tracking ID* (e.g. `gsweb-21`, `gstelegram-21`, `gsfacebook-21`, `gsinsta-21`,
   `gspin-21`, `gsyt-21`). Then add to `.env` (only the ones you created):
   `AMAZON_TAG_WEB`, `AMAZON_TAG_TELEGRAM`, `AMAZON_TAG_FACEBOOK`, `AMAZON_TAG_INSTAGRAM`, `AMAZON_TAG_PINTEREST`,
   `AMAZON_TAG_YOUTUBE`, `AMAZON_TAG_REDDIT`, `AMAZON_TAG_QUORA`, `AMAZON_TAG_NEWSLETTER`, `AMAZON_TAG_WHATSAPP`.
   Unset channels keep using the main Store ID `formlessrealm-21` (never changed). UTM tags measure site visits and
   clicks; only tracking IDs make Amazon split **orders and commission** by channel.
3. Copy the dashboard totals into `data/earnings-log.csv` monthly if you don't download reports.

## Hooks (wired by the coordinator)
- daily job, before `build`: `python3 scripts/associates_import.py`, `python3 scripts/focus_products.py`
- daily job, after `build`: `python3 scripts/link_audit.py` (also called by `predeploy_gate.py`: errors block deploy)
- daily job, end: `python3 scripts/revenue_model.py`, `python3 scripts/revenue_daily_report.py`
