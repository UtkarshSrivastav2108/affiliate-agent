# Skill: High-Ticket Finder

Find affiliate opportunities that earn the most **per click** (EPC) for our audience, verify them, and produce a ranked report for the owner to approve. This skill decides *what* to promote; `01-amazon-deal-hunter.md` handles Amazon product verification and `03-channel-publisher.md` handles publishing.

## When to run
- Weekly (Monday) for the opportunity report.
- Before adding a new category, store or network.
- When a network account (Cuelinks, EarnKaro, Wishlink, Amazon Influencer) is newly approved.

## Inputs
- `research/affiliate-market-2026.md` (commission table; refresh if older than 30 days)
- `data/products.json` (what we already promote), `data/posted.json`
- Audience facts from `STATUS.md` (Formless Realm devotional audience; Telegram size; site traffic)
- Owner's constraints: products rated 3.5★+, no prices published without PA-API

## Workflow
1. **Refresh commission facts.** Re-read official fee pages listed in the research file (Amazon fee schedule first). Note the date checked. If a rate changed, update the research file and flag it in the report.
2. **Pick candidate niches** where audience relevance is high and commission is not near zero. Default priority: devotional décor (Amazon ~5%, Wishlink, Meesho), home décor (Meesho 10-15%, Amazon 3.61%), beauty (Amazon 6.4%), fashion accessories (Amazon 5.63%, Myntra ~7.5%). **Exclude** Amazon electronics under ₹3,000 (0%) unless a network pays more.
3. **Discover products/offers** with `research-agent` subagents (web search only; no bulk scraping of Amazon, Flipkart or Meesho). Each returns ASIN or product URL, title, store, category and the URL where it was seen.
4. **Verify** each candidate:
   - Amazon: `python3 scripts/verify_asins.py <in> <out> 3.5` (live listing + rating). One run at a time; stop on captchas and retry hours later.
   - Other stores: open the product page once by hand or via the network's API; confirm it is live and the affiliate link resolves through the network.
   - **Price and stock** may be read for scoring and shown to the owner, but are **not published** unless PA-API (Amazon) or the network's feed supplies them at publish time.
5. **Score** (0-100) and rank (see below).
6. **Compliance check** every shortlisted item (see checklist).
7. **Write the report** to `reports/opportunities-YYYY-MM-DD.md` and stop for owner approval. Approved items are appended to `data/products.json`.

## Scoring (0-100)
| Factor | Weight | How to score |
|---|---|---|
| Expected EPC | 35 | conversion estimate × typical price × commission rate; normalise against the best item in the batch. Mark as **estimate**. |
| Audience relevance | 25 | 25 = directly matches Formless Realm/devotional or a category page with traffic; 10 = generic; 0 = off-topic |
| Commission quality | 15 | % rate and model (see below); 0 if rate is 0% or unknown |
| Social proof | 10 | rating ≥4.2 and many ratings = 10; 3.5-4.1 = 5; below 3.5 = exclude |
| Content fit | 10 | can it be shown in a reel / guide honestly without owning it? |
| Risk | −5 to 0 | regulated (finance, health claims), counterfeit-prone, high return rate |

## Commission model guide
| Model | Example | Scale fit for us |
|---|---|---|
| % of sale | Amazon, Meesho, Myntra | Good at volume; depends on AOV and rate |
| Fixed CPA | some brand/D2C programs | Good if approval and conversion are realistic |
| CPL | lead forms | Usually poor fit; quality checks reject leads |
| Recurring | SaaS tools | Best long-term value, needs a creator/business audience |
| Tiered | volume bonuses | Only matters after volume exists |

A high advertised rate is not a reason to promote. Weigh approval odds, conversion difficulty, payout delay, refund/return rate and traffic restrictions.

## Compliance checklist (all must pass)
- [ ] Link carries our tag (`formlessrealm-21`) or is our network/Wishlink link; never a bare store link.
- [ ] Disclosure present wherever it will appear (#ad / affiliate link / "As an Amazon Associate we earn from qualifying purchases").
- [ ] No price, discount %, rating or Amazon image published unless sourced from PA-API/feed at publish time.
- [ ] No fake urgency, fabricated reviews or claims of personal use.
- [ ] Not a regulated product needing special approvals (finance, medicines, supplements with health claims).
- [ ] The traffic source we plan to use is allowed by that program (e.g. some programs ban Telegram or coupon sites; check terms).

## Output format (`reports/opportunities-YYYY-MM-DD.md`)
```
## Summary
- Checked: <date>; sources refreshed: <list>
- Top 5 recommendations (one line each, with score)

## Ranked table
| # | Product / program | Store | Category | Commission (verified/estimate) | Est. EPC | Rating | Score | Destination (page/channel) |

## Facts vs estimates
- Verified: ... (with source + date)
- Estimated: ... (with assumption)

## Excluded and why
## Needs owner action (accounts, approvals)
```

## Failure handling
- Amazon captchas → stop, keep candidates in `data/candidates/`, retry later; never rotate IPs or user agents to evade.
- Unknown commission rate → score commission 0 and list under "needs verification".
- Network login/API unavailable → keep items as "pending network access"; do not publish bare store links.
- Conflicting rate sources → use the official page; if none, use the lower figure and mark Low confidence.

## Human approval
The owner approves the report before anything is added to `data/products.json`, posted to Telegram or deployed to the site.
