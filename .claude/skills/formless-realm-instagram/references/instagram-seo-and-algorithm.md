# Instagram SEO and the algorithm (what this account runs on)

Researched 29 Nov 2026. Labels: **[Official]** Instagram/Meta or Mosseri's own words · **[Reported]** press quoting Instagram · **[Data]** studies or this account's own numbers · **[Unverified]** vendor/creator claims. Re-check anything time-sensitive if more than ~3 months old. The companion skill `instagram-travel-reels` (references/algorithm.md) holds the longer quote bank — read it, never edit it.

## Contents
1. How ranking works (surfaces, signals)
2. Eligibility to be recommended
3. Instagram Search / SEO
4. Captions: the account's rules
5. Hashtags vs keywords: verdict
6. Length, timing, frequency
7. When every reel drops at once
8. Stories
9. Sources

## 1. How ranking works
- There is no single algorithm: Feed, Reels, Explore, Stories and Search each predict what *this viewer* will do and rank by those predictions. Growth for this account comes from Reels/Explore showing reels to **non-followers** (~99.6% of reach). [Official]
- A new reel is shown to a small non-follower group first; if they respond well it goes to a larger group, then larger. [Official] On this account the first test is ~200–300 accounts. [Data]
- **Top 3 signals (Mosseri, Jan 2025): watch time, likes per reach, sends per reach.** Likes matter slightly more with followers; **sends (DM shares) matter slightly more with non-followers.** [Official]
- A **skip** = watching less than 3 seconds; it counts against the reel. [Official]
- Watch time is judged against **reels of the same length** ("we don't want to penalize longer videos… we look at not only the percentage but also the number of seconds"). [Official]
- To understand what a reel is about, Instagram looks at "the caption relative to the video relative to the audio relative to the comments, in that order". [Official, Mosseri]
- AI content is "not throttled just for being AI content" (Oct 2026). AI-generated *characters* must label themselves. [Official]
- A paid-partnership label does not suppress reach. [Official]
- Trial Reels exist (shown only to non-followers, can auto-share to followers if they perform in 72 h; can be scheduled). [Official] Follower threshold for them is unverified.
- Platform-wide Reels reach fell ~35% year on year (Metricool, 15M posts) — more competition, not a penalty. [Data]
- "A send is worth 3–5 likes" has no source; Instagram publishes no weights. [Unverified]

## 2. Eligibility (or a reel only reaches followers)
- Original content; ≤ 3:00; 9:16; no other app's watermark; no border; not muted; no engagement bait; clean Account Status. [Official]
- Since Apr 2026 originality rules cover reels, photos and carousels: detected copies are swapped for the original; accounts that mostly repost others stop being recommended. Re-posting your *own* post doesn't change eligibility ("you can't really re-post your own thing"). [Official]
- For us: never re-upload the same reel file; a repeat idea also performs badly in practice (data-findings §6). [Data]

## 3. Instagram Search / SEO
- Meta Transparency Center: the **search text is by far the most important signal**; it is matched against **username, name field, bio, captions, hashtags and places**. Popularity (clicks, likes, shares, follows) and your own activity also count. [Official]
- Put keywords and hashtags **in the caption, not comments**, to be found in Search. [Official]
- The **name field is searched separately** from the username → set `Formless Realm | Mahadev Art`. [Official]
- Long captions don't affect reach "much one way or the other". [Official, Mosseri]
- **Alt text** helps accessibility and indexing; it can't be set when scheduling through vidIQ — add it in the app after posting (⋯ → Edit → Advanced settings → Alt text). [Official for the field; indexing benefit Reported]
- Leave Settings → "Allow public photos and videos to appear in search engine results" ON (default for professional accounts). [Official]
- On-screen text and spoken audio being indexed for search: vendor claim, no official source. Our reels have both anyway. [Unverified]
- Hashtags associated with rule-breaking content may be unsearchable. [Official]

## 4. Captions: the account's rules (latest version, passes check_reel.py)
1. **First line ≤ 125 characters** with a searchable phrase: `🔱 Mahadev Prayer — The One Who …` + emoji.
2. **Hindi body** (2–4 short lines) that names **महादेव** and speaks to the viewer.
3. **One genuine question** to end the body (not "comment YES").
4. A dots spacer (`.` lines).
5. **Keyword line in parentheses, 6–10 phrases**, mixing English, Hinglish search terms and Devanagari (91% India audience):
   `(Mahadev Prayer, Mahadev Status, Bholenath Status, Har Har Mahadev, Shiv Bhakti, Lord Shiva, महादेव, भोलेनाथ, हर हर महादेव, FORMLESS REALM)`
6. Copyright line: `Original artwork created by FORMLESS REALM. All Rights Reserved. Do not repost without permission. 🙏`
7. **3–5 hashtags**, specific, `#mahadev` first (cap is 5).
8. No engagement bait; don't ask for shares in the caption — put the send reason inside the content (relatable "main aur Mahadev" emotion).
Verify: `python3 ~/.claude/skills/instagram-travel-reels/scripts/check_reel.py <video.mp4> --caption <caption.txt> --keyword "Mahadev Prayer"` (wants: keyword in first line, ≤5 hashtags, a parenthesised keyword line of 6–10 phrases, no bait).
Full examples: caption-seo.md.

