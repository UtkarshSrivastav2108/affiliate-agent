# Bhakti product stories (Going Social affiliate)

## Rules
- **No downloaded Amazon product photos** — against the Amazon Associates agreement (images only via Creators API / SiteStripe); risks the affiliate account. Use the user's own Formless art as background + product name, or the user's own photo of the product.
- Disclose on every story: `#ad · Affiliate link` (ASCI India + Amazon).
- No prices (they change; the Going Social system never shows prices).
- Stories reach followers only → right place for products; keep product reels off the feed (they hurt the reel algorithm here).
- 3 stories/day spread out (9:30 AM, 2:00 PM, 8:30 PM).
- **Clickable link = Instagram link sticker, added only in the IG app or the Meta Business Suite story composer.** No API (vidIQ, Graph API) can add a sticker, and stickers can't be added after posting.
- Meta Business Suite: FB Page "Going Social Deals" (asset 1546299461890403) is connected to @formless.realm_; composer `https://business.facebook.com/latest/story_composer/` can share to FB + IG together and schedule per platform. Whether its scheduled stories offer the link sticker was still unconfirmed.
- Link format: `https://www.amazon.in/dp/<ASIN>?tag=formlessrealm-21` (main tag). Suggest the user create `formlessig-21` in Associates Central for Instagram attribution.

## Story card
`scripts/make_story.py <background.png> <out.png> "<title>" "<hindi line>" "<detail>"` → 1080×1920 with brand tag, disclosure, gold title, Hindi line, detail, "नीचे Link पर tap करें" + arrow pointing at the empty sticker zone (~y 1490–1590). Output folder `~/Downloads/Personal/Instagram/Instagram Story/<date>/` + `LINKS.txt`.

## The 22 devotional products (from `~/GoingSocial/affiliate-agent/data/products.json`, 29 Nov)
| ASIN | Product | Category |
|---|---|---|
| B0D9KB25P5 | Shiva The Protector statue, Mahadev murti, car dashboard (12.7 cm) | Car idol |
| B084FFQK38 | U&U Lord Shiva car dashboard idol, double-sided acrylic | Car idol |
| B0CFDWCYLQ | Panchmukhi Hanuman idol, car dashboard | Car idol |
| B0F2SJKH5J | Hanuman Ji & Ganesha idol, car dashboard | Car idol |
| B0CYHG36QS | House of Wemy Hanuman Ji car idol | Car idol |
| B0C5MT21KB | Neodrift Ganesh idol, 24kt gold & silver plated | Car idol |
| B07XJYFM5V | Gold plated apple-shaped Ganesha car idol | Car idol |
| B07PNJGH6Q | Tamatina Shiva Mahadev canvas painting, large | Shiva painting |
| B0CHN76Y2H | Sikhash Lord Shiva canvas 27×15 | Shiva painting |
| B0CHWFS59C | SAF wooden framed Lord Shiva painting CR-273 | Shiva painting |
| B0CHWD6M18 | SAF wooden framed Lord Shiva painting CR-272 | Shiva painting |
| B0DDY6MJGR | 999STORE abstract meditative Shiva canvas | Shiva painting |
| B0CPYHZLV5 | Ritwika's abstract Lord Shiva canvas | Shiva painting |
| B0G1YBM73M | Livin'luxe Nataraja embossed wall art | Shiva painting |
| B0DF5D9241 | Nozvera Radha Krishna painting, golden frame | Deity painting |
| B0B18R54LD | Panchmukhi Rudraksha mala, 108 beads | Devotional |
| B0D7MM7SLT | ARUM brass Trishul, Om & Swastik wall art | Devotional |
| B0BGM5VH4S | Luxury chandan agarbatti, low smoke | Devotional |
| B0CP9VC4TY | Deepam 6-fragrance agarbatti, 100 sticks | Devotional |
| B09MMFCCX2 | Aura Trishul Om Mahadev metal keychain | Keychain |
| B09WK9BG2J | M Men Style Trishul Rudraksha Damru keychain | Keychain |
| B0D1R4P5JH | M Men Style Lord Shiv Mahadev bronze keychain | Keychain |
(Also 3 Buddha showpieces + a lotus diya stand — skipped for this Mahadev audience.) Re-read products.json before using; the catalog changes.

## First 2-day plan (made 29 Nov, posted manually)
30 Nov: car murti (B0D9KB25P5) · Trishul keychain (B09MMFCCX2) · Rudraksha mala (B0B18R54LD)
1 Dec: Tamatina canvas (B07PNJGH6Q) · Trishul-Om wall art (B0D7MM7SLT) · Nataraja wall art (B0G1YBM73M)

## Planned "Bhakti Story Agent" (fully automatic, user chose this)
- Lives in `~/GoingSocial/affiliate-agent` (public repo; cloud GitHub Actions is the scheduler; read its `docs/00-START-HERE.md`, `STATUS.md`, `docs/operations.md`, `docs/growth/meta-setup.md` first; `git pull` before local work).
- Existing: `scripts/meta_publish.py` (IG media/REELS/STORIES containers + FB Page photos, gated by `ENABLE_META=1` + `META_PUBLISH=1`, caps 2/day/platform, 14-day cooldown), `scripts/meta_oauth_setup.py` (hidden token prompt → saves META_PAGE_ID, META_IG_USER_ID, META_LONG_LIVED_TOKEN to .env), `data/meta/accounts.json` (IG gets devotional categories only).
- Design: daily pick 2 devotional products (cooldown ~10 days) → story card on own art → IG story "Link profile pe 👆" (bio link = devotional deals page) + FB Page photo post with a clickable affiliate link + FB story → log + nightly summary. Media must be served over HTTPS from deals-site/media.
- Owner setup steps: create Meta app at developers.facebook.com/apps (Business type; products Instagram + Facebook Login for Business) → put META_APP_ID/SECRET into .env via hidden `read -s` command → Graph API Explorer token with pages_show_list, pages_read_engagement, pages_manage_posts, instagram_basic, instagram_content_publish, instagram_manage_insights, business_management → run `python3 scripts/meta_oauth_setup.py` → `meta_publish.py status` → `scripts/cutover.sh secrets`.
- **Status 29 Nov: blocked** — Meta for Developers registration hit a security hold ("device you don't usually use"); retry from the user's usual phone or after 1–3 days. Agent not built yet.
- Keep IG as **Creator**: the repo doc says API stories need Business, but Business loses popular music — test Creator first; fall back to FB-only if IG stories refuse.
- Never use tokens the user pastes in chat; they go through the hidden prompt / .env / GitHub secret only.
