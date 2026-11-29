# Account facts (as of 29 Nov 2026)

- **Handle:** @formless.realm_ · display "Formless Realm | Divine AI Art" · category Digital creator (keep as **Creator**, not Business — Business loses the popular-music library).
- **vidIQ platformAccountId:** `40122307210748322` (connected on the vidIQ login *growthvectordemo*; vidIQ allows 1 Instagram per login — Saltwater Tuktuk lives on the other vidIQ login).
- **Instagram user id (Graph):** 17841427152940508.
- **Followers:** ~1.59K (70 → 961 during the 21–22 Nov breakout; 1,591 on 29 Nov).
- **Audience:** reach is ~99.6% non-followers; followers 91% India, mostly 25–34 then 35–44. Hindi speakers → Hindi body + Hinglish/English keywords.
- **Bio (current):** "🕉️ Divine AI Art • Hindu Mythology / ✨ Sanatan stories beyond imagination / 🌌 Original creations by FORMLESS REALM / 🙏 Shiva • Krishna • Shakti • Hanuman", website `goingsocial-deals.netlify.app/devotional.html` (affiliate deals page).
- **Recommended name field** (searchable separately from username): `Formless Realm | Mahadev Art`.
- Account started posting reels ~15 Nov 2026; 156 reels by 28 Nov.

## Folders (user's layout since 29 Nov)

```
~/Downloads/Personal/Instagram/
  tools/make_prayer_reel.py, tools/make_story.py   (same as this skill's scripts/)
  Instagram Reel/reel-XX/{images/, audio/, lines.txt, *.mp4, check/}
  Instagram Story/<YYYY-MM-DD>/{*.png, LINKS.txt}
  Shiva_8_Separate_Scenes/   (low-res collage crops — don't reuse)
```
`~/Downloads/Personal/Formless-Realm/` no longer exists. Don't put Reelscope sync files in ~/Downloads (macOS TCC blocks the app).

## Keys and connections (secrets NOT stored here)

- `~/.config/formless/openai_key`, `~/.config/formless/gemini_key` (chmod 600). Recreate by hand on a new machine; give the user a hidden `read -s` command, never ask them to paste keys in chat.
- OpenAI API account had $0 credits (ChatGPT Go subscription ≠ API credits). Gemini key is free tier → image models have quota 0.
- Meta Business Suite: FB Page "Going Social Deals" (asset id 1546299461890403) is connected to @formless.realm_; story composer at `https://business.facebook.com/latest/story_composer/`.

## Related systems
- **Reelscope** (macOS app in /Applications) shows the most recently updated account; "sync Reelscope" = write a `reelscope.snapshot` v1 JSON into `~/Library/Application Support/Reelscope/Sync`.
- **Going Social affiliate engine** `~/GoingSocial/affiliate-agent` (public GitHub repo, cloud scheduler). Its `data/meta/accounts.json` routes only devotional/decor categories to this Instagram. See bhakti-stories.md.
