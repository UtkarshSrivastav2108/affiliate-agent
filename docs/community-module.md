# Reddit + Quora community module

Written 29 Nov 2026. Goal: minimal daily manual work. Every day the module finds discussions, writes helpful answers, links our product pages, and keeps copy-ready drafts. **No daily review is required.** The owner acts only when they choose to post (Quora and manual Reddit), or to approve a third-party Reddit post.

Code:
- `scripts/community_common.py`: store, lifecycle, rules, link policy, quality gates, Reddit client, own-subreddit preconditions
- `community_discover.py`
- `community_draft.py`
- `community_publish.py`: own-subreddit auto-publish and the daily report
- `community_review.py`: optional CLI

Prompts: `agents/community-discovery.md`, `agents/community-drafts.md`. Data: `data/community/`. Tests: `tests/test_community.py`.

## What runs automatically, what needs setup, what needs platform approval
| | Status |
|---|---|
| **Automatic every day** (once `ENABLE_COMMUNITY=1`) | Discovery (isolated web-only agent; the Reddit API too if credentials exist), quality-gated drafts with product paragraph + link + disclosure, daily report with copy-ready texts, summary row, owner notification |
| **One-time setup** | `ENABLE_COMMUNITY=1`. Optional: own subreddit (see preconditions) and `AMAZON_TAG_REDDIT` |
| **Needs platform approval / blocked** | Reddit API posting. Reddit stopped accepting new public Data API requests after 31 Oct 2026 (official changelog below). Quora has no publishing API at all. |

## Schedule
Step `community` runs inside the existing daily job `com.goingsocial.daily` at **09:00 IST**. If the Mac is asleep, it runs once on wake.
- Sequence: discover → draft → `community_publish.py auto` (does nothing unless every precondition holds) → report.
- No new launchd job or workflow.
- The daily summary row "Community (Reddit/Quora)" and the owner notification show the ready count and the top 3.

## Lifecycle
`discovered → draft_generated → ready → approved → published | rejected | skipped | failed`
- **ready**: passed every automated quality gate. Ready to post, **no action required**. The first-version `pending_review` status is renamed automatically, with a history note.
- **skipped**: failed a gate. The reason is in the history; examples are a sensitive topic, low relevance, near-duplicate, wrong language or wrong structure.
- **approved**: needed only to post through the Reddit API to a third-party subreddit (`approve <id>`), or as the implicit step before `mark-posted`.
- Every item keeps `history[]` entries of the form `{at, from, to, actor: auto|cli|migration, note}`. Disallowed transitions raise errors.

## Quality gates (all automatic, `community_draft.py` + `cc.validate_draft`)
1. **Relevance:** at least 20 of 40 relevance points (shared terms with a verified product), or the item is skipped. Each product is only included if it clears the threshold for that discussion, with at most 2 products per answer.
2. **Sensitive topics** (checked on the question):
   - self-harm, medical, legal and financial distress → **skipped**;
   - religious practice (rituals, worship, vastu, "which side/direction", "can I keep/paste …") → **answer-only** (no product, no link). The "On which side of the wall … Lord Shiva" question is answer-only.
3. **Answer-first structure:** at least 2 helpful sentences before any product mention or link, and no promotion in the opening paragraph. The agent writes only the answer; Python appends the product paragraph, the link and the disclosure.
4. **Length:** Reddit comments 60–300 words, Quora answers 100–500 words.
5. **Links:** see the link policy below. At most 2 links. No price, discount, rating or stock claims.
6. **Disclosure:** whenever a link or product appears, the draft ends with "Disclosure: I run Going Social Deals and may earn a commission if you buy through this link." If a product is named without a link, it uses the variant "… from purchases."
7. **Near-duplicate check:** 5-word shingle Jaccard ≥ 0.5 against earlier drafts.
8. **Language match:** a Devanagari question needs a Devanagari answer, and the other way round.

Forbidden subreddits never reach the agent. A product is promoted in third-party communities at most once in 30 days.

## Link policy (`cc.link_policy`, `cc.product_link`)
**Quora:** our product page, with `?utm_source=quora&utm_medium=answer&utm_campaign=<item id>`.
- `https://goingsocial-deals.netlify.app/p/<ASIN>.html` once the website agent creates it;
- until then, `…/picks.html?…#<ASIN>`.
- **Never** an Amazon or affiliate link.

**Reddit**, by subreddit rules:

