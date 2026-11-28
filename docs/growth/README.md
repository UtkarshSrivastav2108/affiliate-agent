# Growth engine: one verified product pool → one content engine → many authorized channels

## Platform matrix

| Platform | Implemented | Auto-publish possible | One-time setup | Blocked by official API |
|---|---|---|---|---|
| Telegram (@goingsocial) | ✅ (`telegram_post.py`) | ✅ already live | none | — |
| Pinterest | ✅ RSS feed | ✅ (Pinterest pulls `feed.xml`) | done | the API trial was denied; the RSS feed covers it |
| YouTube Shorts | ✅ (`auto_video_shorts.py`) | ✅ after re-auth | YouTube OAuth re-auth; API audit for public uploads | uploads from unaudited projects are forced private |
| Instagram Reels / photos / carousels | ✅ (`meta_publish.py`) | ✅ own account, after setup | docs/growth/meta-setup.md | Stories need a **Business** account; organic geo targeting doesn't exist |
| Facebook Page | ✅ (`meta_publish.py`) | ✅ own Page, after setup | same as Instagram | geo targeting limits visibility only; reach not guaranteed |
| WhatsApp Channel | ✅ text prep (`whatsapp_messages.py`) | ❌ | none | no official Channel publishing API; owner pastes the text |
| Newsletter | content snippets ✅ (in bundles) | depends on provider (website work) | choose a provider (MailerLite / Brevo / Kit) | — |
| Influencers | ✅ discovery + drafts | ❌ outreach by owner | `ENABLE_INFLUENCER_DISCOVERY=1` | — (we don't automate DMs) |
| Bing / IndexNow | ✅ (`indexnow.py`) | ✅ after the key file is deployed | copy key file to `deals-site/`, `ENABLE_INDEXNOW=1` | — |
| Google Discover | checklist (`discover-bing.md`) | n/a | website changes listed there | no guarantee of Discover traffic |

## Daily hooks (main wires these into `scripts/daily_run.py`; no new launchd jobs)

| After step | Command | Gate |
|---|---|---|
| `pool` (08:30) | `python3 scripts/content_engine.py --limit 10 --regional` | none (local files only) |
| `content_engine` | `python3 scripts/whatsapp_messages.py` | none (writes `data/whatsapp/<date>.md`) |
| `content_engine` | `python3 scripts/meta_publish.py prepare-media`, then copy `data/meta/media/*` → `deals-site/media/` before the build | none |
| `deploy` (09:00) | `python3 scripts/indexnow.py submit` | `ENABLE_INDEXNOW=1` |
| after deploy (≥09:15, so media is public) | `python3 scripts/meta_publish.py publish --source calendar` | `ENABLE_META=1` + `META_PUBLISH=1` + creds |
| `summary` (22:30) | `python3 scripts/meta_publish.py insights` then `python3 scripts/meta_publish.py report` | creds (otherwise "unavailable") |
| weekly | `python3 scripts/influencer_discovery.py` | `ENABLE_INFLUENCER_DISCOVERY=1` |

## Website changes needed (for the website agent)
- `max-image-preview:large`, plus ≥1200 px `og:image` per page. Details in `discover-bing.md`.
- Serve `deals-site/<indexnow-key>.txt` (from `data/indexnow/`).
- Serve `deals-site/media/` (copied from `data/meta/media/`, JPEG and MP4 files for Meta). Consider excluding `data/meta/media` from git, since it's about 4 MB per day of build artefacts.
- Optional, newsletter: signup form with double opt-in through the chosen provider. Bundles already include `newsletter` snippets with UTM tags.

## Owner one-time checklist
1. **Meta:** IG → Business account → link to the Facebook Page → create a Business Meta app → put `META_APP_ID` and `META_APP_SECRET` in `.env` → Graph API Explorer token → `python3 scripts/meta_oauth_setup.py`. Then, when ready, set `ENABLE_META=1` and `META_PUBLISH=1`.
2. **Regional clusters:** paste your exact city list into `data/regional/clusters.json` (the cities are currently empty). Optionally turn on extra languages (`languages.extra_enabled`); those captions are marked "needs native QA".
3. **IndexNow:** deploy the key file, then set `ENABLE_INDEXNOW=1`. Bing Webmaster: import the site from Search Console.
4. **Influencers:** set `ENABLE_INFLUENCER_DISCOVERY=1` if you want weekly lists, then send the drafts yourself.
5. **Newsletter:** pick a provider. Free tiers per platforms.md: MailerLite 250 subscribers, Brevo 300 emails per day, Kit 10k subscribers. Check the live pricing pages.
6. **Commission per platform:** create Amazon tracking IDs per channel (`AMAZON_TAG_INSTAGRAM`, `AMAZON_TAG_FACEBOOK`, …), so commission can be attributed to each.

## Analytics
- Every link follows `utm.md`.
- `meta_publish.py report` joins three sources into `data/regional/report-<date>.md`:
  - Meta insights: `reach`, `views`, interactions.
  - Umami clicks per `utm_campaign`.
  - The earnings log.
- Anything missing is shown as "unavailable", never estimated.
