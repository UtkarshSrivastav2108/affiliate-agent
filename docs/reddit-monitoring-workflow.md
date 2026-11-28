# Reddit and forum monitoring workflow (manual, compliant)

Written 29 Nov 2026. The owner has about 45 minutes a day. Claude researches and drafts. **The owner reads, edits and posts every reply by hand.** Drafting rules are in `skills/reddit-forum-outreach.md`, and platform rules in `research/community-promotion-rules.md`.

## 1. What is allowed and what isn't
| Allowed | Not allowed |
|---|---|
| Google searches with `site:reddit.com` and the past-week filter, run by hand | Scripts that scrape Google or Reddit |
| Reddit's own search in a normal browser (Sort: New, Time: Past week) | Unauthenticated `reddit.com/...json` endpoints, bulk downloads, scraping |
| Opening individual threads, rules pages and wikis | Bots, scheduled posters, browser automation of a logged-in account |
| Google Alerts for a few phrases (emails you new Google-indexed pages) | Third-party "auto-reply" or "auto-DM" tools |
| A handful of saved search URLs in bookmarks | Vote requests, multiple accounts, DMs offering links |

**RSS.** Third-party guides (feeder.co) document `reddit.com/r/NAME/.rss` and `search.rss` feeds. I couldn't verify on Reddit's own help pages whether these feeds are permitted (they were blocked to the research tools). They are also unauthenticated machine endpoints, close in spirit to the `.json` rule. **Default: don't use them.** Use one only if the owner reads Reddit's current User Agreement and Data API terms and finds personal, low-volume RSS reading permitted. Log that check.

## 2. Discovery sources, in order
1. **Saved Google queries**: the 15-query queue in `research/reddit-thread-opportunities.md` §3, rotating through the rest of `research/reddit-search-query-library.md`. Always filter to the past week.
2. **Reddit search inside Tier 1/2 subreddits**: e.g. `reddit.com/r/CarsIndia/search?q=dashcam&restrict_sr=1&sort=new&t=week`, opened by hand.
3. **Manual browsing**: the "New" tab of the 3 provisional Tier 1 subreddits (r/IndianHomeDecor, r/CarsIndia, r/IndiaShopping), 2 minutes each.
4. **Other forums**: TechEnclave "Home Tech & Appliances Buying Help" (latest), Quora (devotional, décor, car, kitchen questions). Team-BHP and DesiDime are research only (no links; see the rules file).
5. **Google Alerts** (optional): `"shiva painting" reddit`, `"pooja mandir" reddit`, `"dashcam" CarsIndia`, delivered to business email (private).

## 3. Opportunity scoring (0–100)
Score every candidate thread before drafting. **Buyer intent carries the most weight.**

| Factor | Weight | 100% of weight | 50% | 0% |
|---|---|---|---|---|
| Buyer intent | **30** | Asking which item to buy now, with budget or specs | Researching, "thinking about" | Discussion or venting, no purchase |
| Category / page match | 20 | Exact match to a live page or guide (Shiva guide, car, kitchen essentials, décor, devotional) | Adjacent category | No page |
| Freshness | 15 | < 24 h | 1–3 days | > 7 days (cap the total at 30) |
| Answer gap | 10 | No good answer yet, or key question unanswered | Partly answered | Well answered (skip) |
| Commission value | 10 | Amazon.in rate ≥ 3.6% (home, automotive, beauty, devotional at an estimated 5%) | 2–3.5% | 0% (audio under ₹3,000 MRP) |
| Link permission | 10 | Rules explicitly allow a disclosed link to your own content | Rules silent | Links banned (score 0 here, but you can still answer) |
| Geography | 5 | Asker in India, or buying for delivery in India | Unclear | Outside India |

**Decision:**
- **70–100:** draft today. A guide link is allowed only if the link-permission score is 10.
- **50–69:** answer without a link if you have real expertise; otherwise skip.
- **30–49:** research only. Note the question for guide ideas.
- **< 30:** skip.

