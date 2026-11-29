# Operations: tools, credits, recipes

## vidIQ (claude.ai connector, login growthvectordemo)
- **Account check:** `vidiq_social_account_list` (platform INSTAGRAM) → id `40122307210748322`, canPublish true.
- **Token expiry:** any insights call returning `owner_token_inactive` → `vidiq_social_account_connect` (platform INSTAGRAM, mode oauth, platformAccountId) → show the `authorizationUrl` to the user → after "done", confirm with account_list. This happened on 29 Nov.
- **Insights (free):** `vidiq_instagram_owner_insights`
  - mode `reels`, limit 25 (returns ~12/page), page with `until = nextUntil`. Fields: playCount, skipRate, avgWatchTimeMs, shares, saves, durationSeconds.
  - `mediaIds` (≤10) for full captions + native reach/views.
  - mode `account`: `reach`/`follower_count` time_series; `reach` total_value with `breakdown follow_type` for the non-follower share.
  - Responses carry long signed thumbnail URLs — for big pulls, delegate to a subagent that extracts fields with a script into JSON in the scratchpad.
  - Quick check of the newest reel: mode reels, limit 1.
- **Public data (5 credits/call):** `vidiq_ig_profile_reels` (when the token is dead). Shortcode → timestamp: `(id >> 23) + 1314220021721` ms.
- **Outliers (5 credits):** `vidiq_instagram_tiktok_outlier_search`, platforms instagram, descriptionLanguage ["hi","en"], audienceQuery `Culture/Region: India/Hindu devotional; Global: false; Demographics: Hindi-speaking adults 18-44, Shiva bhakts;`, use durationMin/Max buckets for length research.
- **Teardown (10 credits):** `vidiq_watch_shortform_content` with a custom prompt → poll `vidiq_job_poll`.
- **Voiceover (≤28 credits per 1,000 chars):** `vidiq_voiceover_list_voices` (language hi) → voice **Raju — "Clear, Natural and Warm"** `zT03pEAEi0VHKciJODfn` (male Hindi). Use `scriptLines` (one line per scene); result gives per-line `audioUrl` + `startSeconds`. Download each to `audio/line_N.mp3` with curl. A `[softly]` tag on line 1 works.
- **Credits:** plan = 150/month, resets on the 23rd. On 29 Nov ~40 left. Image generation in vidIQ = 22 credits/image (too expensive). Music generation 25.
- **Upload:** `vidiq_video_upload` with `localFile {path, sizeBytes (wc -c), contentType video/mp4}` → it returns a shell command → run it verbatim (Bash, long timeout) → call again with `uploadId` until `status: ready`.
- **Schedule:** `vidiq_social_post_draft_create` (media `[{type: video, id: uploadId}]`, text, `publishAt "YYYY-MM-DDTHH:MM:00+05:30"`, destinations `[{platform: INSTAGRAM, platformAccountId}]`) → show account, video, caption, time, cost → only after the user's "haan": `vidiq_social_post_publish(postId, revision)`. Scheduled posts live on vidIQ's servers (laptop can be off) but need the IG connection alive.
- **Change/cancel a scheduled post:** `vidiq_social_post_draft_update` with `replaceScheduled: true` (cancels + redrafts) → publish again after approval. Don't attempt in the last few minutes before go-time. After posting, captions can be edited in the IG app.
- **Status:** `vidiq_social_post_status(postId)` → permalink once live.
- The draft route can't add the AI-content label (`vidiq_instagram_publish_reel` can, but has no scheduling).
- Stories cannot be posted or scheduled through vidIQ.

## Building reels locally
- `scripts/make_prayer_reel.py` (see scripts/README.md): images + lines + per-line voiceover → 1080×1920 30 fps MP4 with blur-in open, Ken Burns zoom, crossfades, karaoke gold text, original tanpura-like drone, loudnorm −14 LUFS.
- Then run `python3 ~/.claude/skills/instagram-travel-reels/scripts/check_reel.py <mp4> --frames <dir>` and look at `sheet.png`.
- Needs: ffmpeg, Pillow with raqm (Devanagari shaping), macOS Kohinoor Devanagari font. The Mac's ffmpeg lacks drawtext/subtitles filters — that's why text is rendered with Pillow.

## Image/AI options tried (don't repeat the dead ends)
- OpenAI Images API (`chatgpt-image-latest`, `gpt-image-2.6` available on the key) → **needs prepaid API credits**; account had $0 ("credit_balance_exhausted"). ChatGPT Go ≠ API credits. Billing: platform.openai.com/settings/organization/billing (add card → Add credits → keep auto-recharge off → set monthly limit).
- Gemini API free tier → image models have quota **0** (`free_tier_requests, limit: 0`).
- Pollinations (free, no key) → wrong subject, 580×1015, watermark, 1 image/45 s. Unusable.
- Claude can't generate images; code art (PIL) makes symbols only (trishul/Om) — fine for quote-reel backgrounds, not deity faces.
- Blender 5.3 is installed (`blender -b -P script.py`): procedural metaball Shiva looked amateur; use Blender only for motion/particles over real images.
- Mac: M4 Pro, 24 GB RAM; local FLUX would need ~15–20 GB free disk (had ~9 GB).

## Music
- API/vidIQ posts can't use Instagram's music library → audio must be baked in (voiceover + the script's original drone). Popular bhakti songs only via manual in-app posting.
