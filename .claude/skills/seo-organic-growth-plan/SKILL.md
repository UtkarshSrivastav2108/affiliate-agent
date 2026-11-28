---
name: seo-organic-growth-plan
description: Build or update the prioritised organic-growth and revenue-sprint plan for Going Social Deals from actual Search Console, analytics, Associates commission data, the product catalog, site architecture and available time - every task with expected impact, evidence, effort, priority, dependencies and success metric, and revenue scenarios with labelled assumptions. Use when asked for an SEO plan, 30/60/90-day roadmap, revenue sprint, "how do we reach ₹X", or what to work on next.
---

# seo-organic-growth-plan

Read `../seo-site-audit/references/going-social-context.md` first. This skill orchestrates the others.

## Inputs (gather; mark each as available / missing with date)
1. Technical baseline — seo-site-audit, seo-schema-validator, seo-internal-linking reports.
2. Search data — seo-search-console (GSC). 3. Analytics — seo-conversion-analysis (Umami).
4. Commission data — Associates export / `data/earnings-log.csv`. 5. Keyword map —
   `data/seo/keyword-map.json`. 6. Catalog + commission rates — `data/products.json`, COMMISSION map in
   `scripts/daily_run.py`. 7. Existing plans — `docs/seo/` (roadmap, architecture) — extend, don't duplicate.

## Revenue math (when a target like ₹3,00,000/month is given)
Show the arithmetic with every input labelled **actual** (source+date) or **assumption** (stated, with a
range), e.g.:
required orders = target ÷ (avg order value × commission rate); required outbound clicks = orders ÷
click-to-order rate; required sessions = clicks ÷ outbound CTR. Use the account's real numbers where
they exist (currently 0 qualifying sales → all rates are assumptions). Present 3 scenarios (conservative/
base/optimistic assumptions) and state plainly what traffic each would need and whether SEO alone can
plausibly supply it in the window (a new site rarely gets meaningful Google traffic within 30 days).
Never present a scenario as a forecast.

## Backlog rules
Each task: title, expected impact (direction + why), evidence, effort (S/M/L), priority, dependencies,
owner, success metric, review date. Order: blockers (indexing, broken links/tags) → measurement
(GSC/Umami connected) → money pages (categories, best guides) → CTR fixes → new guides (fewer, better)
→ internal links → authority (only legitimate: useful content people share, brand/partner mentions,
digital PR — no bought links/PBNs/comment spam). Non-SEO levers that can move revenue sooner (Telegram,
Pinterest RSS, YouTube Shorts, community answers via the review-first module) are listed separately and
owned by their existing modules.

## Output
`reports/seo/growth-plan-<date>.md` (backlog table + scenarios + data gaps); suggest edits to the
roadmap doc in `docs/seo/` rather than forking a second plan.

## Success metric
Plan tasks completed on schedule; measured movement in GSC clicks, outbound clicks and Associates
commission at each review date — reported as actuals.

## Guardrails
Never invent metrics, forecasts or guarantees; ₹ targets are goals, not projections. Full list in the
shared context file.