| Rules | Link |
|---|---|
| Verified to allow affiliate links | Direct tagged Amazon link (`AMAZON_TAG_REDDIT` if set, else the main tag), or our own network share link |
| Allow links but not affiliate, rules silent, or rules unverified | Our product page with `utm_source=reddit_<sub>`. The report warns "rules not verified: read the subreddit rules first". |
| Forbid links or promotion | No link and no product (answer only) |
| Answer-only or sensitive community/topic | No product |
| Own subreddit | Our product page; never affiliate (`content_rules.affiliate_links: false`) |

## Daily report (`data/community/reports/<date>.md`)
1. A four-way table: **Automated discovery | Automated draft generation | Authorized automatic publishing** (with every blocker) **| Manual publishing required by platform limits**.
2. Top opportunities.
3. **Quora top 3 copy-ready answers**, each with the exact question URL and the full text in a code block.
4. Every other ready draft, fully formatted.
5. Previous posts' performance:
   - Reddit: score and comment count of OUR items via `/api/info`, only when credentials exist;
   - Quora: owner-marked URLs, metrics "unavailable" (no API, no scraping).
6. Published today, failures, and items skipped by gates.

## Own-subreddit auto-publish: every precondition is required
Each failed precondition appears as a blocker in the report.
1. An entry in `data/community/owned-subreddits.json`:
   ```json
   [{"name": "GoingSocialDeals", "confirmed_by": "<owner>", "confirmed_at": "2026-12-01T10:00:00",
     "disclosure_phrase": "automated", "limits": {"per_day": 2, "product_cooldown_days": 14},
     "content_rules": {"site_link": true, "affiliate_links": false}}]
   ```
2. Reddit API credentials are present, the token works, and the account name is readable (`/api/v1/me`).
3. The account is a **moderator** of the subreddit (`/r/<sub>/about/moderators`).
4. The subreddit's sidebar or description contains the disclosure phrase (`/r/<sub>/about`).
5. `COMMUNITY_AUTO_PUBLISH=1` and `REDDIT_AUTO_POST=1`. The legacy name `COMMUNITY_REDDIT_PUBLISH` still works.

Third-party subreddits are never auto-published. `QUORA_AUTO_POST=1` is logged and ignored.

## Reddit client (`cc.Reddit`)
- OAuth2 "script" app with scopes `identity read submit`, by password grant or refresh token.
- Exponential backoff on 5xx and network errors (1, 2, 4, 8 s + jitter).
- `429` honours `Retry-After`. When `X-Ratelimit-Remaining` reaches 0, it waits for `X-Ratelimit-Reset`.
- Refreshes the token on expiry or on 401.
- Records the fullname of each published item so the report can show metrics.
- Errors never include passwords, secrets or tokens.

Auto-publish saves after every item. If one item fails mid-batch, the others keep their state. After a crash, a rerun resumes without re-posting anything already published.

