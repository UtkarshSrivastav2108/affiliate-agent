# Installing on a new Mac

1. Copy this folder to `~/.claude/skills/formless-realm-instagram/` (unzip `formless-realm-instagram-skill.zip` into `~/.claude/skills/`).
2. Also install the companion skill `instagram-travel-reels` in `~/.claude/skills/` (algorithm reference + `check_reel.py`). This skill references its checker path.
3. Tools: `brew install ffmpeg` and `python3 -m pip install --user Pillow` (check raqm: `python3 -c "from PIL import features; print(features.check('raqm'))"`). Blender optional.
4. Recreate the working folders: `mkdir -p ~/Downloads/Personal/Instagram/{tools,"Instagram Reel","Instagram Story"}` and `cp scripts/*.py ~/Downloads/Personal/Instagram/tools/`.
5. In claude.ai connector settings, connect **vidIQ** with the *growthvectordemo* login, then in Claude Code ask "vidIQ accounts list karo" — if @formless.realm_ shows `owner_token_inactive`, reconnect via the OAuth link.
6. API keys are **not** in this skill. Recreate them by hand (hidden input, never paste in chat):
   ```
   mkdir -p ~/.config/formless && read -s "k?OpenAI key: " && print -r -- "$k" > ~/.config/formless/openai_key && chmod 600 ~/.config/formless/openai_key
   ```
   (same pattern for `gemini_key`). Going Social / Meta credentials live in `~/GoingSocial/affiliate-agent/.env` and GitHub secrets — restore per that repo's RESTORE.md.
7. Optional: the Reelscope app and the Going Social repo (`gh repo clone UtkarshSrivastav2108/affiliate-agent ~/GoingSocial/affiliate-agent`).
8. Test: ask Claude "formless ki latest reels check karo" — it should load this skill and pull owner insights.

## The zip contains both skills
`formless-realm-instagram-skill.zip` holds **two folders**: `formless-realm-instagram/` and its companion `instagram-travel-reels/`. Unzip both into `~/.claude/skills/`. The Formless skill loads the companion skill on every run.
