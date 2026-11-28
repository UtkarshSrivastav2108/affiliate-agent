# Skill 03: Channel Publisher

Publish verified products from `data/products.json` to the website and the Telegram channel.

## Website (goingsocial-deals.netlify.app)
1. `python3 scripts/build_site.py` regenerates `deals-site/picks.html` (all products, category filters) and `deals-site/devotional.html` (Shiva paintings, deity art, dashboard idols, keychains).
2. Deploy (each deploy costs Netlify credits on the free plan, so batch changes; at most 1-2 deploys a day):
   `netlify deploy --prod --dir deals-site --site $NETLIFY_SITE_ID --message "<what changed>"`
3. Check `/`, `/picks.html`, `/devotional.html`, `/privacy.html` return 200.

## Telegram (@goingsocial via @goingsocialdeals_bot)
- `python3 scripts/telegram_post.py --count N` posts the next N unposted products and records them in `data/posted.json`. `--dry-run` previews.
- Pace: about 8-12 posts a day, spread out (for example 2-3 every few hours). Dumping dozens at once makes people mute or leave.
- Post format: category icon, bold product title, one honest sentence, "Check today's price on Amazon" link, link to the picks page, and `#ad · affiliate link`.
- No prices, MRP strikethroughs or discount percentages in posts until PA-API access exists (Amazon rule). No fake urgency ("only 2 left").
- Optional forward trigger at the end: "📲 Know someone who'd like this? Forward it."

## Scheduling
GitHub Actions (`.github/workflows/telegram.yml`, private repo UtkarshSrivastav2108/affiliate-agent) runs `telegram_post.py --count 2` every 3 hours (08:00-23:00 IST) and commits `data/posted.json` back. Secrets (TELEGRAM_BOT_TOKEN, TELEGRAM_CHANNEL, AMAZON_TRACKING_ID) come from GitHub Secrets, never from the repo.
- Posts rotate by category (`--order mix`, the default), continuing after the last posted category. `data/posted.json` is kept in posting order.
- New products only reach the channel once `data/products.json` is committed and pushed. Run `git pull` before posting locally so `posted.json` stays in sync.
- Website deploys stay manual (no Netlify token in GitHub): `build_site.py`, then `netlify deploy` as above.
