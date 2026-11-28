# Skill: Viral Short-form Engine

Write short videos (Instagram Reels, YouTube Shorts, Pinterest video pins) that hold attention and send viewers to the right page. Output is a ready-to-shoot brief; the owner (or a video tool) produces and posts it.

## Brand profiles (never mix automatically)
| | FORMLESS REALM (@formless.realm_) | Going Social Deals | Future faceless home-finds brand |
|---|---|---|---|
| Purpose | Devotional AI art; products are a side benefit | Product discovery and honest picks | Home décor finds |
| Voice | Reverent, poetic, Hindi/Hinglish lines welcome, few emojis (🔱 🕉️ ✨) | Clear, practical English/Hinglish | Calm, aesthetic |
| Products allowed | Only devotional: Shiva/deity paintings, dashboard idols, trishul/Om keychains, rudraksha, pooja décor | Any verified category | Home décor, lighting, organisation |
| Destination | `goingsocial-deals.netlify.app/devotional.html?utm_source=instagram` (bio) | category page or `/picks.html` with UTM | category page |
| Ratio | at most 1 product-led reel per 3 art reels | every post is product-led | every post is product-led |

## Inputs
- 1-3 products from `data/products.json` (verified only) or a guide page
- The brand profile
- Optional trend/sound idea (owner picks the audio in-app; never claim a sound is trending without checking)

## Output (per video)
```
Brand:            Platform: Reel | Short | Pin    Length: 7-20 s
Hook (0-2 s):     on-screen text + first visual (pattern break, question, or striking art)
Beats:            scene-by-scene table: time | visual | on-screen text | voiceover
CTA (last 2-3 s): what to tap and where ("link in bio", "comment LINK" only if DM automation is live)
Caption:          2-4 lines, keyword-rich first line, disclosure line, 3-6 hashtags
Destination URL:  with utm_source/utm_medium
Disclosure:       "Affiliate link: I may earn a small commission at no extra cost to you."
Shot list / assets needed
```

## Rules
- Never fake a demonstration, unboxing, testimonial or personal use ("I bought this") unless the owner actually did.
- No prices, discount % or "only today" claims unless checked the same day and the platform allows it; prefer "see today's price".
- Hook within 2 seconds; one idea per video; text big enough to read on a phone; captions burned in for silent viewing.
- Formless Realm art stays the hero; the product appears as "bring this energy home", not as an ad blast.
- Disclosure in caption every time a product link is involved (ASCI guidelines).

## Formats that fit our catalogue
1. **Art → home** (Formless Realm): reveal a Mahadev artwork, then "a canvas like this for your wall / temple" → devotional page.
2. **Dashboard blessing**: car interior shot, idol on dashboard, calm music → car/devotional page.
3. **3 finds under one theme** (Going Social): "3 Shiva décor pieces for a home temple" with one line each → guide page.
4. **Before/after corner** (home-finds brand): plain corner → same corner with lamp, plant, wall art (only with owned or licensed footage).

## Scheduling and measurement
- Formless Realm: 1 product-led reel every 3 posts; Going Social: daily when the account exists.
- Track with UTM per video (`utm_campaign=reel-YYYYMMDD-slug`) and the Instagram tracking ID once created.
