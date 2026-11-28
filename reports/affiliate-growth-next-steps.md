# Affiliate growth: consolidated status and next steps

Date: 29 Nov 2026 (night). Sources: STATUS.md, research/*, reports/revenue-model.md, verification outputs.

## Where we are (verified)
| Area | State |
|---|---|
| Revenue | 16 Amazon clicks / 30 days, 0 orders, ₹0 (baseline 28 Nov). EarnKaro shows ₹30, likely a signup bonus |
| Products | 44 verified on site (3.5★+); 130 in verification queue (scheduled check ~03:15); 30 Meesho/Flipkart links waiting for EarnKaro conversion |
| Telegram | 137 product posts; the 131-post batch (29 Nov, owner request) **was not verified** — see below |
| Website | 15 pages + 3 guides + 2 tools, Popular picks, Search Console verified, sitemap submitted, Pinterest claim tag live |
| Measurement | click-tracking code live but inert (no Umami ID); no channel tracking IDs yet |
| Automation | daily orchestrator + 5 publisher adapters built and tested locally; only the Telegram schedule is live |

## The 131 unverified Telegram posts
They used our tag on every link (checked before sending), but ratings/availability were not checked. When the ~03:15 verification finishes, any of those ASINs that fail (404, unavailable, <3.5★) should be removed from the channel. Deleting posts is irreversible, so it needs the owner's go-ahead; message IDs 11–141 map to the batch order in `data/posted.json`.

## Research quality (Reddit agent)
- Reddit could not be read from our tools (search excluded reddit.com, direct fetches refused). No subreddit rule, size or thread is verified; 10 listed subreddit names may not exist (e.g. r/IndianHomeDecor).
- 45 real threads were found on Quora (16), TechEnclave (17), Team-BHP (10, research only: marketing banned), Houzz (2).
- Verified: OneLink does not cover India; Amazon India disclosure wording; HN/Product Hunt/TechEnclave rules.
- Implication: Reddit work starts with the owner's 2-minute rule check per subreddit (logged in `research/reddit-outreach-log.md`).

## Content opportunity map
| Demand signal (source) | User problem | Category | Content | Channel | Conversion path |
|---|---|---|---|---|---|
| "Which Shiva idol is good for home?" (Quora) | choosing size/material/placement | Devotional | Guide: Shiva idols & paintings for home (extend existing Shiva guide) | Quora answer (owner, disclosed), Pinterest, Formless Realm | guide → Amazon (5% est.) |
| Wooden vs marble pooja mandir (Quora) | small-apartment temple setup | Devotional décor | New guide: home temple essentials for small apartments | SEO, Pinterest | guide → mandir décor items |
| Things to buy when moving into a new house (Quora) | first-home checklist | Home & Kitchen + décor | Guide: new-home essentials (extend kitchen guide) | SEO, Pinterest | guide → kitchen/décor (3.2–3.6%) |
| Car accessories questions (Quora, Team-BHP research) | useful vs gimmick accessories | Car (3.78%) | Guide: car accessories worth buying in India + emergency kit | SEO, Telegram | car page |
| Dashcam threads (TechEnclave/Team-BHP research) | heat-proof dashcam | Car electronics | Guide only if rates >0% verified | SEO | — |
| Formless Realm audience (owned) | wants the art "at home" | Shiva art, idols | Reels "art → home", stories with link sticker | Instagram | devotional page |

## Prioritised next steps
| # | Action | Who | Impact | Effort |
|---|---|---|---|---|
| 1 | Add site + t.me/goingsocial + Instagram in Associates → Website list; create tracking IDs (web/telegram/instagram) and put them in `.env` | Owner | compliance + first real attribution | 10 min |
| 2 | Post the Formless Realm story + reel from `content/2026-11-29.md` | Owner | fastest path to the first 3 sales | 10 min |
| 3 | Convert the 30 links in `data/candidates/earnkaro-batches.md` in EarnKaro and send them back | Owner | adds Meesho (10–15%) / Flipkart products | 10 min |
| 4 | Create a free Umami Cloud site, put `ANALYTICS_UMAMI_WEBSITE_ID` in `.env` | Owner | page views + outbound clicks per page/source | 5 min |
| 5 | Approve: install `com.goingsocial.daily` with ENABLE_AGENTS=1 (research + drafts), AUTO_DEPLOY=1 | Owner decision | daily discovery + site growth without manual runs | 1 command |
| 6 | Decide on deleting unverified Telegram posts that fail verification | Owner decision | channel trust | — |
| 7 | Pin the 10 Pinterest pins manually until API Standard access | Owner | Pinterest traffic starts now | 15 min |
| 8 | Send `/start` to @goingsocialdeals_bot | Owner | daily report via Telegram DM | 10 s |
| 9 | Fix GitHub billing or keep launchd; rotate Telegram bot token; change Cuelinks password | Owner | reliability, security | — |
| 10 | Write the "home temple for small apartments" and "car accessories worth buying" guides | Agent (seo-content) | SEO | auto once agents on |

## Targets vs reality (assumptions labelled)
Goal: 10 sales/day. At the India benchmark ~2% click→order (assumption until our own data), that needs ~500 qualified outbound clicks/day; at ~25% site click-out, ~2,000 visitors/day. Today: ~0.5 clicks/day. Recompute with real numbers once tracking IDs and Umami are live (`python3 scripts/earnings_report.py`).
