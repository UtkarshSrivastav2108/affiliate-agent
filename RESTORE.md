# Restore Going Social on a new laptop

Everything except secrets is in the private repo `UtkarshSrivastav2108/affiliate-agent`. Secrets are in
`secrets/secrets-backup.enc` (encrypted; passphrase in your password manager). If cloud scheduling (GitHub
Actions) is on, nothing stops while you set up the new laptop.

## 1. Tools (macOS)
```
brew install python@3.12 ffmpeg gh node
pip3 install Pillow
npm install -g netlify-cli @anthropic-ai/claude-code
gh auth login            # personal account UtkarshSrivastav2108 (never the office account)
netlify login            # Going Social team
claude                   # sign in once
```

## 2. Code + secrets
```
mkdir -p ~/GoingSocial && cd ~/GoingSocial
gh repo clone UtkarshSrivastav2108/affiliate-agent
cd affiliate-agent
scripts/secrets_backup.sh restore      # asks for the passphrase → .env, .secrets/, ~/Backups/app-local-secrets
netlify link --id "$(grep ^NETLIFY_SITE_ID= .env | cut -d= -f2)"
python3 -m unittest discover -s tests  # should pass
python3 scripts/check_site.py
```
Optional shortcut for the editor: `ln -s ~/GoingSocial ~/Downloads/Personal/Apps/Mobile-apps/going-social`.

## 3. Scheduling (pick ONE, never both)
- Cloud (laptop can be off): `scripts/cutover.sh status` → if workflows are enabled, you're done.
- Mac: `scripts/cutover.sh mac` (loads the launchd jobs from `ops/`). The project must live outside
  ~/Downloads, ~/Documents and ~/Desktop: macOS blocks background jobs there.

## 4. Re-auth if needed
- YouTube refresh token (expires weekly while the Google app is in Testing): `python3 scripts/youtube_oauth_setup.py`
- Claude token for the cloud: `claude setup-token` then `gh secret set CLAUDE_CODE_OAUTH_TOKEN --repo UtkarshSrivastav2108/affiliate-agent`

## 5. Brand files
Upload-ready logos and the YouTube banner: `brand/upload-assets/`. Google Search Console file backup: `brand/verification/`
(the live copy is `deals-site/google9b631e36eabcc5b6.html`; never delete it).

## Claude memory
New Claude sessions: say "Going Social" — the skill `going-social-deals` (copy in `docs/claude-skill/SKILL.md`,
install to `~/.claude/skills/going-social-deals/SKILL.md`) points Claude to `docs/00-START-HERE.md`.

## Scheduled jobs reference
| Job | Mac (launchd label, `ops/*.plist`) | Cloud (GitHub Actions, `.github/workflows/`) | Time (IST) |
|---|---|---|---|
| Telegram posts | com.goingsocial.telegram-post | telegram.yml | 08, 11, 14, 17, 20, 23:00 |
| Discovery (trending, verify, pool) | com.goingsocial.discovery | discovery.yml | 08:30 |
| Site build + feed | com.goingsocial.daily | daily.yml | 09:00 |
| Feed check | com.goingsocial.feed-check | (inside daily.yml) | 09:30 |
| YouTube Shorts (paused: YOUTUBE_UPLOAD=0) | com.goingsocial.youtube-upload | — | 11:00, 18:00 |
| Summary | com.goingsocial.summary | summary.yml | 22:30 |
Enable/disable: `scripts/cutover.sh cloud | mac | status` (switches both sides together so posts are never duplicated).
Single job on Mac: `launchctl bootout gui/$(id -u)/com.goingsocial.<name>` / `launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.goingsocial.<name>.plist`.
Single workflow: `gh workflow enable|disable <file>.yml --repo UtkarshSrivastav2108/affiliate-agent`.

## Restore separately (not in Git)
- [ ] `.env` (all keys + safety switches) → `secrets/secrets-backup.enc` or your password manager. Template: `.env.example`.
- [ ] `.secrets/` (Google OAuth client JSON) → same encrypted backup, or download a new client in Google Cloud.
- [ ] `~/Backups/app-local-secrets/` (Street Vendor `.env.local`) → same encrypted backup.
- [ ] Logins: GitHub CLI, Netlify CLI, Claude CLI, YouTube OAuth (`scripts/youtube_oauth_setup.py`).
- [ ] GitHub Actions secrets live on GitHub already (cannot be read back; re-set if rotated).
- Not needed: `logs/`, `.netlify/` (recreated by `netlify link`), `__pycache__/`.

## External accounts (no credentials here)
Amazon Associates India (tag formlessrealm-21) · EarnKaro · Cuelinks · Netlify (Going Social team) · Google Search Console ·
Pinterest Business (site claimed, RSS feed) · Telegram bot @goingsocialdeals_bot + channel @goingsocial · YouTube channel
"Going Social Deals" + Google Cloud project 745154371431 · GitHub UtkarshSrivastav2108 · Claude subscription.

## Safety switches (keep until you decide otherwise)
AUTO_DEPLOY=0 · AUTO_COMMIT=0 · ENABLE_AGENTS=0 · YOUTUBE_UPLOAD=0 · YT_PRIVACY=private · ENABLE_TRENDING (discovery) per your choice.
