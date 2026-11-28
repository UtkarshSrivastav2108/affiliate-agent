# Telegram growth module

Grows Going Social Deals through other Telegram channels **only where we are invited or authorized**.
Everything is off by default. Nothing here messages people from a user account, DMs admins from the bot,
or spends money.

## What runs automatically (once switched on)

| When | Existing job | What happens | Switch |
|---|---|---|---|
| Daily 09:00 | `com.goingsocial.daily` → `daily_run.py` step `telegram_growth` | discovery (isolated web-only agent) → Bot API qualification → email reply check + outreach → report → report DM to the owner | `ENABLE_TELEGRAM_GROWTH=1` (outreach also needs `ENABLE_TELEGRAM_OUTREACH=1`) |
| Promo slots, default 11:00 and 20:00 (`TELEGRAM_PROMO_TIMES`) | `com.goingsocial.telegram-post` (08/11/14/17/20/23 h) → `run_scheduled_post.sh` → `telegram_growth_publish.py slots` | each slot runs once (ledger), on the first telegram-post run inside its 3 h window | `ENABLE_TELEGRAM_PROMOTION=1` |

No new launchd job or GitHub workflow is needed. `ops/com.goingsocial.telegram-growth.plist` exists but is
**not loaded**; it's only for running slots without the telegram-post job.

## Pipeline

