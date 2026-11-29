# Hindi-first product-visual videos (fully autonomous)

One command runs everything: `python3 scripts/video_pipeline.py run`. The morning workflow (`morning.yml`) runs it daily after the deploy step. It publishes at most 1 video a day (`data/automation.json` → `video_pipeline.daily_cap`).

There is no manual approval step anywhere. A video is either READY, and then publishes automatically, or it gets a BLOCKED_* or SKIPPED_* status. In that case the run logs the reason and moves on to the next product.

The old static text-card Shorts stay paused (`shorts_paused: true`). This pipeline never falls back to them.

## Statuses

Only `READY` publishes. Every other status means the product is skipped.

| Status | Meaning |
|---|---|
| `READY` | All checks passed; publishes automatically |
| `BLOCKED_NO_VALID_PRODUCT_VISUAL` | No owner, brand or Openverse image passed every check |
| `BLOCKED_NO_VALID_CLICKABLE_PATH` | Our site page is missing, or the affiliate link lacks the platform tag |
| `BLOCKED_AUDIO_FAILURE` | TTS failed after 2 retries, the audio is silent or the wrong length, or the voice is not licensed for commercial use |
| `BLOCKED_DISCLOSURE` | The disclosure is missing, too small, too short, over the product, or missing from the caption |
| `BLOCKED_INVALID_VIDEO` | Wrong format or length, frame 0 is not the product, or the Hindi validator failed |
| `SKIPPED_INSUFFICIENT_FACTS` | The product type could not be recognised from its title or category |

## What one run does

1. **Language.**
   - At least 90% of videos are Hindi: `video_language.hindi_share`, default 0.90, clamped to 0.90–1.00.
   - The share is counted over the last 10 videos (`window`).
   - There is also a weekly cap, `english_max_per_week` (default 2). Once 2 English videos have been made in the last 7 days, the next video is Hindi.
   - English is chosen only when both rules allow it. Otherwise the video is Hindi.
   - Hindi text is always Devanagari. A validator rejects Roman-Hindi, Latin words and numbers. Names such as Amazon, Telegram and @goingsocial are allowed.
2. **Product choice.** A product is eligible only if its affiliate link is valid and the product is live. Eligible products are ranked by:
   - owner photos available: +3
   - brand image with permission: +2
   - audience fit: devotional +3, home decor +2, kitchen +1
   - clicks and commission, when `data/private/product-clicks.json` exists

   A product is skipped if it was published in the last 30 days, generated in the last 7 days, or had no valid visual in the last 7 days.
3. **Visual.** Sources are tried in this order:
   1. Owner media in `data/media/owner/<ASIN>/` (exact product).
   2. A brand image from `data/brand-images.json`, used only if a permission note is recorded (exact product).
   3. An Openverse "similar product" image.

   Amazon images and affiliate-network images are never used.

   An Openverse candidate is used only if it passes every check:
   - **Licence:** CC0, Public Domain Mark or CC BY. NC, ND and BY-SA are not allowed; share-alike would force the whole video under CC BY-SA.
   - **Source:** the host is not Amazon or an affiliate network, and the image is not marked mature.
   - **Resolution:** at least 600 × 900 px.
   - **Relevance:**
     - The title has a core product word.
     - The tags have a product word.
     - For deity or animal products, the title also names a product-scale object: painting, canvas or artwork for paintings; idol, murti, figurine or showpiece for idols. "Statue" alone doesn't count, because it is often a monument.
     - The title must not name a place, such as a temple, museum, monument, fort or park.
   - **File:** the download is a valid, non-blank image.

   A candidate that fails any check is rejected and the next one is tried. The list is bounded: at most 20 results for the type's query, plus one variant query (the English noun) when it differs. If nothing passes, the status is `BLOCKED_NO_VALID_PRODUCT_VISUAL` and the product is skipped.

   A similar image that passes publishes automatically. It always shows the label "मिलता-जुलता उत्पाद" ("similar product") on screen, and the description and caption carry the CC attribution. Image metadata is recorded in `data/media/visuals.json`.
4. **Script.** The script is deterministic and built only from facts. Lines:
   1. **What it is:** the product type from its own title, mapped to a fixed Hindi noun.
   2. **Similar or available:** says the screen shows a similar product and the real one is on Amazon, or that this product is on Amazon.
   3. **Why people buy it, plus features:** a fixed `WHY` phrase per type, then up to 2 features matched in the product's own title (e.g. फ्रेम के साथ "framed", कैनवास "canvas", पीतल "brass", टाइप-सी चार्जिंग "Type-C charging"). Features are written as number-free Hindi.
   4. **Where:** the platform CTA (always `lines[3]`).
   5. **Disclosure.**

   The script never contains prices, ratings, offers or numbers. If the voice-over would run past 25 s, the feature list is dropped and the line is voiced again once.