## 5. Hashtags vs keywords — verdict
- Hashtags do **not** drive reach: "it's just not an important thing for reach" (Mosseri). They are search/category labels; cap of 5 since ~18 Dec 2025; Instagram: "fewer (up to 5) more targeted hashtags". [Official/Reported]
- Caption keywords are the main text signal for Search and for understanding the reel. [Official]
- Metricool 2026: posts with hashtags had ~32% fewer views — correlation, not causation. [Data]
- Keyword-led captions "30% more reach" (attributed to Hootsuite) — couldn't verify. [Unverified]
- **Do both: keywords first, plus 3–5 specific hashtags.** Offer an A/B: 5 reels with hashtags vs 5 without, everything else equal, compare after 2 weeks.
- Growth is ~80% content (watch time, sends), ~20% SEO bonus.

## 6. Length, timing, frequency
- Length: no single length wins in the niche (outliers ≤12 s → 90 s); Buffer (2.73M reels) found length barely matters under 90 s; Socialinsider favoured 30–60 s — data conflicts, choose by story. [Data] Own hits 9–11 s → song reels 9–12 s, prayer reels ~20 s.
- Best times for this account: **9:30 AM and 6:00 PM IST** (9 AM–12 PM median 7.3K on 7 reels; 5–7 PM median 1.6K with the 219K/55K hits; 12–3 PM worst at 372). [Data]
- Frequency: 2 reels/day, spaced. Hourly posting + repeated ideas coincided with the 28–29 Nov collapse. Mosseri: posting more often generally helps reach/followers over time, but not for everybody — quality first. [Official + Data]

## 7. When every reel drops at once (checklist)
1. **Account Status** (Profile → ☰ → Account Status → Recommendations). A flag = reels only reach followers.
2. **Non-follower share of reach** (owner insights, account mode, breakdown follow_type). ~99% = not restricted.
3. **Skip rate / avg watch vs own medians**, then **format drift** (look, subject, length, repetition) and posting volume.
4. Platform-wide news (rare; none found for late Nov 2026).
5. Check the vidIQ connection — `owner_token_inactive` means reconnect, not a ban.

## 8. Stories
- Link stickers can be added only in the Instagram app (or Meta Business Suite composer) — not via any API, and not after the story is posted. [Official/Data]
- Stories reach followers only → the right place for products; they don't affect reel recommendations.
- Disclose affiliate links: `#ad · Affiliate link` (ASCI India / Amazon Associates).
- API-posted stories can say "Link profile pe 👆"; the bio link points to the devotional deals page.

## 9. Sources
- Meta Transparency Center — Instagram Search AI system: https://transparency.meta.com/features/explaining-ranking/ig-search/
- Instagram — Breaking down how Instagram Search works: https://about.instagram.com/blog/announcements/break-down-how-instagram-search-works
- Instagram — Instagram Ranking Explained: https://about.instagram.com/blog/announcements/instagram-ranking-explained
- Instagram Creators — Recommendations eligibility: https://creators.instagram.com/blog/instagram-recommendations-eligibility-tips-creators
- Instagram Creators — Tips for improving your reach: https://creators.instagram.com/blog/tips-for-improving-your-reach/
- Instagram Creators — Rewarding original creators: https://creators.instagram.com/blog/rewarding-original-creators-on-instagram
- Instagram Help — Search on Instagram: https://help.instagram.com/1482378711987121
- Hootsuite — hashtags don't affect reach: https://blog.hootsuite.com/social-media-updates/instagram/hashtags-dont-affect-reach/
- LatestLY — 5-hashtag cap: https://www.latestly.com/technology/instagram-caps-hashtags-at-five-per-post-in-new-policy-shift-amidst-head-of-instagram-mosseris-myth-claims-7245760.html
- MyMobileIndia — 5-hashtag cap: https://www.mymobileindia.com/instagram-limits-hashtags-to-five-per-post-and-reel-heres-key-changes-creators-should-know/amp/
- Kontentino — hashtags and reach: https://www.kontentino.com/q-and-a/instagram-hashtags-reach/
- Later — Instagram SEO: https://later.com/blog/instagram-seo/
- SocialGPT — why reach is dropping 2026: https://gpt.social/blog/why-instagram-reach-is-dropping-2026
- CreatorLane — Mosseri vs measured: https://creatorlanehq.com/blog/instagram-algorithm-2026-mosseri-vs-measured
- Buffer — reels length study: https://buffer.com/resources/instagram-reels-length/
- blckalpaca — watch time & sends per reach: https://blckalpaca.at/en/knowledge-base/social-media/social-media-algorithms-distribution/instagram-algorithm-2026
Note: reddit.com is blocked to automated search; Reddit opinions only came through blogs quoting it.
