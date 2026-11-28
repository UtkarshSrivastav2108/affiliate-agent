---
name: going-social-deals
description: Operate the Going Social Deals affiliate system (website goingsocial-deals.netlify.app, Telegram @goingsocial, YouTube "Going Social Deals" Shorts, Pinterest RSS feed, Amazon tag formlessrealm-21, EarnKaro/Meesho). Use whenever the user mentions Going Social, affiliate deals, the deals site, Telegram deals channel, Shorts uploads, Pinterest feed, EarnKaro links, Amazon Associates sales, or the affiliate-agent project.
---

# Going Social Deals

Project: `~/GoingSocial/affiliate-agent/` (moved out of ~/Downloads; macOS blocks launchd from Downloads).

1. Read `docs/00-START-HERE.md` (map) and `STATUS.md` (current state) before doing anything.
2. Check what is running: `launchctl list | grep goingsocial` and `logs/job-*.log`, `logs/telegram-post.log`.
3. Use the existing scripts (listed in the start-here doc); run `python3 -m unittest discover -s tests` and `python3 scripts/check_site.py` after changes.
4. Playbooks live in `skills/` inside the project (deal hunting, SEO guides, Shorts, Reddit drafting, publishing).

Hard rules:
- Never publish Amazon prices or Amazon product images (PA-API only, unlocks after 3 sales); always disclose affiliate links.
- Only products rated 3.5★+, available, and not 0% commission (Amazon pays 0% on earphones under ₹3,000).
- No automated posting/commenting in other people's communities (Reddit, Quora, forums); drafts for the owner only.
- Don't bulk-scrape Amazon; stop on captchas. Never log into accounts with pasted passwords; secrets only in `.env`.
- Headless agents stay OFF (`ENABLE_AGENTS=0`): permissions weren't enforced on this Mac.
- Deploys: `netlify deploy --prod --dir deals-site --site <NETLIFY_SITE_ID>`; GitHub repo UtkarshSrivastav2108/affiliate-agent (personal account only).
