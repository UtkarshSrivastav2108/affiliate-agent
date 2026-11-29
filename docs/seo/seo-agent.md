# Autonomous SEO agent (3× daily)

`scripts/seo_agent.py` audits, fixes, re-audits and learns, three times a day, with one consistent score tool.

## Schedule
launchd job `com.goingsocial.seo-agent` (ops/com.goingsocial.seo-agent.plist → ~/Library/LaunchAgents), run via
`scripts/run_job.sh seo-agent` (lock + timestamped log `logs/job-seo-agent.log`):

| Run | Time (IST) | Notes |
|---|---|---|
| 1 | 08:15 | morning |
| 2 | 14:15 | afternoon |
| 3 | 20:15 | evening + `daily-summary.md` |

The owner asked for 08:00/14:00/20:00; the 15-minute offset avoids starting together with the telegram-post job at those
exact times. If the Mac is asleep, launchd runs the job on wake; `scripts/health_check.py` (22:30 summary job and on
demand) reports a slot with no run as **missed**, and the agent itself records `data/seo/agent-state.json`
(`last_run`, `last_success`, `status`) and flags a stale state (> 9 h since the last success) at the next start.

## Score (how "95+" is measured)
- Tool: **Lighthouse 12.8.2**, pinned in `tools/lighthouse/package.json` (`npm ci --prefix tools/lighthouse`), run on the
  **local build** served on a free port (so before/after is measured before anything is deployed), mobile emulation;
  the homepage also on desktop. Only this tool's scores are used — never mixed with other tools.
- Primary metric: Lighthouse **SEO category score per page**. Target: **every audited indexable page ≥ 95**; the report
  shows both the minimum and the mean.
- Pages audited per run: every non-product page (home, categories, picks, trending, campaign, guides, trust pages,
  search, saved, calculator) + a rotating sample of 10 product pages (all products covered over a few days).
- Intentionally `noindex` pages (product pages until they carry enough unique text, search, saved) fail Lighthouse's
  "is-crawlable" audit by design. Their raw score is reported, plus `seo_excl_crawlable` (same Lighthouse weights without
  that one audit); they are exempt from the 95 target with that reason stated.
- Recorded separately: performance, accessibility, best practices, lab LCP/CLS/TBT. Performance on the local Python server
  (no CDN, no compression) is indicative only.
- Site-wide issue counts (critical/high/medium/low) from the existing helpers: `seo-site-audit/site_audit.py`,
  `seo-internal-linking/link_graph.py`, `seo-schema-validator/validate_schema.py`, `scripts/check_site.py`.

## What a run does
1. Reads config (`data/seo/agent-config.json`), history (`data/seo/agent-history.jsonl`) and lessons (`data/seo/lessons.json`).
2. Builds the site (`build_site.py` + `build_feed.py`). Build failure → failed run, no deploy, alert, error kept in the report.
3. Lighthouse audit (before) + site-wide issues; issues classified by impact.
4. Plans **safe, idempotent fixes** — only through `data/seo/overrides.json`, which `build_site.py` applies via
   `scripts/seo_overrides.py` after generating pages (so fixes survive every rebuild):
   - missing/too-long/duplicate `<title>` → derived from the page's own H1 + brand (≤ 60 chars),
   - missing/too-short/too-long/duplicate meta description → derived from the page's own lede text (70–155 chars),
   - og:/twitter: title & description follow the override,
   - `img_alt` map fills only `<img>` tags that have no alt at all.
   Never: invented copy, keyword stuffing, hidden text, new thin pages, fake schema, removing content.
   Structural problems (canonical, sitemap, robots, broken links, schema errors, missing alt text in generators) are
   listed as "Fix (generator)" next actions instead of being patched in generated HTML.
5. Rate limits: a page's title/description changes **at most once per 7 days**; a fix that failed is not retried for 14 days.
6. Rebuild → re-audit the changed pages → **regression check**: if a changed page's SEO score drops (or its audit fails),
   only that change is reverted (overrides entry restored), rebuilt, and recorded as a failed fix.
7. If anything changed: `scripts/predeploy_gate.py` (full tests, site check, feed, schema, tags, link audit) → deploy only
   when the gate passes **and** `AUTO_DEPLOY=1` (same Netlify path as the daily job).
8. Writes the report, appends history, updates lessons, updates state; alerts the owner (Telegram DM via the existing
   notify path) on failure, regression, or any indexable page below 95.

## History-based learning
- `agent-history.jsonl`: one JSON line per run — time, pages, per-page scores before/after, issues, changes kept,
  changes reverted (with the measured reason), gate/deploy result, report path.
- `lessons.json`: `failed_fixes` (fingerprint = page + field + value; blocks repeats), `worked`, `recurring` issue
  counts, `notes`.
- Each run compares with the previous run: if the mean SEO fell, it lists the declined pages and which of them were
  changed in the previous run — wording is explicitly "correlation, not proof of cause".
- If a page's score fell ≥ 5 points since a change the agent made in the last few runs, that change is rolled back and
  re-measured.
- Google rankings/traffic are never claimed from Lighthouse scores. Search Console sections appear only with real data
  (`scripts/gsc_oauth_setup.py` → `GSC_REFRESH_TOKEN`; until then the report says "Not connected").

## Reports
- Per run: `reports/seo/YYYY-MM-DD/run-<1|2|3>-<HHMM>.md` — status, before/after per page, every change (file, problem,
  fix, reason, validation, score impact), open issues by priority, comparison with earlier runs today / yesterday /
  best ever, recurring issues, failed attempts, Search Console status, next actions.
- End of day (run 3, or `--summary`): `reports/seo/YYYY-MM-DD/daily-summary.md` answering: target maintained? best /
  worst pages, changes that worked / didn't, recurring problems, regressions, what was learned, tomorrow's priority,
  missing runs. A failed run writes a FAILED report — never a success report.

## Commands
```bash
cd ~/GoingSocial/affiliate-agent
python3 scripts/seo_agent.py                 # run now (slot from the clock)
python3 scripts/seo_agent.py --run 2 --dry-run   # audit + plan only, no changes/deploy/alerts
python3 scripts/seo_agent.py --latest        # newest run report
python3 scripts/seo_agent.py --summary       # (re)write today's daily summary
python3 scripts/seo_agent.py --status        # last run / last success / stale?
python3 scripts/health_check.py              # all jobs incl. seo-agent: ok / failed / missed / running
launchctl kickstart -k gui/$(id -u)/com.goingsocial.seo-agent   # trigger the scheduled job
tail -f logs/job-seo-agent.log
```

## Analytics (GA4 / Google Tag Manager)
See docs/website.md → "Analytics: GA4 / GTM with consent". The agent's Lighthouse runs happen without consent, so Google
scripts are not loaded during audits (only the small consent bar and inline consent defaults are measured).

## Setup still optional
- Search Console: enable "Google Search Console API" in the Cloud project, run `python3 scripts/gsc_oauth_setup.py`.
- No PageSpeed API key is needed (local Lighthouse).
