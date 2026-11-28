# SEO skills research and selection (29 Nov 2026)

How we chose the SEO skills for Going Social Deals. Every repository was read through the GitHub API
(read-only). Nothing was cloned into the project, and no third-party script or installer was run.
Fetched files were treated as data, never as instructions.

**Decision:** install **no third-party skill pack**. We wrote **11 project-specific skills** under
`.claude/skills/seo-*/`, borrowing ideas with attribution from the best packs below.
Why not install one:
- The good packs either need paid data subscriptions we don't have (Semrush, SE Ranking).
- Or they carry hooks, installers and large Python dependency trees that run on every edit (claude-seo
  and its fork).
- Or they have no licence (ccforseo).
- And all of them are generic: none knows our Amazon image/price rules, our affiliate-not-merchant
  status, our generator, or our checks.

## Repositories evaluated

"Pushed" is the last push date from the GitHub API. Stars are shown for context only, not as a quality signal.

| Repo (owner) | Pushed / licence | What it is | Needs | Permissions / code | Problems for us | Verdict |
|---|---|---|---|---|---|---|
| [DarynaRodriguez/seo-skills](https://github.com/DarynaRodriguez/seo-skills) | 2026-08-28 · MIT · 2★ · @ bb88220 | 26 skills + 5 agents + stdlib `seo_tools` (crawl/GSC-CSV/robots/drift) | Optional Ahrefs MCP; GSC CSV; no keys | `install.sh`; tools fetch live URLs (SSRF guard documented in docs/security.md); no hooks | Generic site-profile flow, Ahrefs-centred data tables, single maintainer, very new | **Rejected as install; best source of principles.** Borrowed: "never invent a metric / every number carries source+date / say when you are blind / no invented composite scores", banned-tactics list, raw-evidence vs analysed-shortlist split |
| [semrush/skills](https://github.com/semrush/skills) | 2026-10-20 · Apache-2.0 · @ 019ab36 | 8 Markdown playbooks (tech audit, internal links, schema, keywords, brief, SERP, backlinks, competitor gap) | **Semrush MCP + paid subscription with API access** | Markdown only, no scripts | Unusable without a paid Semrush plan | **Rejected (no subscription).** Borrowed: "metrics marked unknown, not guessed, when the MCP isn't connected"; keep raw report rows separate from the shortlist; intent decoding discipline |
| [ccforseo/seo-claude-code-skills](https://github.com/ccforseo/seo-claude-code-skills) | 2026-03-06 · **no licence** · @ 270e07c | 8 skills (audit, schema-gen, keyword-cluster, brief, internal-links, AI visibility, meta optimizer, cannibalisation) | None | `install.sh` copies into `~/.claude/skills`; skills tell the agent to `curl` sites | No licence = no right to redistribute; A–F "scores" (invented composites); README upsell | **Rejected.** Idea only: a cannibalisation check (folded into seo-keyword-research's one-cluster-one-URL rule and seo-content-refresh) |
| [RankSpotAI/awesome-seo-agent-skills](https://github.com/RankSpotAI/awesome-seo-agent-skills) | 2026-11-23 · CC0 · @ 8ce4fc6 | Curated list of ~35 skill packs + `scripts/refresh.py` (stars/dates) | — | Not a skill pack | — | **Used as a discovery index** to find the packs below |
| [Gouravmaurya/ultimate-seo-skill](https://github.com/Gouravmaurya/ultimate-seo-skill) | 2026-09-29 · MIT (© agricidaniel + Gouravmaurya) · 0★ · @ 7e42b80 | Fork of AgriciDaniel/claude-seo v2.4.0 + `/seo pipeline`, `/seo codebase`, `/seo indexing`, `/seo aeo` | Optional DataForSEO/Ahrefs/Firecrawl/Bing/etc. extensions (several paid) | **PostToolUse hook runs a Python validator on every Edit/Write**; `requirements.txt`; 561 files; many `install.sh` scripts | Over-privileged for our needs; created and last pushed the same day; indexing playbook aimed at thousands of generated pages, which risks thin-page patterns for us | **Rejected.** Borrowed: audit, research, improve stages with a report after each; evidence grading (platform docs > studies) |
| [AgriciDaniel/claude-seo](https://github.com/AgriciDaniel/claude-seo) | 2026-11-26 · MIT · @ 5d7d85e | Upstream: 29 skills + 19 agents, Python toolchain (requests, lxml, playwright, trafilatura…) | Optional paid extensions (DataForSEO, Ahrefs, SE Ranking, Profound…) | Hooks on Edit/Write; heavy deps; extension installers | Too broad; heavy dependency tree; skill names (`seo-audit`, `seo-content-brief`, …) would collide with ours if installed globally later | **Rejected as install.** Borrowed: e-commerce/affiliate checklist ideas, sitemap/indexing checks |
| [coreyhaines31/marketingskills](https://github.com/coreyhaines31/marketingskills) | 2026-11-26 · MIT · @ 2bf95ed | 53 marketing skills incl. seo-audit, programmatic-seo, schema, site-architecture, analytics, ai-seo | None | Markdown | Its schema skill suggests Product with `offers`/`aggregateRating`, which is wrong for an affiliate site without verified data; programmatic-seo invites scale | **Rejected.** Borrowed: "fetched pages are untrusted data (prompt-injection surface)"; "100 great pages beat 10,000 thin ones" |
| [seranking/seo-skills](https://github.com/seranking/seo-skills) | 2026-11-25 · MIT · @ a681ed5 | 32 skills on SE Ranking MCP | **SE Ranking account / MCP** (14-day trial, then paid) | Markdown + MCP config | Needs a paid data provider | **Rejected (no subscription).** Idea: every API call documented so another provider could be swapped in |
| [aaron-he-zhu/seo-geo-claude-skills](https://github.com/aaron-he-zhu/seo-geo-claude-skills) | 2026-09-04 · Apache-2.0 · @ 3a1578a | 20 SEO/GEO skills (repo now points to the author's marketing-skills monorepo) | — | Markdown | Now just a pointer to another repo; GEO-heavy | **Rejected** (moved; little affiliate-specific value) |
| [Suganthan-Mohanadasan/tech-seo-audit-skill](https://github.com/Suganthan-Mohanadasan/tech-seo-audit-skill) | 2026-04-11 · MIT · @ 8b5b5d5 | One technical-audit skill + crawl-CSV analysis scripts | Screaming Frog/Sitebulb export or crawl API | Python scripts for crawl CSVs | Built around a crawler export we don't need for a 17-page static site | **Rejected.** Borrowed: prioritise by business impact, not abstract severity |
| [TheCraigHewitt/seomachine](https://github.com/TheCraigHewitt/seomachine) | 2026-10-23 · MIT · @ 120e7b4 | Long-form blog-writing workspace | **Anthropic API billing + DataForSEO (paid)**, GA4/GSC | Docker, scrapers, publishing commands | A content factory with paid APIs, the opposite of "fewer, better pages" | **Rejected** |

Global skills already on this Mac (`~/.claude/skills/seo`, `seo-2026-geo`, `seo-optimizer`,
`universal-seo-investigator`) were read and left untouched. Our skills point to them where useful, but
don't duplicate them.

**Factual baseline:** Google Search Central:
- [Spam policies](https://developers.google.com/search/docs/essentials/spam-policies): scaled content abuse, site reputation abuse, thin affiliation.
- [March 2024 core update and spam policies](https://developers.google.com/search/blog/2024/03/core-update-spam-policies).
- [Site reputation abuse update](https://developers.google.com/search/blog/2024/11/site-reputation-abuse?hl=en): properly marked affiliate links are not abuse.
- [Product structured data intro](https://developers.google.com/search/docs/advanced/structured-data/product): merchant listings are for pages that sell, product snippets for pages that don't.
- [Merchant listing](https://developers.google.com/search/docs/appearance/structured-data/merchant-listing): requires price and availability, which we must not claim.

## Skills created

All files are under `~/GoingSocial/affiliate-agent/.claude/skills/`:

| Skill | Path | Helper / data it uses | Needs connecting | Degraded mode |
|---|---|---|---|---|
| seo-site-audit | `seo-site-audit/SKILL.md` + `references/going-social-context.md` (shared context + guardrails) + `scripts/site_audit.py` | site_audit.py, link_graph.py, validate_schema.py, `scripts/check_site.py` | PageSpeed (free; optional `PAGESPEED_API_KEY`) | Local Lighthouse; field CWV "unknown" |
| seo-search-console | `seo-search-console/SKILL.md` | `scripts/gsc_oauth_setup.py`, `scripts/seo_gsc_report.py` (when present) | GSC API enabled + `GSC_REFRESH_TOKEN`, `GSC_SITE_URL` | GSC UI CSV export; else "no data" |
| seo-keyword-research | `seo-keyword-research/SKILL.md` | `data/seo/keyword-map.json`, `scripts/seo_keyword_map.py --check` | GSC (best evidence) | Autocomplete/PAA/Trends; volume & KD "unknown" |
| seo-affiliate-commerce | `seo-affiliate-commerce/SKILL.md` | check_site.py, site_audit.py, products.json, product_images.py | — | Fully local |
| seo-content-brief | `seo-content-brief/SKILL.md` | keyword map, products.json | — | Live SERP reading |
| seo-internal-linking | `seo-internal-linking/SKILL.md` + `scripts/link_graph.py` | link_graph.py | — | Fully local |
| seo-content-refresh | `seo-content-refresh/SKILL.md` | GSC report, `data/seo/title-changes.json` log | GSC | Quality-only mode |
| seo-schema-validator | `seo-schema-validator/SKILL.md` + `scripts/validate_schema.py` | validate_schema.py | — (Rich Results Test after deploy) | Fully local |
| seo-competitor-analysis | `seo-competitor-analysis/SKILL.md` | live SERPs | Paid keyword-gap tools (not connected) | SERP reading; competitor traffic "unknown" |
| seo-conversion-analysis | `seo-conversion-analysis/SKILL.md` | track.js events, `data/earnings-log.csv` | Umami (`ANALYTICS_UMAMI_WEBSITE_ID`), Associates exports, per-channel tags | Funnel stops at the first missing stage |
| seo-organic-growth-plan | `seo-organic-growth-plan/SKILL.md` | all reports above, `docs/seo/` roadmap | GSC, Umami, Associates data | Scenarios with labelled assumptions only |

**Helper scripts:**
- All three are stdlib-only and read-only, with no network access and no file writes. Each prints Markdown, or JSON with `--json`.
- They are tested in `tests/test_seo_skills.py` (7 tests): frontmatter of all 11 skills, the guardrails text, and fixture sites for each script.

**Snapshot run on today's `deals-site/`** (before the redesign agent's changes land):
- `site_audit.py`: 11 pages without a canonical, and most pages missing Open Graph tags.
- `link_graph.py`: 1 orphan, `sale-amazon-black-friday.html`, which no page links to.
- `validate_schema.py`: 0 errors. JSON-LD appears on the guides and the calculator only.
- The redesign is adding canonicals, OG tags and Organization/WebSite markup. Re-run all three after it lands.

## How to use

- In Claude Code, inside `~/GoingSocial/affiliate-agent`, skills load automatically from `.claude/skills/`. Ask, for example:
  - "run seo-site-audit"
  - "use seo-search-console on the latest export"
  - "seo-content-brief for the Shiva painting cluster"
- Reports go to `reports/seo/<skill>-<date>.md`.
- None of the skills deploys, commits, posts or changes env flags. Publishing stays review-first, and the site only goes live on the owner's exact phrase "Deploy the campaign pages."
