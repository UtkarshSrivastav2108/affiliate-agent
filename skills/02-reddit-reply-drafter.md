# Skill 02: Reddit Reply Drafter

Help the owner answer real buying questions on Reddit. Claude drafts; the owner reads, edits and posts each reply by hand from their own account.

## What this skill does NOT do
- No automated posting or commenting in other people's threads, no browser automation of a logged-in Reddit session.
- No scraping Reddit's `.json` feeds (Reddit's data terms require the official API).
- No pretending to be an unaffiliated shopper. If a reply mentions our site or channel, it says so.
These protect the Reddit account and, because spam reports trace back to the affiliate tag, the Amazon Associates account.

## Input
The owner pastes 1-5 thread URLs or the thread text (found by browsing r/IndiaShopping, r/GadgetsIndia, r/IndianHomeDecor, r/hinduism, etc. with Reddit's own search for "best under", "suggest", "which one").

## Output per thread
1. One line: what the person wants and their budget.
2. A draft reply that:
   - answers the actual question first, with 2 concrete options from `data/products.json` (or general advice if nothing fits) and one honest pro and con each;
   - contains no affiliate links in the comment;
   - if it mentions our site, ends with a disclosure such as: "full disclosure: i run a small deals page (goingsocial-deals.netlify.app), links there are affiliate links."
   - follows the subreddit's rules; if the subreddit bans self-promotion, the draft leaves the site out entirely.
3. A flag if the thread is older than a few days or already well answered (skip it).

## Limits
At most 3-5 replies a day from one account, and the account should also comment normally (not only about products). Accounts that only post links get banned.
