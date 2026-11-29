# Owner actions — the only steps that need you (29 Nov 2026)

Everything else runs by itself. Each item below needs your account, your licence decision or your camera.
Status column = what is verified today, not what is hoped.

| # | Action | Why only you | Status today |
|---|--------|--------------|--------------|
| 1 | GA4 read access (one time, ~3 min) | Google sign-in on your account | Not connected (`GA4_REFRESH_TOKEN` absent) |
| 2 | Hindi voice licence: read once, decide | Legal decision | Assumed allowed (`video_voice.hindi_commercial_ok: true`) — not confirmed |
| 3 | Exact product photos | Your own photos | 0 of 112 products |
| 4 | Amazon Creators API keys | Needs your Associates account to qualify | Not eligible yet (0 orders) |
| 5 | Meta / Instagram publishing | Facebook/Instagram login + app review | Not connected (reels are generated as packages only) |
| 6 | Google OAuth app: publishing status | Google Cloud console on your account | Unknown — check (affects GSC/YouTube/GA4 tokens) |
| 7 | Going live: merge the review branch | Your go-ahead | Branch `wip/2026-11-29-seo-images-wishlink-video` not merged |

---

## 1. GA4 read access (dashboard sessions, organic visits, affiliate clicks)
Verified in code (scripts/ga4_oauth_setup.py): it reuses the Desktop OAuth client already in `.env`
(`YT_CLIENT_ID`, Google Cloud project 745154371431, where the Google Analytics Data API is enabled), asks only for
`analytics.readonly`, **tests that it can read GA4 property 566100170 before saving**, then stores
`GA4_REFRESH_TOKEN` + `GA4_PROPERTY_ID` in `.env`. No secret is printed.

```bash
cd ~/GoingSocial/affiliate-agent && git pull -q
python3 scripts/ga4_oauth_setup.py          # browser opens -> sign in with the Google account that can view GA4
bash scripts/cutover.sh secrets             # copies the new token into the cloud secret
```
- "Access blocked / app not verified": your account must be a **test user** of the OAuth consent screen (Google
  Cloud console → APIs & Services → OAuth consent screen → Test users), or the app must be "In production" (item 6).
- "Could not read GA4 property": the signed-in account has no access to the property → GA4 Admin → Property access
  management → add that account as Viewer.
- Done when the encrypted dashboard's "SEO & analytics health" shows GA4 numbers instead of "Not connected".

## 2. Hindi voice licence (videos)
The Hindi voice is Piper `hi_IN-rohan-medium`, trained on IIT Madras "Indic TTS" data. Read the licence once:
https://www.iitm.ac.in/donlab/indictts/downloads/license.pdf
- Allows commercial use → nothing to do.
- Does **not** allow it → in `data/automation.json` set `"video_voice": {"hindi_commercial_ok": false}` and push.
  Hindi videos then never publish (status BLOCKED_AUDIO_FAILURE) until another openly licensed Hindi voice is wired in.
  This is a one-time licence switch, not a per-video approval.

## 3. Exact product photos (website + videos)
Biggest visible upgrade available right now: an exact photo replaces the "Photo on Amazon" panel or the "Similar item"
photo on every page, and lets devotional products get videos.
1. Photograph the product yourself (daylight, plain background, product filling the frame, at least 500 px).
2. Name the file by the ASIN (it's in the product URL `/p/<asin>.html`): `B0C5MT21KB.jpg`.
3. Drop it in `owner-photos/` and run:
```bash
python3 scripts/image_library.py owner-import        # or: owner-add B0C5MT21KB ~/Desktop/photo.jpg
python3 scripts/image_library.py owner-status        # how many products have your photo
git add deals-site/assets/products/owner data/image-library.json data/media/owner && git commit -m "Owner photos" && git push
```
Automatic: ASIN check, size/blank check, turned upright, **all metadata incl. GPS location removed**, website copy
(800 px) + video copy (1600 px), "Similar item" photo replaced. Originals stay out of git (`owner-photos/` is ignored).
Report: `reports/owner-photos.md`. iPhone HEIC: share/export as JPG first.

## 4. Amazon Creators API (real Amazon product photos)
PA-API 5 is being retired; its successor is the **Creators API**. Amazon gives access only after the Associates
account has about **10 qualifying sales in the last 30 days**. When eligible:
1. Associates Central → find **Creators API** (under Tools) → create credentials (Credential ID + Secret).
   India uses the EU region (token endpoint `api.amazon.co.uk`); the code already uses it.
2. `python3 scripts/set_key.py AMAZON_CREATORS_CLIENT_ID` and `python3 scripts/set_key.py AMAZON_CREATORS_CLIENT_SECRET`
   (hidden input, saves to `.env` and the cloud secret).
3. Nothing else: the morning `images` step fetches image URLs (kept max 24 h, refreshed daily, never downloaded) and
   they outrank similar-item photos automatically. Check: `python3 scripts/amazon_creators.py refresh`.

## 5. Meta / Instagram publishing
Reels are generated with captions in `data/media/instagram/` but not posted. To post automatically
(steps verified against scripts/meta_oauth_setup.py; full guide docs/growth/meta-setup.md):
1. Instagram (@formless.realm_) is a **Professional** account linked to the Going Social Facebook Page.
2. developers.facebook.com → create an app (type Business); you are its admin, so it works in Development mode for
   your own Page/Instagram **without App Review**.
3. `python3 scripts/set_key.py META_APP_ID` and `python3 scripts/set_key.py META_APP_SECRET` (hidden input).
4. Graph API Explorer → pick the app → permissions `pages_show_list, pages_read_engagement, pages_manage_posts,
   instagram_basic, instagram_content_publish, instagram_manage_insights` → Generate Access Token.
5. `python3 scripts/meta_oauth_setup.py` → paste that token at the hidden prompt → confirm the Page + Instagram
   account (saves a non-expiring Page token to `.env`).
6. Switch on: `python3 scripts/set_key.py ENABLE_META` and `python3 scripts/set_key.py META_PUBLISH` (value `1`).
Not verified today: no Meta token exists, so nothing has been posted.

## 6. Google OAuth app publishing status (check once)
Google Cloud console → project 745154371431 → APIs & Services → OAuth consent screen → **Publishing status**.
If it says **Testing**, Google expires refresh tokens after 7 days — GSC, YouTube upload and GA4 would stop working
about a week after each sign-in. Click **Publish app** (In production). For your own account the "unverified app"
screen is fine; nothing else changes.

## 7. Going live
Review branch on GitHub: `wip/2026-11-29-seo-images-wishlink-video`. Merging it into `main` = the next scheduled
morning run (08:30 IST) deploys the site and the video pipeline starts publishing (YOUTUBE_UPLOAD=1 is on).
Tell Claude "merge the review branch" when you want it live.
