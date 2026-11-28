# Skill: Reddit and forum outreach (human-in-the-loop)

**Supersedes `skills/02-reddit-reply-drafter.md`.** The old file stays for history; use this one. It adds a rule check before every draft, a link/no-link decision, scoring, other forums (Quora, TechEnclave, Team-BHP), and a human-review checklist.

Claude researches and drafts. **The owner reads, edits and posts every reply by hand from their own account.** Claude never posts, comments, votes, messages or logs in anywhere.

Reference files:
- `research/community-promotion-rules.md`: platform and subreddit rules
- `research/reddit-community-database.md`: tiers
- `docs/reddit-monitoring-workflow.md`: scoring, daily routine, log
- `data/products.json`: verified products only
- site pages in `deals-site/sitemap.xml`

## Inputs
- 1–5 thread URLs, **plus the thread text pasted by the owner** (title, post, existing top answers). Reddit is not readable from Claude's tools, so pasted text is required for Reddit threads.
- The subreddit or forum's rule text, pasted, or a log entry showing the rules were checked within 90 days. If neither is available, assume **no links**.
- Optional: the asker's country or city, budget, and how many of the owner's comments in this community mentioned our site recently.

## Steps
1. **Read the whole thread.** Note what the asker wants (item, budget, room or car, constraints) and what the top answers already say.
2. **Find what's missing.** Look for an unanswered sub-question, a missing spec (capacitor vs battery, 60 vs 90 cm chimney, idol size for the room), a regret to warn about, or a cheaper or better option. If nothing is missing, **stop and recommend skipping.**
3. **Score it** with the 0–100 model in the workflow doc. Buyer intent counts most. If the score is under 50, recommend skipping or "research only".
4. **Check the rules.** Quote the rule that decides links. Bans self-promotion → no link, no site mention. Silent → no link. Explicitly allows disclosed links to your own content → a link is possible.
5. **Decide: link or no link.** Link only if ALL of these hold:
   - the rules allow it;
   - the asker is in India or buying for delivery in India;
   - one of our pages answers the question better than the comment alone can;
   - the owner hasn't mentioned the site in this community in the last 4 comments;
   - the question isn't about religious practice or ritual.

   Otherwise, no link. **The link always goes to our own page, never to an Amazon or other affiliate URL.**
6. **Draft.**
   - Answer first, with 2–3 specific options or criteria and one honest pro and con each.
   - Use the asker's budget and units (₹, cm/inches).
   - No prices or star ratings copied from Amazon.
   - Use only products from `data/products.json` or general types and criteria.
   - Plain, short sentences in the community's tone.
7. **Disclosure.** If the site is mentioned or linked, end with one line, e.g. "Disclosure: that's my own page; it has affiliate links (I earn a small commission)." If there's no mention, no disclosure is needed, but never imply you have no connection.
8. **Make it unique.** Each draft is written fresh for its thread. Never reuse a paragraph across communities. If two threads ask the same thing, change the structure and examples, not just the wording.
9. **Human-review checklist.** Output the checklist below. The owner ticks it before posting.

## Output format (per thread)
```
THREAD: <url> | <platform/sub> | posted <date or "unknown">
ASKER WANTS: <one line: item, budget, constraints, location>
ALREADY ANSWERED: <one line>   MISSING: <one line>
SCORE: <0–100> (intent x/30, match x/20, fresh x/15, gap x/10, value x/10, links x/10, geo x/5)
RULE: "<quoted rule>" (source, date checked) → LINK ALLOWED: yes/no
DECISION: post with link / post without link / research only / skip, because <reason>
DRAFT:
<reply text>
[Disclosure line, only if the site is mentioned]
REVIEW CHECKLIST:
[ ] I read the full thread and the reply adds something new
[ ] Every claim is true; no invented personal experience ("I bought…", "my mom loves…") unless the owner actually did it
[ ] Rules re-checked today; link only if explicitly allowed
[ ] No Amazon/affiliate URL in the comment; at most 1 link, to our page
[ ] Disclosure present if the site is mentioned
[ ] Not identical to any other comment I've posted
[ ] Under today's limit (≤3 product replies/day, ≤1 per sub/day, ≤1 in 5 comments mention the site)
[ ] Logged in research/reddit-outreach-log.md
```

## When NOT to link (answer without a link, or skip)
- The rules ban self-promotion or links, or are silent and unconfirmed.
- Religious-practice questions (how to worship, ritual rules, auspiciousness): answer from tradition, or skip.
- The asker is outside India and isn't buying for delivery in India (an amazon.in link is useless to them).
- Earphones, headphones or speakers under ₹3,000 MRP (Amazon.in pays 0%; help without a link if at all).
- The thread is older than 7 days, locked, or already well answered.
- You mentioned the site in this community within your last 4 comments.
- The page you'd link doesn't directly answer the question.
- Team-BHP, DesiDime and Hacker News: never link (see the rules file).

## Never
- Never post, comment, vote, message, follow or log in on anyone's behalf. Never automate a browser session or schedule posts.
- Never scrape Reddit or call `reddit.com/...json`, use mirrors or proxies to get past blocks, or bulk-collect threads.
- Never invent experience, ownership, family stories, results, subscriber counts, dates or rules.
- Never post identical or near-identical comments in different threads or communities.
- Never put Amazon, Cuelinks, Wishlink or other affiliate URLs, or shortened or cloaked links, in a comment.
- Never hide the connection ("found this site…") or use alt accounts, vote swaps or "DM me for the link".
- Never argue with moderators. If a comment is removed, accept it, log it, and downgrade that community's tier.
- Never attach health, astrology or "brings prosperity" claims to products.

## Relation to `skills/02-reddit-reply-drafter.md`
This skill replaces it. What carries over: drafts only, owner posts, disclosure, a 3–5 replies/day cap, and participating normally. What changed:
- Links go only to our pages and only when the rules explicitly allow it. The old skill allowed a site mention whenever the subreddit didn't ban it.
- Every thread gets a score and a quoted rule check.
- Explicit no-link cases (religious practice, outside India, 0%-commission audio).
- A human-review checklist and a log entry.
- Coverage of Quora, TechEnclave, Team-BHP and DesiDime.

Do not delete the old file.
