# Product discovery and verification (updated 29 Nov 2026)

## Flow

```
Google Trends India RSS + festival/season list
        │
        ▼
Claude agent (Claude Code CLI, model "sonnet", only WebSearch + WebFetch)   scripts/discover_trending.py
        │  JSON list, validated in Python (ASIN format, title, category, dedupe vs everything we know)
        ▼
data/candidates/to-verify.json            ← candidates wait here; nothing is published from this queue
        │  owner checks each product in a normal browser
        ▼
scripts/candidate_review.py approve/reject → data/candidates/verified-manual-<date>.json
        │  next daily run: merge (valid ASIN/title/category, not duplicate, not known-bad, ≥3.5★, not 0% audio)
        ▼
data/products.json → website build → checks/gate → Netlify deploy → feed.xml (Pinterest), Telegram, Shorts
```

## Schedule (GitHub Actions, `morning.yml`, 08:30 IST)

1. `daily_run.py --only catalog,merge,verify,pool`: `verify` is a no-op that reports the queue size.
2. Full daily run: content, build, gate, deploy, ...
3. Last: `daily_run.py --only trending` (max 15 min).

Outcomes in the run log and `data/trends/<date>-status.json`:

| Status | Meaning | Step result |
|---|---|---|
| `ok` | N new candidates queued for manual review | success |
| `no_candidates` | agent answered, 0 new after validation/dedupe | success, says "0 new" |
| `unusable` | no/invalid JSON | **ERROR** (exit 1) |
| `auth_missing` / `auth_failed` | no or bad `CLAUDE_CODE_OAUTH_TOKEN` | **ERROR** (exit 2) |
| `error` | CLI missing, isolation preflight failed, timeout | **ERROR** (exit 3) |
| skipped | cloud run without the secret (checked before starting) | "skipped (... not set)" |

AI problems never stop the rest of the morning run; the site keeps the existing verified products.

## Claude authentication

- Locally: the Claude Code login on the Mac.
- GitHub Actions: repository secret **`CLAUDE_CODE_OAUTH_TOKEN`**, created with `claude setup-token` (a long-lived
  token for the owner's Claude subscription, intended for CI). `_job.yml` passes it only to the run step;
  `_safe_env()` passes it to the agent process and drops every other credential. No `ANTHROPIC_API_KEY` is used.
- If the token expires or is revoked, the run reports `auth_failed` (exit 2) and the daily summary shows the error.

## Amazon page checks: disabled

`scripts/verify_asins.py` used to download amazon.in product pages (title, stars, price, availability). That is
automated scraping (Amazon Conditions of Use; risk to the Associates account), so:

- `daily_run.step_verify` never calls it (returns "skipped ... N candidates await manual review").
- `verify_asins.main()` refuses to run in the cloud, and locally unless a person sets
  `AMAZON_PAGE_CHECKS=manual-local` in their own shell.
- No replacement scraper. Existing verified products are untouched.

## Official Amazon API (not implemented; needs owner approval)

| Option | Requirement | Gives us |
|---|---|---|
| Product Advertising API 5.0 | Associates account with qualifying sales (Amazon grants/keeps access based on recent sales); access key + secret + partner tag | title, images, price, availability, rating-free item data |
| Creators API (successor) | about 10 qualifying sales in the last 30 days | same data via the new API |

When access exists: put the keys in `.env` (`PAAPI_ACCESS_KEY`, `PAAPI_SECRET_KEY`, `PAAPI_PARTNER_TAG`), run
`scripts/cutover.sh secrets`, and replace manual review with an API check (price watcher already uses PA-API).