5. **Voice.**
   - Piper `hi_IN-rohan-medium` for Hindi and `en_US-ljspeech-medium` for English.
   - Both download on demand into `~/.cache/goingsocial/piper` and are never committed.
   - Each line is retried 2 times. If it still fails, the status is `BLOCKED_AUDIO_FAILURE` and the product is skipped.
   - An `alimiter` (limit 0.89) keeps TTS peaks from clipping; the maximum level is about −1 dB.
   - macOS `say` (Lekha) is only a local fallback. Apple's licence allows personal, non-commercial use only, so those videos are blocked.
6. **Render.** ffmpeg makes a 1080 × 1920, 30 fps video, 12–25 s long, with no music.
   - Product area: y 400–1180, Ken Burns zoom on stills. Owner clips are used as is, with their audio removed.
   - Text: Pillow and raqm render Devanagari as PNG overlays.
   - Layout: headline above the product; similar-product label, subtitle and disclosure below it. Nothing sits on top of the product.
7. **Validation.** See the status table above.
   - Frame 0 must show the product: the mean difference from the visual must be 22 or less.
   - Audio must be present, louder than −50 dB, and within 0.6 s of the video length.
   - Destinations carry UTMs: `utm_source=<platform>&utm_medium=video&utm_campaign=hindi_video_<asin>`, or `english_video_<asin>` for English videos.
8. **Publish gate.** Only READY videos pass; there is no override. The gate re-checks:
   - the product is still live
   - the link and platform tag (YouTube `goingsocialyt-21`, Instagram `goingsocialig-21`)
   - the visual's licence and relevance
   - every validation check
   - the CTA matches the platform
   - the file hash is unchanged since validation
   - the product has not been published before
   - the English share

   All platforms are validated before anything publishes, so there are no partial publishes.
   - **YouTube:** uploaded with retries and exponential backoff. Needs `YOUTUBE_UPLOAD=1`.
   - **Instagram:** a package is written to `data/media/instagram/<id>/`. Once `ENABLE_META=1`, `META_PUBLISH=1` and the Meta token are set, it is published automatically through `meta_publish.py`.
9. **Monitoring only.** None of these outputs asks for an action:
   - `data/media/video-log.json` logs every event, with the reason for each skip.
   - A Hindi daily report goes to `reports/video/<date>.md`.
   - The daily summary has a "वीडियो रिपोर्ट" ("video report") section.
   - The admin dashboard has a video section showing products processed, videos generated, published and skipped (with reasons), image failures, voice failures, publish failures and external-auth problems.

## YouTube purchase path

YouTube Shorts description links are not clickable. `youtube_profile_link_confirmed` is an optional upgrade flag; it never blocks publishing.

| Flag | CTA | Meaning |
|---|---|---|
| `false` (default) | उत्पाद देखने के लिए Telegram पर @goingsocial खोजें | Search @goingsocial on Telegram to see the product |
| `true` | उत्पाद देखने के लिए चैनल के प्रोफाइल पर दिए गए लिंक पर जाएं | Tap the link on our channel profile to see the product |

The Telegram CTA is a path that works today. Our YouTube token is upload-only, so the pipeline cannot read or set the channel's profile links through the API. The link to put on the channel profile is stored as `youtube_channel_profile_link`:
`https://goingsocial-deals.netlify.app/?utm_source=youtube&utm_medium=social&utm_campaign=channel_profile`

Other CTAs:

| Platform | Hindi | Meaning |
|---|---|---|
| Instagram | उत्पाद देखने के लिए प्रोफाइल में दिए गए लिंक पर जाएं | Tap the link in our profile to see the product |
| Telegram / website | उत्पाद देखने के लिए नीचे दिए गए बटन पर क्लिक करें | Tap the button below to see the product |

Telegram product posts get an inline button "उत्पाद देखें" ("view product") with a validated affiliate URL carrying `goingsocialtg-21`. Coupon posts get a "डील देखें" ("view deal") button.

## Commands

```bash
python3 scripts/video_pipeline.py run --dry-run          # what would happen (writes nothing to the log)
python3 scripts/video_pipeline.py run --no-upload        # full render + Instagram package, no YouTube upload
python3 scripts/video_pipeline.py run                    # the scheduled run (uploads when YOUTUBE_UPLOAD=1)
python3 scripts/video_pipeline.py render --product-id B07WMS7TWB --platform youtube --lang hi
python3 scripts/video_pipeline.py status                 # Hindi monitoring summary of today
python3 scripts/video_assets.py add <ASIN> photo.jpg clip.mp4   # optional: your own product media (exact product)
```

Previews are written to `data/media/previews/<asin>-<platform>-<lang>-<hash>.mp4` with a matching `.json` manifest. That folder is git-ignored.

## Optional upgrades

None of these is required for the pipeline to run.

- Add `youtube_channel_profile_link` to the channel in YouTube Studio → Customisation → Basic info → Links. Then set `youtube_profile_link_confirmed: true`, which switches the YouTube CTA to the profile link.
- Connect Meta so Instagram reels publish automatically instead of only as packages.
- Add your own product photos with `video_assets.py add`. The video then shows the exact product instead of a similar image.