1. **Discovery** (`telegram_growth.py discover`, daily when enabled). The Bot API has no channel search
   ([method list](https://core.telegram.org/bots/api#available-methods)), so a headless Claude agent with
   **only WebSearch/WebFetch** (same isolation + preflight as `discover_trending.py`) reads public
   directories (tgstat, telemetr.io, `site:t.me`, `t.me/s/<name>` previews) and returns usernames with
   evidence URLs. A promo policy, contact or price is recorded **only with an exact public quote and its
   source URL** (`agents/telegram-channel-discovery.md`). You can also `add <username>` yourself.
2. **Qualification** (official Bot API, read-only):
   [`getChat`](https://core.telegram.org/bots/api#getchat) gives the title, description and type, and
   [`getChatMemberCount`](https://core.telegram.org/bots/api#getchatmembercount) gives subscribers (stored with
   `fetched_at` and source; if it fails the count is "unknown", never estimated). Relevance 0–100 comes from
   public text only: topic (50), India audience (25), recent activity (15), public promo policy (10).
   Subscriber count and commission are not part of relevance.
3. **Registry** `data/telegram-growth/channels.json`. Statuses: `discovered → needs_review |
   promotion_allowed | admin_approval_required | paid_promotion | not_allowed → approved_for_publishing`.
   Every change is kept in `history` (timestamp, from → to, actor, note). `approved_for_publishing` is reachable
   only via `approve … --confirm-authorized owner|admin-authorized|partnership`, which records who, when,
   the basis and the campaign.
4. **Outreach.**
   - **Email** (automatic with `ENABLE_TELEGRAM_OUTREACH=1`). Only when the channel publicly invites promotion
     inquiries (quote + URL) and lists an email. One plain-text inquiry (honest identity, website, our
     Telegram, asks for the rate card, opt-out line). At most one follow-up after 7 days. Never again after a
     reply, decline or opt-out. Capped at `OUTREACH_DAILY_CAP`. Replies are found over IMAP via
     In-Reply-To/References.
   - **Telegram contact**: not automated. Bots can't start chats and user-account automation is out of scope.
     The report has a one-tap `https://t.me/<admin>?text=<inquiry>` link: you tap, review and send, then run
     `outreach-sent <u>`.
   - **Web forms**: not automated. The form URL is listed in the report.
   - **Paid placements**: the stated price, currency and booking process are recorded with evidence
     (`set-paid`), status `paid_promotion`. Nothing is ever paid. `TELEGRAM_PROMO_BUDGET_INR` is only shown in
     the report.
5. **Publishing** (`telegram_growth_publish.py`). After the one-time approval, posts go out at the slots
   without per-post review, but only if all of these hold:
   - `ENABLE_TELEGRAM_PROMOTION=1`
   - a fresh [`getChatMember`](https://core.telegram.org/bots/api#getchatmember) check shows our bot is
     **administrator with `can_post_messages`** ([ChatMemberAdministrator](https://core.telegram.org/bots/api#chatmemberadministrator))
   - the per-channel cooldown (24 h) is over
   - the per-channel daily cap (1, max 2) and global cap (5) aren't reached
   - a non-repeating draft exists: template rotation plus a near-duplicate check, with no prices, discounts,
     urgency, ratings or testimonials

   Our own @goingsocial gets at most `TELEGRAM_PROMO_OWN_DAILY` (1) promo post a day, never featuring a
   product `telegram_post.py` already posted that day (`data/history/telegram-times.json`). A link
   `t.me/<channel>/<message_id>` is recorded **only from Telegram's response**. Every attempt (published,
   failed or blocked) goes to `publish-log.json`. Flood control is honoured via `parameters.retry_after`
   ([ResponseParameters](https://core.telegram.org/bots/api#responseparameters)).
6. **Tracking.**
   - Every link carries `utm_source=telegram_<channel>&utm_medium=partner&utm_campaign=<campaign>`.
   - Visits per channel come from Umami (`UMAMI_API_KEY`, `UMAMI_WEBSITE_ID`); without it they show as
     "unavailable".
   - Commission comes only from `data/earnings-log.csv` rows tagged `campaign=telegram_<channel>` or with the
     channel's partner Amazon tracking ID (`set-tag <u> name-21`). With `TELEGRAM_PROMO_DIRECT_LINKS=1`,
     product links in that channel use the partner tracking ID, so Associates reports attribute commission.
   - Channel priority uses actual visits and commission per post when they exist, otherwise relevance.
7. **Report** `data/telegram-growth/reports/<date>.md`, plus a DM to the **owner's private chat** (the
   `owner_chat_id` that `daily_run.py` learns after you send /start to the bot). It is never posted to a channel.

## One-time setup

1. Send `/start` to the bot from your own Telegram account, so it learns your private chat for reports.
2. `.env` (values are never printed or committed):
   - `ENABLE_TELEGRAM_GROWTH=1`. Daily discovery uses the Claude plan.
   - Optional email outreach: `ENABLE_TELEGRAM_OUTREACH=1`, `OUTREACH_SMTP_HOST=smtp.gmail.com`,
     `OUTREACH_SMTP_PORT=465`, `OUTREACH_SMTP_USER=<a dedicated mailbox>`, `OUTREACH_SMTP_PASS=<app password>`
     (Gmail: Google Account → Security → 2-Step Verification → App passwords), `OUTREACH_FROM_NAME=Going Social Deals`,
     and optionally `OUTREACH_IMAP_HOST=imap.gmail.com`.
   - Optional analytics: `UMAMI_API_KEY`, `UMAMI_WEBSITE_ID` (Umami Cloud, free Hobby plan).
3. For each partner channel that agrees:
   - The admin adds our bot as **administrator with only "Post messages"**.
   - You run `python3 scripts/telegram_growth.py check-permissions <u>`, which must show `OK`.
   - Then `python3 scripts/telegram_growth.py approve <u> --confirm-authorized admin-authorized --note "admin agreed on <date>"`.
   - Optional: `set-tag <u> <partner-tracking-id-21>` (create the tracking ID in Associates Central → Manage Tracking IDs).
4. When you're ready for posts: `ENABLE_TELEGRAM_PROMOTION=1`. Preview first with
   `python3 scripts/telegram_growth_publish.py slots --dry-run --now 2026-12-01T20:05`.

## Daily owner commands

```
python3 scripts/telegram_growth.py list --status admin_approval_required
python3 scripts/telegram_growth.py show <u>
python3 scripts/telegram_growth.py outreach <u>          # inquiry text + one-tap Telegram link
python3 scripts/telegram_growth.py outreach-sent <u>
python3 scripts/telegram_growth.py set-status <u> not_allowed "admin declined"
python3 scripts/telegram_growth.py report --dm
```

## Still blocked by platform limits

- No automated Telegram DMs to admins (Bot API limit; user-account automation is out of scope).
- No channel search through the API (discovery depends on public directories).
- No posting anywhere our bot isn't an admin.
- Ad prices and policies exist only where channels publish them.
- Sales attribution needs Umami and per-channel tracking IDs or tagged rows in the earnings log.

Bot API facts were checked on core.telegram.org/bots/api (Bot API 10.5, 22 Nov 2026).
