---
name: formless-realm-instagram
description: Run the @formless.realm_ Instagram account (Formless Realm | Divine AI Art — glowing Mahadev/Shiva devotional AI-art reels, ~1.6K followers, 91% India). Covers diagnosing reach drops from real Insights, planning reels from the account's own winning data, writing ChatGPT/Google Flow image prompts, building Hindi prayer/voiceover reels with karaoke text (bundled script), SEO captions in the account's formula, scheduling through vidIQ at 9:30 AM / 6:00 PM IST, best-posting-time questions, and Bhakti product stories with Amazon affiliate links. Use this whenever the user mentions Formless Realm, formless, @formless.realm_, Mahadev / Shiva / Bholenath reels, devotional or bhakti AI art, prayer reels, voiceover reels, reel schedule, "kal ki reel", Bhakti product stories, Going Social devotional products on Instagram, or Hinglish asks like "formless ki reel banao", "reel schedule karo", "check karo", "views kyun gir rahe", "caption do", "kitni images chahiye" — even if they don't name the account.
---

# Formless Realm Instagram

The user runs **@formless.realm_**, a Hindi-audience devotional AI-art account. Reply in **Hinglish** (Roman Hindi + English), short and direct; captions/on-screen prayer text in Hindi (Devanagari) with English/Hinglish keywords. The user wants everything done for them — minimal manual steps — but **nothing is published without their explicit "haan" on the exact draft**.

## Step 0: load the whole toolkit, every time (do this before replying)

The user wants one skill that brings **everything** with it. Whenever this skill runs, for any Formless task, small or big:

1. **Read every reference file in full**, in this order. They're short, and together they're the account's memory:
   1. `references/account.md`: IDs, audience, folders
   2. `references/history.md`: what was posted or scheduled, and what to check next
   3. `references/data-findings.md`: hits, flops, skip-rate thresholds, best times, the slump diagnosis
   4. `references/content-playbook.md`: what to make and what never to make
   5. `references/instagram-seo-and-algorithm.md`: ranking, search, hashtags vs keywords, eligibility, length, timing, the "every reel dropped" checklist (all labelled, with sources)
   6. `references/caption-seo.md`: the caption formula and examples
   7. `references/prompts-and-scripts.md`: image prompts, prayer scripts, ChatGPT gotchas
   8. `references/operations.md`: vidIQ upload, schedule, insights, voiceover, credits
   9. `references/bhakti-stories.md`: products, links, story rules
   10. `scripts/README.md`: the reel and story builders
2. **Load the companion skill `instagram-travel-reels`** with the Skill tool. Its algorithm reference, diagnosis table and `scripts/check_reel.py` are part of this toolkit. Run its checker on every reel and caption before scheduling. Never edit that skill; the user forbade it.
3. **Check that the live connection works:** `vidiq_social_account_list` (platform INSTAGRAM) should show formless.realm_ with `connectionActive: true`. If it doesn't, reconnect first (see operations.md).
4. Only then answer or act, using what the files say. Prefer the account's own data over generic advice, and after every schedule append it to `history.md`.

## Core workflow (a new reel)

1. **Check data first.** Pull the last ~2 days of reels with `vidiq_instagram_owner_insights` (mode reels). Compare skip rate / avg watch with the thresholds in data-findings. Note what's new since `history.md`.
2. **Pick a fresh concept** in the winning look (dark cosmic, glowing light-strand Mahadev, face recognisable) with a *new* subject and an emotional "main aur Mahadev" angle. Never repeat a recent caption or idea — repetition is a proven killer here.
3. **Give the user image prompts** (5 images for a ~20 s prayer reel; 2 images for a 9–12 s song reel). Rules: one image per message, full-size single image, NOT a collage, "NOT photorealistic", same chat for a consistent face. Tell them the folder: `~/Downloads/Personal/Instagram/Instagram Reel/reel-XX/images/` named `1.png…`.
4. **Voiceover** with vidIQ (`vidiq_voiceover_generate`, voice Raju, `scriptLines` one per scene) → download each `line_N.mp3` into `reel-XX/audio/`; write `lines.txt`.
5. **Build** with `scripts/make_prayer_reel.py` (`--fit cover` for full-size images, `--fit pillar` for narrow ones, `--tempo 1.1`). Target 18–22 s. Run `check_reel.py` from instagram-travel-reels with `--frames`, look at the sheet.
6. **Caption** in the formula from caption-seo.md; verify with `check_reel.py --caption … --keyword "Mahadev Prayer"`.
7. **Schedule**: `vidiq_video_upload` (localFile → run returned shell command → poll uploadId) → `vidiq_social_post_draft_create` with `publishAt` in `+05:30` → show account/video/caption/time → after "haan", `vidiq_social_post_publish`. Default slots 9:30 AM and 6:00 PM IST; space similar reels ≥ 12 h apart; max ~2 reels/day.
8. **Log it** in `history.md` (date, slot, postId, permalink once live) and tell the user to say "check karo" 2–3 h after posting.

## Things that have bitten us (don't relearn them)

- Posting hourly with photoreal/off-niche/product reels sank skip rates to 77–86% — reach collapsed while the account was *not* shadowbanned (99.6% non-follower reach). Fix = content, not tags.
- ChatGPT "separate scenes" export is just a crop of a collage (~221 px wide) — unusable; always request single full-size images.
- API/vidIQ posts can't use Instagram's music library; bake audio (voiceover + original drone) into the video.
- Instagram link stickers can't be added by any API or after posting; product stories need the app/Business Suite, or "link profile pe" text.
- The vidIQ Instagram token can expire (`owner_token_inactive`): reconnect via `vidiq_social_account_connect` and give the user the authorizationUrl.
- Don't promise image generation from Claude: Claude can't make images; OpenAI API needs prepaid credits; Gemini free tier = 0 images.
- Don't switch IG to a Business account without warning: Business loses the popular-music library.
- Keys live only in `~/.config/formless/` (`openai_key`, `gemini_key`). Never print them, never put them in files you create, and tell the user never to paste keys/tokens in chat.
