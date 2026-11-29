# Restore Going Social Deals on a new laptop

The cloud (GitHub Actions) runs everything; a laptop is only needed to change code, add photos or keys.
Nothing here touches the live site until you push to `main`.

## 1. Tools (macOS)
```bash
xcode-select --install                      # git
brew install gh python@3.12 ffmpeg gitleaks # GitHub CLI, Python, video tools, secret scanner
python3 -m pip install --user Pillow        # images (the cloud installs it itself)
gh auth login                               # sign in as UtkarshSrivastav2108 (personal account only)
```
Optional: Node 22 (`brew install node@22`) for the Netlify CLI / Lighthouse; Claude Code for the agents.

## 2. Code
```bash
git clone https://github.com/UtkarshSrivastav2108/affiliate-agent.git ~/GoingSocial/affiliate-agent
cd ~/GoingSocial/affiliate-agent
git checkout wip/2026-11-29-seo-images-wishlink-video   # the review branch (until it is merged into main)
```
Owner originals (banner/category images) are in the private repo:
`gh repo clone UtkarshSrivastav2108/affiliate-agent-private-archive ~/GoingSocial/private-archive` → `owner-assets/`.

## 3. Secrets (`.env`) — not on GitHub
`.env` is git-ignored. The cloud copy (GitHub secret `DOTENV`) can't be read back, so restore it from your own backup
(password manager) into `~/GoingSocial/affiliate-agent/.env`. Also keep the Google OAuth client file
(`client_secret_745154371431-….json`) in your password manager; it is only needed to create new Google tokens.
- `bash scripts/cutover.sh secrets` refuses to upload a `.env` that is missing core keys, so a partial `.env` on a new
  laptop can't break the cloud. Don't use `FORCE_SECRETS=1` unless you mean to replace the cloud secret.
- Lost a key? Re-create it at the provider and save it with `python3 scripts/set_key.py NAME` (hidden input).

## 4. Skills (Claude Code agents)
Project skills (`.claude/skills/seo-*`) work automatically inside the repo. Personal skills:
```bash
mkdir -p ~/.claude/skills
cp -R .claude/skills/going-social-deals .claude/skills/formless-realm-instagram ~/.claude/skills/
```

## 5. Check it works (no deploy, no posting)
```bash
python3 -m unittest discover tests          # all tests (GA4 check-site test needs GA4_MEASUREMENT_ID in .env)
python3 scripts/build_site.py               # builds deals-site/ locally
python3 scripts/predeploy_gate.py           # tests + site + feed + schema + tags + links; "DEPLOY ALLOWED"
gitleaks detect --no-banner                 # secret scan before any push
```

## 6. Rules that keep the live site safe
- The scheduler is the cloud (`SCHEDULER=cloud`). Never load the old Mac launchd jobs on a second laptop.
- Pull before working: the cloud commits data every day (`git pull --rebase`).
- Only `main` deploys (the morning run). Work on a branch; merge when you want it live.
- Never commit `.env`, client-secret files, `owner-photos/` originals or `data/private/`.
