# Skills on a new laptop

These folders are Claude Code skills. Project skills (`seo-*` etc.) work automatically inside this repo.
The owner's personal skills are copied here as a backup:

- `going-social-deals/` — Going Social Deals operations
- `formless-realm-instagram/` — @formless.realm_ Instagram reels, captions, scheduling

To use them in every project on a new laptop:

```bash
git clone https://github.com/UtkarshSrivastav2108/affiliate-agent.git ~/GoingSocial/affiliate-agent
mkdir -p ~/.claude/skills
cp -R ~/GoingSocial/affiliate-agent/.claude/skills/going-social-deals ~/.claude/skills/
cp -R ~/GoingSocial/affiliate-agent/.claude/skills/formless-realm-instagram ~/.claude/skills/
```

Secrets are NOT in git (`.env` is git-ignored). The cloud copy is the encrypted GitHub secret `DOTENV`, which GitHub
never shows again; keep your own copy of `.env` in a password manager and put it in the repo root on the new laptop.