If rules ban self-promotion, never link, whatever the score. A religious-practice question (how to worship, ritual rules) gets no link, ever.

## 4. Daily 45-minute routine
| Minutes | Task | Output |
|---|---|---|
| 0–8 | Run 4–5 saved queries (rotate groups daily) plus the "New" tab of 3 Tier 1 subreddits | 5–10 candidate URLs |
| 8–12 | Score candidates, pick the top 2–3 | Scores in the log |
| 12–15 | Rule check for any subreddit not checked in the last 90 days | A row in "Rule checks" |
| 15–30 | Paste each thread into Claude with `skills/reddit-forum-outreach.md`, then edit the draft in your own words | 2–3 drafts |
| 30–37 | Post by hand; also leave 1–2 ordinary, non-promotional comments anywhere you genuinely care about | Posts |
| 37–42 | Check yesterday's replies: answer follow-up questions, and delete anything mods objected to | Updated "result" column |
| 42–45 | Note repeated questions under "Guide ideas" | Ideas list |

**Limits:** at most 3 product-related replies a day, and at most 1 a day per subreddit. At most 1 in 5 of your comments anywhere may mention our site. New account? Spend the first 2 weeks answering with no site mention at all.

## 5. Logging template
Create `research/reddit-outreach-log.md` when you first use this workflow (not created yet). Use this exact table:

```markdown
# Reddit / forum outreach log

| date | thread | sub | rule check | draft link? | posted? | result |
|---|---|---|---|---|---|---|
| 2026-11-30 | https://www.reddit.com/r/CarsIndia/comments/xxxx/ | r/CarsIndia | 2026-11-30: "no self-promo" → no link | no | yes | +12, OP replied, 0 clicks |

## Rule checks
| sub | date | quoted rule | decision |
|---|---|---|---|

## Guide ideas
| question pattern | times seen (dates) | existing page? | proposed guide |
|---|---|---|---|
```

How to fill the columns:
- **rule check**: date checked plus a short quote and the decision.
- **draft link?**: no / guide URL.
- **posted?**: yes / no / skipped (with reason).
- **result**: score after 48 h, replies, any mod action, and clicks if a separate Amazon tracking ID or UTM was used.

Use a separate Amazon tracking ID (e.g. `gsreddit-21`; Associates Central chooses the exact format) on the **site pages** you link from forums, plus `?utm_source=reddit&utm_medium=comment` on the guide URL. That way results can be measured without putting Amazon links in comments. The owner creates the tracking ID in Associates Central.

## 6. Turning insights into new buyer guides
- **Trigger:** the same question pattern appears **3+ times in 14 days**, or once in a megathread with an obvious gap. Example: chimney sizing in T2, which went unanswered.
- **Brief** (fill in and hand to Claude): the question in the asker's words, budgets mentioned, criteria owners care about (from Team-BHP and TechEnclave), regrets to warn about, which of our verified products fit, and what we cannot say (no prices or star ratings on the site).
- **Queue from this research (29 Nov 2026):**
  1. Car emergency kit (inflator, jump starter, glass breaker, dashcam). Source: T9, T20.
  2. Dashcam for Indian heat (capacitor vs battery, Starvis 2). Source: T18, T11–T13.
  3. Small-apartment pooja mandir: wood vs marble, size, placement. Source: T35, T36.
  4. Chimney sizing for Indian kitchens (60 vs 90 cm, filter vs filterless, noise). Source: T2, T8.
  5. Water purifier by TDS (UV+UF vs RO). Source: T4.
  6. Devotional gifting etiquette (gifting idols, Lakshmi-Ganesh pairs). Source: T37, T38.
  7. Art size above a sofa: add a section to the Shiva paintings guide. Source: T44, T45.
- **Close the loop:** once a guide is live, the next matching thread can link it, where the rules allow and with disclosure.
- **Review weekly:** the 3 best and 3 worst results, and whether the subreddit tiers in `research/reddit-community-database.md` need updating.
