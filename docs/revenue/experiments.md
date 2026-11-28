# Revenue experiments

Defined in `data/revenue/experiments.json` (status, variants, metric, duration, success criteria). No paid ads.

How variants are measured:
- **Clicks** (actual): Umami events with UTM `utm_campaign` / `utm_content` per variant (needs `ANALYTICS_UMAMI_WEBSITE_ID`).
- **Orders / commission** (actual): Amazon Associates reports per tracking ID (`AMAZON_TAG_<CHANNEL>`), imported with
  `scripts/associates_import.py`. A click is not a purchase; only Associates reports count as sales.
- Minimum sample sizes are in each experiment's `success` field; below them the result is **inconclusive**, never a win.

Timeline: all experiments are sized to finish well before the **28 Feb 2027** target (secondary 1 Feb 2027).
Commission earned in a month is paid ~60 days after month end (official help page), so commission earned by
February is paid around April.

| Experiment | Channel | Metric | Days |
|---|---|---|---|
| Reel demo vs static | Instagram/Facebook | clicks per 1,000 views | 14 |
| Hindi vs Hinglish | Facebook/Instagram/Telegram | clicks per post | 14 |
| Kitchen vs devotional | Telegram/web | commission per 100 clicks | 21 |
| CTA wording | website | outbound click rate | 14 |
| Product page vs category page | social links | clicks per landing visit | 14 |
| Telegram preview above vs below | Telegram | clicks per post | 14 |

To start one: set `status` to `running` and fill `start`/`end` dates; the daily revenue report lists running
experiments and reminds you when one ends.