## Reddit API access (official sources only, checked 29 Nov 2026)
- [Responsible Builder Policy](https://support.reddithelp.com/hc/en-us/articles/42728983564564-Responsible-Builder-Policy): "you must request access and get explicit approval before accessing any Reddit data through our API". It also says "Commercial use requires explicit written approval", and that developers should use the Developer Platform (Devvit), which counts bots and agents as apps.
- [Changelog, 8 Oct 2026](https://support.reddithelp.com/hc/en-us/articles/54353370049684-Changelog-October-8-2026): new requests for public API access are no longer accepted after **31 October 2026**, and public Data API apps and bots are moving to the Developer Platform.
- [Changelog, 10 Nov 2026](https://support.reddithelp.com/hc/en-us/articles/55472297340308-Changelog-November-10-2026): API access removal begins **12 January 2027** for apps and users that haven't registered, and the remaining public API access ends in **March 2027**.
- [Reddit Data API Wiki](https://support.reddithelp.com/hc/en-us/articles/16160319875092-Reddit-Data-API-Wiki): clients must use a registered OAuth token, send a descriptive User-Agent, and stay within 100 queries per minute per client id.
- [Developer Platform & Accessing Reddit Data](https://support.reddithelp.com/hc/en-us/articles/14945211791892-Developer-Platform-Accessing-Reddit-Data): separate sign-ups are needed for the Developer Platform and for non-commercial Data API use.

**Conclusion:** I could not find any official route for a new script app to get Data API access after 31 Oct 2026. Our account has no existing app or credentials (all `REDDIT_*` values are empty). **Reddit API publishing therefore stays disabled.** Reddit drafts are copy-ready for manual posting.

The only forward path for automating our own subreddit would be a separate **Devvit app** (TypeScript, installed by the moderator in our own subreddit, with scheduled `submitPost`). That is not built here and needs Reddit's Developer Platform terms. These quotes come from Reddit support pages through a search tool; reddit.com itself blocks automated fetching. Re-check the pages before applying.

**Quora** has no official public API for posting answers. Its developer API, Poe, is for AI models ([TechCrunch](https://techcrunch.com/2025/07/31/quoras-poe-is-releasing-an-api-for-developers-to-easily-access-a-boquet-of-models)). Browser automation would breach Quora's terms, so posting stays manual.

## Run locally
```bash
cd ~/GoingSocial/affiliate-agent
ENABLE_COMMUNITY=1 python3 scripts/daily_run.py --only community   # the daily step (discover + drafts + report)
python3 scripts/community_publish.py report                       # rebuild today's report
python3 scripts/community_review.py list                          # ready drafts
python3 scripts/community_review.py show <id> | copy <id> | open <id>
python3 scripts/community_review.py mark-posted <id> <url>        # after posting by hand
python3 scripts/community_review.py edit <id>                     # optional; gates re-run
python3 scripts/community_review.py approve <id>                  # third-party Reddit via API (needs API access)
python3 -m unittest tests.test_community
```

## Deal communities beyond Reddit/Quora (`scripts/community_forums.py`)
Covers Indian deal and shopping forums, public Facebook groups, product communities (pooja/devotional decor, home decor, kitchen, gadgets) and public Discord servers. **Nothing is posted, joined or messaged automatically.**

- **Discovery is weekly.** It runs on Mondays, or whenever the registry is older than 7 days, inside the existing community step. Like the rest of the module, it uses the isolated web-only agent (preflight-checked); the prompt is in `agents/community-forums-discovery.md`. Discovery never runs with `--dry-run` or `--no-agent`. Manual run: `python3 scripts/community_forums.py discover --force`.
- **Registry:** `data/community/communities.json`. Each entry records:
  - url, platform, topic
  - relevance (score and reasons; never commission)
  - public member count, only with its source and date
  - the community's own rules: `rules_url` plus an exact `rules_quote`
  - `link_policy` (affiliate_allowed / allows_links / no_links / unknown)
  - `submission_method` (deal_form / thread / comment / admin_approved / unknown)
  - required fields, format notes, account requirements, any official API
  - status and history

  Telegram channels found here are not stored. They belong to `data/telegram-growth/channels.json`; this registry only counts them in `telegram_refs`.
- **Status comes from quoted rules only.** It is decided sentence by sentence, and a negated "allowed" never counts as allowing.
  - **posting_allowed_manual:** the community's own rules explicitly allow deal or promotional submissions, and nothing in the quote forbids them.
  - **not_allowed:** the rules forbid promotion, affiliate links or links.
  - **needs_review:** no public rules were found, or the rules are mixed or unclear.
  - Owner override: set `override_status` and `override_note` on an entry. Overrides survive later refreshes.
- **Submissions** (`data/community/forum-drafts.json`):
  - Written only for posting_allowed_manual communities, from verified products, in our own wording, with no price, discount, rating or stock claims.
  - At most one per community per week, and the same product at most once per 30 days.
  - Link choice: a tagged Amazon link only when the rules allow affiliate links; otherwise our product page with `utm_source=forum_<site>&utm_medium=deal_post`; no link when links are forbidden. A disclosure is always added.
  - If a community requires a price, MRP or discount and we have no authorized verified price, the submission is **skipped: "needs verified price — skip"**.
  - Ready submissions appear in the daily report under "Deal communities beyond Reddit/Quora (manual publishing only)".
- **Facebook groups are never automated.** Meta deprecated the Facebook Groups API in Graph API v19.0 and removed the group permissions, including `publish_to_groups`, in April 2024. See the Meta developer community threads [584177870580474](https://developers.facebook.com/community/threads/584177870580474/) and [2076398286093257](https://developers.facebook.com/community/threads/2076398286093257/), and vendor notices such as [Sprinklr](https://www.sprinklr.com/help/articles/getting-started/meta-deprecates-facebook-groups-api/66229eb25f9dd9599d632712). I couldn't fetch Meta's own changelog page here, so these are the best available sources. The report lists public groups whose rules allow promotional posts, with ready text, for manual posting only.
- **Forum posting:** logged-in browser automation is out of scope. If a forum documents an official posting API, the registry stores it in `official_api`; none is used automatically.
