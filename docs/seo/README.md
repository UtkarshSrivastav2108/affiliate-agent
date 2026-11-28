# SEO & growth docs

| Doc | What it is |
|---|---|
| [keyword-map.md](keyword-map.md) | 24 query clusters (by intent, India/Hinglish) → target pages, with Google autocomplete evidence. Source: `data/seo/keyword-map.json`; validate/render with `python3 scripts/seo_keyword_map.py`. |
| [architecture.md](architecture.md) | Page hierarchy, index/noindex policy, internal-linking rules, orphan/thin-page policy, the next 6 guides, and outlines for the top 2. |
| [ctr-process.md](ctr-process.md) | Monthly title/description loop driven by Search Console; change log in `data/seo/title-changes.json`. |
| [roadmap-30-60-90.md](roadmap-30-60-90.md) | 30/60/90-day plan, Umami setup, analytics events, conversion truth. |
| [revenue-sprint.md](revenue-sprint.md) | ₹3 lakh / 30 days math with labelled assumptions, actual baseline, the gap, fastest levers, and the 30-day action plan. |
| `gsc-report-<date>.md` | Output of `python3 scripts/seo_gsc_report.py` (API, or `--csv` export). |
| `daily/<date>.md` | Output of `python3 scripts/seo_daily_report.py [--inspect]`: every metric tagged actual / estimate / unavailable. |

Evidence files: `data/seo/autocomplete-2026-11-29.json` (raw Google autocomplete, hl=en, gl=in) and `data/trends/2026-11-29.json` (Google Trends India RSS: no product topics that day). Volume, difficulty and rankings are **unknown until Search Console data**; nothing in these docs estimates them.

## Scripts

- `scripts/seo_keyword_map.py [--check]`: validates the keyword map (evidence, ASINs, pages, no invented metrics) and renders the doc.
- `scripts/gsc_oauth_setup.py`: one-time, read-only Search Console login (owner runs it).
- `scripts/seo_gsc_report.py [--csv file] [--prev-csv file]`: low-CTR pages, positions 8–20, declining pages, content gaps.
- `scripts/seo_daily_report.py [--inspect]`: daily organic, indexing, outbound, commission and technical summary.
  To run it daily, add to `scripts/daily_run.py` after the build/check step: `run([PY, "scripts/seo_daily_report.py"])` (left for the coordinator; daily_run is edited by another agent).

## Owner checklist

**Mandatory (unlocks real data):**
1. Google Cloud Console (same project as YouTube): enable **Google Search Console API**. Then run `python3 scripts/gsc_oauth_setup.py`, sign in with the account that owns the Search Console property, pick the property, and confirm. This saves `GSC_REFRESH_TOKEN` and `GSC_SITE_URL` in `.env`. Read-only access.
2. Umami: create the free Hobby website and put the ID in `.env` as `ANALYTICS_UMAMI_WEBSITE_ID`. Create an API key and save it as `UMAMI_API_KEY`.
3. Amazon Associates: make sure the website (goingsocial-deals.netlify.app, plus a custom domain if added), the Telegram channel, Pinterest and YouTube are listed under the account's websites/apps. Create per-channel tracking IDs and put them in `.env`: `AMAZON_TAG_WEB`, `AMAZON_TAG_TELEGRAM`, `AMAZON_TAG_PINTEREST`, `AMAZON_TAG_YOUTUBE`.
4. Monthly: copy clicks, orders and commission per tracking ID from the Associates/network dashboards into `data/earnings-log.csv`.

**Optional:**
- A custom domain (better trust and long-term SEO), with a 301 redirect from netlify.app.
- A GSC CSV export (Performance → Export) if you don't want API access: `python3 scripts/seo_gsc_report.py --csv Queries.csv`.
- Separate `GSC_CLIENT_ID`/`GSC_CLIENT_SECRET` if you prefer not to reuse the YouTube OAuth client.

Env names used here (add to `.env.example` later; not edited by this agent): `GSC_REFRESH_TOKEN`, `GSC_SITE_URL`, `GSC_CLIENT_ID`, `GSC_CLIENT_SECRET`, `ANALYTICS_UMAMI_WEBSITE_ID`, `UMAMI_API_KEY`, `AMAZON_TAG_WEB`, `AMAZON_TAG_TELEGRAM`, `AMAZON_TAG_PINTEREST`, `AMAZON_TAG_YOUTUBE`.
