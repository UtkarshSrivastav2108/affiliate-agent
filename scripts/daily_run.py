#!/usr/bin/env python3
"""Business Manager: the daily autonomous run for Going Social.

Runs once a day (launchd, 09:00 IST; catches up on wake). Every step is idempotent and
records its outcome in data/state.json. Steps:

  1. merge      merge finished verification outputs (data/candidates/verified-*.json) into
                data/products.json: 3.5★+, available, not a 0%-commission item, no duplicates
  2. verify     verify the next batch from data/candidates/to-verify.json (stops on captcha)
  3. research   if the queue is short, a headless Claude agent (agents/product-research.md)
                finds new candidates -> appended to the queue (deduplicated)
  4. content    every 3rd day, a headless Claude agent (agents/seo-content.md) writes one
                buyer guide from verified products only
  5. social     a headless Claude agent (agents/social-drafts.md) writes today's platform-
                specific drafts into content/YYYY-MM-DD.md (publishing APIs not connected yet)
  6. build      build_site.py, then check_site.py; abort deploy on any check error
  7. deploy     netlify deploy only if the built site changed since the last deploy
  8. backup     git commit + push of data/, deals-site/, content/, reports/
  9. report     reports/daily/YYYY-MM-DD.md + notification (Telegram DM to owner if known,
                else macOS notification)
  Also: catalog (lifecycle sync), feed_check (local + live RSS), telegram_queue (drafts, not sent),
  shorts_review (render + validate into data/videos/review/, never uploads), summary
  (reports/daily/summary-YYYY-MM-DD.md: Local / Tested / API verified / Deployed / Published).

Telegram posting stays on its own schedule (scripts/run_scheduled_post.sh, verified products only).
Flags: --dry-run (no deploy/push/agents), --skip-agents, --only STEP[,STEP]
"""
import argparse
import datetime as dt
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
import traceback
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
STATE = DATA / "state.json"
LOGS = ROOT / "logs"
PY = sys.executable
def gs_tool(name):
    """Same lookup as gs_common.tool_path (PATH, Homebrew, ~/.nvm, npm-global, <NAME>_BIN override)."""
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import gs_common
    return gs_common.tool_path(name)


CLAUDE = gs_tool("claude")
VERIFY_BATCH = int(os.environ.get("VERIFY_BATCH", "50"))  # ~6 s each; Amazon rate-limits bursts

# Expected commission by category (research/affiliate-market-2026.md, Amazon India fee schedule
# checked Nov 2026; devotional assumed "All other" 5%, LOW confidence). Used only for scoring.
# Amazon.in Associates fee schedule, TABLE 1 (Nov 2026), verified 29 Nov 2026 — see data/revenue/fee-schedule.json
# for the source URL and which mappings are uncertain (paintings/idols/devotional -> "Home" 3.61%, keychains -> bags 5.63%).
COMMISSION = {"Shiva Paintings": 3.61, "Deity Paintings": 3.61, "Car Dashboard Idols": 3.61, "Keychains": 5.63,
              "Devotional": 3.61, "Home Decor": 3.61, "Gifts & Decor": 3.61, "Home & Kitchen": 3.2,
              "Car Accessories": 3.78, "Fashion": 5.63, "Beauty": 6.4, "Personal Care": 3.78, "Electronics": 2.24}
# Audience fit with our strongest traffic (Formless Realm devotional audience, home decor demand).
AUDIENCE = {"Shiva Paintings": 1.0, "Deity Paintings": 0.9, "Car Dashboard Idols": 0.9, "Keychains": 0.8,
            "Devotional": 0.9, "Home Decor": 0.8, "Gifts & Decor": 0.7, "Home & Kitchen": 0.6,
            "Car Accessories": 0.5, "Fashion": 0.5, "Beauty": 0.5, "Personal Care": 0.5, "Electronics": 0.3}


def score(p):
    """0-100 opportunity score (estimate). Weights: commission 30, audience fit 30,
    social proof 25 (stars + review volume), price band 15 (₹300-2,000 converts best for impulse buys)."""
    import math
    c = COMMISSION.get(p.get("category"), 3.0) / 6.4
    fit = AUDIENCE.get(p.get("category"), 0.4)
    stars = max(0.0, ((p.get("_stars") or 0) - 3.5) / 1.5)
    reviews = min(1.0, math.log10((p.get("_reviews") or 0) + 1) / 4)
    price = p.get("_price_inr")
    band = 0.5 if price is None else (1.0 if 300 <= price <= 2000 else 0.6 if price < 300 or price <= 5000 else 0.3)
    return round(30 * c + 30 * fit + 25 * (0.6 * stars + 0.4 * reviews) + 15 * band, 1)
QUEUE_LOW = 40
MIN_STARS = 3.5
KNOWN_BAD = {"B0HF1MZGRG", "B0BRKYLG24", "B01LS61WQK", "B08JTYSVB1", "B0H83R7J46",
             "B0D4D1NNGC", "B0C72T4Q3Q", "B09N3ZNHTY"}

TODAY = dt.date.today().isoformat()
LOGS.mkdir(exist_ok=True)
LOG = LOGS / f"daily-{TODAY}.log"


def log(msg):
    line = f"{dt.datetime.now():%H:%M:%S} {msg}"
    print(line, flush=True)
    with LOG.open("a") as f:
        f.write(line + "\n")


def env(key):
    p = ROOT / ".env"
    if p.exists():
        for line in p.read_text().splitlines():
            if line.startswith(key + "="):
                return line.split("=", 1)[1].strip()
    return os.environ.get(key, "")


def load(path, default):
    try:
        return json.loads(Path(path).read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        return default


def save(path, obj):
    tmp = Path(str(path) + ".tmp")
    tmp.write_text(json.dumps(obj, indent=1, ensure_ascii=False) + "\n")
    tmp.replace(path)


def run(cmd, timeout=1800, check=True):
    log("$ " + " ".join(str(c) for c in cmd)[:200])
    r = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, timeout=timeout)
    out = (r.stdout or "") + (r.stderr or "")
    with LOG.open("a") as f:
        f.write(out[-6000:] + "\n")
    if check and r.returncode != 0:
        raise RuntimeError(f"exit {r.returncode}: {out[-400:]}")
    return out


# ---------------------------------------------------------------- steps

ASIN_OK = re.compile(r"^[A-Z0-9]{10}$")


def step_merge(state, ctx):
    products = load(DATA / "products.json", [])
    have = {p.get("asin") or p.get("url") for p in products}
    from candidate_auto_review import base_title   # variants of one product made duplicate pages (2 Dec 2026)
    bases = {base_title(p.get("title")) for p in products}
    merged = set(state.setdefault("merged_files", []))
    added, rejected = 0, 0
    for f in sorted((DATA / "candidates").glob("verified-*.json")):
        if f.name in merged or f.name.endswith(("-rejected.json", "-pending.json")):
            continue
        for p in load(f, []):
            a = p.get("asin")
            valid = bool(a and ASIN_OK.match(str(a)) and str(p.get("title", "")).strip() and str(p.get("category", "")).strip())
            variant = valid and base_title(p.get("title")) in bases
            ok = (valid and a not in have and not variant and a not in KNOWN_BAD and (p.get("_stars") or 0) >= MIN_STARS
                  and p.get("_available", True) and not p.get("_commission_note"))
            if ok:
                p.setdefault("store", "amazon")
                p["added"] = TODAY
                p["_score"] = score(p)
                products.append(p)
                have.add(a)
                bases.add(base_title(p.get("title")))
                added += 1
            else:
                rejected += 1
                reason = ("invalid data (asin/title/category)" if not valid else "duplicate" if a in have
                          else "variant of a listed product" if variant
                          else "known bad" if a in KNOWN_BAD
                          else "unavailable" if p.get("_available") is False
                          else p.get("_commission_note") or f"rating {p.get('_stars')}")
                ctx.setdefault("rejections", []).append(f"{a} {p.get('title', '')[:50]} — {reason}")
        merged.add(f.name)
    state["merged_files"] = sorted(merged)
    if added:
        save(DATA / "products.json", products)
    ctx["products_added"] = added
    return f"added {added}, rejected {rejected}, total verified {len(products)}"


def step_verify(state, ctx):
    """Automated Amazon product-page checks (scripts/verify_asins.py) are DISABLED: fetching amazon.in pages
    is scraping (Amazon Conditions of Use; Associates risk). Candidates stay in data/candidates/to-verify.json
    for the owner's manual review (scripts/candidate_review.py). Official API path: PA-API / Creators API."""
    queue = load(DATA / "candidates" / "to-verify.json", [])
    return (f"skipped (automated Amazon page checks disabled; {len(queue)} candidates await manual review: "
            "python3 scripts/candidate_review.py list)")


def claude_agent(prompt_file, extra, allowed, timeout=1500):
    """Run a headless Claude Code agent with a restricted tool list (uses the owner's plan)."""
    if not Path(CLAUDE).exists():
        raise RuntimeError("claude CLI not found")
    prompt = (ROOT / "agents" / prompt_file).read_text() + "\n\n## Today\n" + extra
    return run([CLAUDE, "-p", prompt, "--model", "sonnet", "--permission-mode", "dontAsk",
                "--allowedTools", allowed, "--output-format", "text"], timeout=timeout, check=True)


def step_research(state, ctx):
    queue = load(DATA / "candidates" / "to-verify.json", [])
    if len(queue) >= QUEUE_LOW:
        return f"queue has {len(queue)}; no research needed"
    products = load(DATA / "products.json", [])
    posted = load(DATA / "posted.json", [])
    exclude = sorted({p.get("asin") for p in products + queue if p.get("asin")} | set(posted) | KNOWN_BAD)
    out = DATA / "candidates" / f"new-{TODAY}.json"
    (DATA / "candidates" / "exclude.txt").write_text("\n".join(exclude))
    claude_agent("product-research.md", f"Date: {TODAY}. Write your JSON array to {out.relative_to(ROOT)}. "
                 f"Exclude every ASIN listed in data/candidates/exclude.txt.",
                 f"WebSearch WebFetch Read Write(data/candidates/new-{TODAY}.json)")
    new = [p for p in load(out, []) if p.get("asin") and p["asin"] not in set(exclude)]
    save(DATA / "candidates" / "to-verify.json", queue + new)
    ctx["discovered"] = len(new)
    return f"discovered {len(new)} new candidates"


def step_content(state, ctx):
    last = state.get("last_guide_date")
    if last and (dt.date.fromisoformat(TODAY) - dt.date.fromisoformat(last)).days < 3:
        return f"last guide {last}; next in {3 - (dt.date.fromisoformat(TODAY) - dt.date.fromisoformat(last)).days} day(s)"
    before = set(p.name for p in (ROOT / "deals-site" / "guides").glob("*.html"))
    claude_agent("seo-content.md", f"Date: {TODAY}. Existing guides: {sorted(before)}.",
                 "WebSearch Read Write(deals-site/guides/*.html) Edit(data/guides.json) Write(data/guides.json)")
    after = set(p.name for p in (ROOT / "deals-site" / "guides").glob("*.html"))
    new = sorted(after - before)
    if new:
        state["last_guide_date"] = TODAY
        q = load(DATA / "syndication-queue.json", [])
        save(DATA / "syndication-queue.json", q + [f"deals-site/guides/{n}" for n in new if f"deals-site/guides/{n}" not in q])
    ctx["pages_created"] = new
    return f"new guides: {new or 'none'}"


def step_social(state, ctx):
    out = ROOT / "content" / f"{TODAY}.md"
    if out.exists():
        return "drafts already exist for today"
    out.parent.mkdir(exist_ok=True)
    claude_agent("social-drafts.md", f"Date: {TODAY}. Write to content/{TODAY}.md.",
                 f"Read Write(content/{TODAY}.md)", timeout=900)
    ctx["social_drafts"] = out.exists()
    return "drafts written" if out.exists() else "no drafts produced"


def site_hash():
    h = hashlib.sha256()
    for d in ("deals-site", "netlify/functions"):  # functions are deployed with the site (backup scheduler)
        for f in sorted((ROOT / d).rglob("*")) if (ROOT / d).is_dir() else []:
            if f.is_file():
                h.update(f.relative_to(ROOT).as_posix().encode())
                h.update(f.read_bytes())
    try:  # a new GH_DISPATCH_TOKEN must reach the function env once -> forces one redeploy (value never stored)
        import netlify_env
        h.update(netlify_env.fingerprint().encode())
    except Exception:  # noqa: BLE001
        pass
    return h.hexdigest()


def step_build(state, ctx):
    run([PY, "scripts/build_site.py"])
    run([PY, "scripts/build_feed.py"], check=False)
    out = run([PY, "scripts/check_site.py"], check=False)
    ctx["checks_ok"] = out.strip().endswith("OK")
    if not ctx["checks_ok"]:
        raise RuntimeError("site checks failed; deploy blocked:\n" + out[-800:])
    # Pre-deploy gate: full test suite, feed, JSON-LD, affiliate tags (scripts/predeploy_gate.py).
    gate = run([PY, "scripts/predeploy_gate.py"], check=False)
    if "DEPLOY BLOCKED" in gate:
        ctx["checks_ok"] = False
        raise RuntimeError("pre-deploy gate failed; deploy blocked:\n" + gate[-800:])
    return "build + checks + pre-deploy gate OK"


def step_deploy(state, ctx):
    if not ctx.get("checks_ok"):
        return "skipped (checks not OK)"
    h = site_hash()
    if state.get("last_deploy_hash") == h:
        return "site unchanged since last deploy"
    site_id = env("NETLIFY_SITE_ID")
    if not site_id:
        raise RuntimeError("NETLIFY_SITE_ID missing")
    try:  # function env (GH_DISPATCH_TOKEN for netlify/functions/dispatch.mjs); never blocks the deploy
        import netlify_env
        log("netlify function env: " + ", ".join(f"{k} {v}" for k, v in netlify_env.sync().items()))
    except Exception as e:  # noqa: BLE001
        log(f"netlify function env sync failed: {str(e)[:120]}")
    cmd = [gs_tool("netlify"), "deploy", "--prod", "--dir", "deals-site", "--site", site_id, "--message", f"daily run {TODAY}"]
    if (ROOT / "netlify" / "functions").is_dir():
        cmd[3:3] = ["--functions", "netlify/functions"]
    out = run(cmd, timeout=600)
    if "Deploy is live" not in out:
        raise RuntimeError("deploy did not report live")
    state["last_deploy_hash"], state["last_deploy"] = h, TODAY
    ctx["deployed"] = True
    return "deployed"


def step_backup(state, ctx):
    run(["git", "pull", "-q", "--rebase", "--autostash"], check=False)
    run(["git", "add", "data", "deals-site", "content", "reports", "agents", "scripts", "docs", "research", "skills"], check=False)
    staged = run(["git", "diff", "--cached", "--name-only"], check=False)
    if any(s.strip().startswith(".env") for s in staged.splitlines()):
        run(["git", "reset", "-q"], check=False)
        raise RuntimeError(".env was staged; aborted commit")
    if not staged.strip():
        return "nothing to commit"
    run(["git", "commit", "-qm", f"Daily run {TODAY}"], check=False)
    run(["git", "push", "-q"], check=False)
    return f"committed {len(staged.splitlines())} file(s)"


def owner_chat_id(state):
    """Learn the owner's private chat id once they send /start to the bot (not a secret)."""
    if state.get("owner_chat_id"):
        return state["owner_chat_id"]
    token = env("TELEGRAM_BOT_TOKEN")
    try:
        with urllib.request.urlopen(f"https://api.telegram.org/bot{token}/getUpdates", timeout=20) as r:
            for u in json.load(r).get("result", []):
                m = u.get("message") or {}
                if m.get("chat", {}).get("type") == "private" and m.get("text", "").startswith("/start"):
                    state["owner_chat_id"] = m["chat"]["id"]
    except Exception:
        pass
    return state.get("owner_chat_id")


def notify(state, text):
    chat = owner_chat_id(state)
    if chat:
        try:
            data = urllib.parse.urlencode({"chat_id": chat, "text": text[:3900]}).encode()
            urllib.request.urlopen(f"https://api.telegram.org/bot{env('TELEGRAM_BOT_TOKEN')}/sendMessage", data, timeout=20)
            return
        except Exception:
            pass
    if sys.platform != "darwin":
        print(f"NOTIFY: {text}")
        return
    subprocess.run(["osascript", "-e", f'display notification "{text[:180]}" with title "Going Social daily run"'],
                   capture_output=True)


def step_report(state, ctx, results):
    products = load(DATA / "products.json", [])
    queue = load(DATA / "candidates" / "to-verify.json", [])
    posted = load(DATA / "posted.json", [])
    lines = [f"# Daily report {TODAY}", "",
             "| Metric | Value |", "|---|---|",
             f"| Products discovered | {ctx.get('discovered', 0)} |",
             f"| Products verified today (3.5★+) | {ctx.get('verified_today', 0)} |",
             f"| Added to site | {ctx.get('products_added', 0)} |",
             f"| Verified products total | {len(products)} |",
             f"| Verification queue | {len(queue)} (captcha-deferred today: {ctx.get('captcha_pending', 0)}) |",
             f"| Telegram products posted (all time) | {len(posted)} |",
             f"| Pages created | {', '.join(ctx.get('pages_created', [])) or 'none'} |",
             f"| Social drafts | {'content/' + TODAY + '.md' if ctx.get('social_drafts') else 'none'} |",
             f"| Site deployed | {'yes' if ctx.get('deployed') else 'no'} |",
             "| Website traffic / outbound clicks | needs Umami website ID (`ANALYTICS_UMAMI_WEBSITE_ID`) |",
             "", "## Steps", ""]
    lines += [f"- **{k}**: {v}" for k, v in results.items()]
    rej = load(DATA / "candidates" / f"verified-{TODAY}-rejected.json", [])
    rej_lines = [f"- {r['asin']} {r['title'][:50]} — {r['reason']}" for r in rej] + [f"- {r}" for r in ctx.get("rejections", [])]
    lines += ["", f"## Rejected today ({len(rej_lines)})", ""] + (rej_lines[:60] or ["- none"])
    lines += ["", "## Earnings", "Private: revenue and commission are shown only in the encrypted owner dashboard "
              "(the repository is public).", "",
              "## Blocked integrations",
              "- Pinterest: app trial pending; Standard access needed for public pins",
              "- Instagram/Facebook/YouTube: no API credentials connected",
              "- Cuelinks: login blocked; EarnKaro: manual link conversion only",
              "- GitHub Actions: billing block (Mac launchd runs instead)", ""]
    path = ROOT / "reports" / "daily" / f"{TODAY}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines))
    errors = [k for k, v in results.items() if str(v).startswith("ERROR")]
    notify(state, f"Going Social {TODAY}: +{ctx.get('products_added', 0)} products, "
                  f"{len(products)} live, deploy {'yes' if ctx.get('deployed') else 'no'}"
                  + (f", errors: {', '.join(errors)}" if errors else ", no errors") + f". Report: reports/daily/{TODAY}.md"
                  + (f". {ctx['community_pending']}" if ctx.get("community_pending") else ""))
    return str(path.relative_to(ROOT))


def step_catalog(state, ctx):
    out = run([PY, "scripts/catalog.py", "sync"])
    ann = run([PY, "scripts/campaigns.py", "annotate"], check=False)  # offer DB + campaign membership
    return (out.strip().splitlines()[0] if out.strip() else "synced") + "; " + (ann.strip().splitlines()[0] if ann.strip() else "")


def step_feed_check(state, ctx):
    out = run([PY, "scripts/feed_check.py"] + ([] if ctx.get("deployed") or state.get("last_deploy") else ["--no-live"]), check=False)
    return "feed valid" if "'valid': True" in out and "'valid': False" not in out else "feed problems (see log)"


def step_telegram_queue(state, ctx):
    out = run([PY, "scripts/telegram_queue.py"])
    camp = run([PY, "scripts/campaigns.py", "queue", "--channel", "telegram"], check=False)  # prepare-only
    return out.strip().splitlines()[0] + "; " + (camp.strip().splitlines()[0] if camp.strip() else "")


def step_shorts_review(state, ctx):
    out = run([PY, "scripts/shorts_review.py", "--limit", os.environ.get("SHORTS_REVIEW_LIMIT", "2")], timeout=900, check=False)
    lines = [l for l in out.splitlines() if l.startswith("review queue")]
    return lines[-1] if lines else "no output"


def step_summary(state, ctx):
    run([PY, "scripts/catalog.py", "sync"], check=False)
    out = run([PY, "scripts/daily_summary.py"]).strip()
    try:  # public-safe growth report (no revenue): reports/growth/<date>.md
        sys.path.insert(0, str(ROOT / "scripts"))
        import growth_daily_report
        path, _ = growth_daily_report.write(TODAY)
        out += f" | growth report: {path.relative_to(ROOT)}"
    except Exception as e:  # noqa: BLE001 - the summary itself must still be sent
        out += f" | growth report failed: {str(e)[:120]}"
    return out


def agent_login_missing():
    """In the cloud the isolated agents log in with CLAUDE_CODE_OAUTH_TOKEN; without it they skip (no wasted minutes)."""
    return os.environ.get("GS_CLOUD") == "1" and not os.environ.get("CLAUDE_CODE_OAUTH_TOKEN")

NO_AGENT_LOGIN = "skipped (cloud: CLAUDE_CODE_OAUTH_TOKEN secret not set; run `claude setup-token` once)"


def step_trending(state, ctx):
    """Daily trend discovery with the isolated web-only agent (scripts/discover_trending.py).
    Separate switch ENABLE_TRENDING=1; ENABLE_AGENTS stays off. Python validates everything."""
    if env("ENABLE_TRENDING") != "1":
        return "skipped (ENABLE_TRENDING is off)"
    if agent_login_missing():
        return NO_AGENT_LOGIN
    log("$ discover_trending.py --limit 50")
    r = subprocess.run([PY, "scripts/discover_trending.py", "--limit", "50"], cwd=ROOT, capture_output=True,
                       text=True, timeout=2400)
    out = (r.stdout or "") + (r.stderr or "")
    with LOG.open("a") as f:
        f.write(out[-6000:] + "\n")
    tail = ([l for l in out.strip().splitlines() if "[trending]" in l][-1:] or ["no output"])[0].split("] ", 1)[-1]
    # exit codes (discover_trending.py): 0 ok / 0 new, 1 unusable output, 2 auth missing/failed, 3 agent error
    if r.returncode == 2:
        raise RuntimeError(f"Claude authentication problem, no discovery ran: {tail}")
    if r.returncode != 0:
        raise RuntimeError(f"trend discovery failed (exit {r.returncode}): {tail}")
    return tail


def step_coupons(state, ctx):
    """Coupon refresh agent (docs/coupons.md): expire by real dates, sync approved India programs from the networks,
    take down offers the network no longer returns, find replacements, write reports/coupons/<date>.md.
    A network/API failure is an ERROR (visible in the summary + health alert); existing valid coupons stay."""
    sys.path.insert(0, str(ROOT / "scripts"))
    import coupon_sync
    summary, errors = coupon_sync.refresh()
    if errors:
        raise RuntimeError("coupon refresh had failures (existing coupons kept): " + " | ".join(errors) + " || " + summary)
    return summary


def step_pool(state, ctx):
    """Balanced 10–20 product pool for today's channels (scripts/daily_pool.py)."""
    out = run([PY, "scripts/daily_pool.py"], check=False)
    tail = [l for l in out.strip().splitlines() if "[daily-pool]" in l][-1:] or ["no output"]
    return tail[0].split("] ", 1)[-1]


def step_community(state, ctx):
    """Reddit/Quora community module (docs/community-module.md): discover -> draft -> auto-publish only to the
    owner's own subreddit (needs COMMUNITY_AUTO_PUBLISH=1 + REDDIT_AUTO_POST=1 + Reddit API) -> daily report.
    Third-party Reddit needs per-item `community_review.py approve`; Quora is manual. Switch: ENABLE_COMMUNITY=1."""
    if env("ENABLE_COMMUNITY") != "1":
        return "skipped (ENABLE_COMMUNITY is off)"
    extra = ["--dry-run", "--no-agent"] if "--dry-run" in sys.argv else []
    notes = []
    no_agent = ["--no-agent"] if agent_login_missing() and not extra else []
    for cmd in (["scripts/community_discover.py", *extra, *no_agent], ["scripts/community_draft.py", *extra],
                ["scripts/community_publish.py", "report" if extra else "auto"]):
        out = run([PY, *cmd], timeout=2400, check=False)
        tail = [l for l in out.strip().splitlines() if "[community]" in l][-1:] or ["no output"]
        notes.append(tail[0].split("] ", 1)[-1][:160])
    try:  # owner notification: ready-draft count + top 3 (sent with the daily report notify; no action required)
        sys.path.insert(0, str(ROOT / "scripts"))
        import community_publish
        waiting = community_publish.pending()
        if waiting:
            ctx["community_pending"] = f"{len(waiting)} community drafts ready, no action needed (top: " + "; ".join(
                f"{i['id']} {i['platform']} {i['title'][:40]}" for i in waiting[:3]) + ")"
            notes.append(ctx["community_pending"])
    except Exception as e:
        notes.append(f"pending count unavailable: {str(e)[:80]}")
    return " | ".join(notes)


def step_telegram_growth(state, ctx):
    """Telegram growth (docs/telegram-growth.md): discover public deal channels (isolated web-only agent),
    qualify via Bot API (read-only), email outreach only where publicly invited (ENABLE_TELEGRAM_OUTREACH=1),
    report to the owner's private chat. Promo posts run at slots from the telegram-post job, not here.
    Switch: ENABLE_TELEGRAM_GROWTH=1."""
    if env("ENABLE_TELEGRAM_GROWTH") != "1":
        return "skipped (ENABLE_TELEGRAM_GROWTH is off)"
    if agent_login_missing():
        return NO_AGENT_LOGIN
    cmd = [PY, "scripts/telegram_growth.py", "daily"] + (["--dry-run"] if "--dry-run" in sys.argv else [])
    out = run(cmd, timeout=2400, check=False)
    tail = [l for l in out.strip().splitlines() if "[telegram-growth]" in l][-1:] or ["no output"]
    return tail[0].split("] ", 1)[-1][:300]


def step_revenue_prep(state, ctx):
    """Import any Associates report downloads (data/revenue/imports/) and refresh the 10 focus products
    (data/revenue/focus-<date>.json; daily_pool boosts them)."""
    a = run([PY, "scripts/associates_import.py"], check=False)
    b = run([PY, "scripts/focus_products.py"], check=False)
    return ((a.strip().splitlines() or ["import: no output"])[-1][:140] + " | "
            + (b.strip().splitlines() or ["focus: no output"])[-1][:140])


def step_revenue_report(state, ctx):
    """Revenue model + daily revenue report (reports/revenue/<date>.md): actual vs estimate clearly labelled."""
    run([PY, "scripts/revenue_model.py"], check=False)
    out = run([PY, "scripts/revenue_daily_report.py"], check=False)
    return (out.strip().splitlines() or ["revenue report written"])[-1][:300]


def step_growth_content(state, ctx):
    """Content engine (docs/growth/): one verified product -> Telegram/Pinterest/Reel/FB/WhatsApp/newsletter bundle,
    regional IG/FB calendar, WhatsApp-ready Channel text. Media for Meta + the IndexNow key file are copied into
    deals-site so the next build/deploy serves them. Local files only; publishing happens in growth_publish."""
    dry = "--dry-run" in sys.argv
    out = run([PY, "scripts/content_engine.py", "--limit", "10", "--regional", *(["--dry-run"] if dry else [])], check=False)
    if not dry:
        run([PY, "scripts/whatsapp_messages.py"], check=False)
        key = next((p for p in (DATA / "indexnow").glob("*.txt")), None)
        if key and not (ROOT / "deals-site" / key.name).exists():
            shutil.copy(key, ROOT / "deals-site" / key.name)
        if env("ENABLE_META") == "1":
            run([PY, "scripts/meta_publish.py", "prepare-media"], check=False)
            src, dst = DATA / "meta" / "media", ROOT / "deals-site" / "media"
            if src.exists():
                shutil.copytree(src, dst, dirs_exist_ok=True)
    return (out.strip().splitlines() or ["content engine: no output"])[-1][:300]


def step_growth_publish(state, ctx):
    """After deploy: IndexNow (ENABLE_INDEXNOW), Meta calendar publishing (ENABLE_META + META_PUBLISH),
    weekly influencer discovery on Mondays (ENABLE_INFLUENCER_DISCOVERY). Each script enforces its own switch."""
    dry = ["--dry-run"] if "--dry-run" in sys.argv else []
    notes = []
    # auto_syndicate: one live guide a day as a short summary on the Blogger blog, linking back (BLOGGER_PUBLISH=1).
    for cmd in ([PY, "scripts/indexnow.py", "submit", *dry], [PY, "scripts/meta_publish.py", "publish", "--source", "pins", *dry],
                [PY, "scripts/auto_syndicate.py", "--max", "1", *dry]):
        out = run(cmd, check=False)
        notes.append((out.strip().splitlines() or ["no output"])[-1][:140])
    if dt.date.today().weekday() == 0 and env("ENABLE_INFLUENCER_DISCOVERY") == "1" and not dry and not agent_login_missing():
        out = run([PY, "scripts/influencer_discovery.py"], timeout=2400, check=False)
        notes.append((out.strip().splitlines() or ["influencers: no output"])[-1][:140])
    return " | ".join(notes)


def step_growth_insights(state, ctx):
    """22:30: Meta insights + regional performance report (only when Meta is connected)."""
    if env("ENABLE_META") != "1":
        return "skipped (ENABLE_META is off)"
    run([PY, "scripts/meta_publish.py", "insights"], check=False)
    out = run([PY, "scripts/meta_publish.py", "report"], check=False)
    return (out.strip().splitlines() or ["meta report written"])[-1][:300]


def step_newsletter_push(state, ctx):
    """Newsletter (Brevo, weekly by default) + web push (OneSignal, max 1/day). Each script is gated by its own
    switches (ENABLE_NEWSLETTER/NEWSLETTER_SEND, ENABLE_PUSH/PUSH_SEND) and reports NOT_CONFIGURED without keys."""
    dry = ["--dry-run"] if "--dry-run" in sys.argv else []
    a = run([PY, "scripts/newsletter.py", *dry], check=False)
    b = run([PY, "scripts/push_notify.py", *dry], check=False)
    if not dry:
        run([PY, "scripts/newsletter.py", "--report"], check=False)
    return ((a.strip().splitlines() or ["newsletter: no output"])[-1][:150] + " | "
            + (b.strip().splitlines() or ["push: no output"])[-1][:150])


def step_images(state, ctx):
    """Product images before the build: Amazon Creators API URLs (24 h cache; no-op until configured), owner photos and
    licensed similar-item photos (bounded, rate-limited, remembered), then a library check. Never blocks the run."""
    a = run([PY, "scripts/amazon_creators.py", "refresh"], check=False, timeout=600)
    b = run([PY, "scripts/image_library.py", "acquire", "--limit", "15"], check=False, timeout=900)
    c = run([PY, "scripts/image_library.py", "validate"], check=False, timeout=300)
    last = lambda out: (out.strip().splitlines() or [""])[-1][:140]
    return f"{last(a)} | {last(b)} | {last(c)}"


def step_wishlink(state, ctx):
    """Owner's Wishlink products (data/wishlink/inbox + pending-seeds) -> products.json (scripts/wishlink_import.py)."""
    out = run([PY, "scripts/wishlink_import.py", "run"], check=False)
    tail = [l for l in out.strip().splitlines() if l.startswith("[wishlink]")][-1:] or ["no output"]
    return tail[0].split("] ", 1)[-1]


def step_seo_report(state, ctx):
    """Daily SEO + affiliate performance report (docs/seo/): every metric tagged actual|estimate|unavailable.
    First refreshes Google's own index status of every sitemap URL (scripts/seo_health.py inspect, read-only GSC)."""
    ins = run([PY, "scripts/seo_health.py", "inspect"], check=False, timeout=600)
    out = run([PY, "scripts/seo_daily_report.py"], check=False)
    out = (ins.strip().splitlines() or [""])[-1][:120] + " | " + out
    return (out.strip().splitlines() or ["seo report written"])[-1][:300]


def step_health(state, ctx):
    """Scheduler health (docs/operations.md): job runs, failures, missed slots; alerts the owner once per issue."""
    run([PY, "scripts/health_check.py", "--alert", "--quiet"], check=False)
    return f"health check written (reports/health-{TODAY}.md)"


STEPS = ["catalog", "trending", "merge", "wishlink", "verify", "pool", "coupons", "research", "content", "social", "revenue_prep", "growth_content", "images", "build", "deploy", "growth_publish", "feed_check",
         "telegram_queue", "newsletter_push", "shorts_review", "community", "telegram_growth", "seo_report", "revenue_report", "growth_insights", "backup", "health", "summary"]
AGENT_STEPS = {"research", "content", "social"}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--skip-agents", action="store_true")
    ap.add_argument("--only")
    a = ap.parse_args()
    lock = DATA / (f".daily-{a.only.replace(',', '-')}.lock" if a.only else ".daily.lock")  # one lock per step subset
    if lock.exists() and time.time() - lock.stat().st_mtime < 3 * 3600:
        print("another run is in progress; exiting")
        return
    lock.write_text(str(os.getpid()))
    state = load(STATE, {})
    ctx, results = {}, {}
    try:  # private business data: decrypt the committed bundle into data/private/ (cloud runs start empty)
        sys.path.insert(0, str(ROOT / "scripts"))
        import private_store
        log(private_store.restore())
    except Exception as e:  # noqa: BLE001
        log(f"private bundle restore skipped: {str(e)[:120]}")
    only = set(a.only.split(",")) if a.only else None
    log(f"=== daily run {TODAY} (dry_run={a.dry_run}) ===")
    try:
        for name in STEPS:
            if only and name not in only:
                continue
            # Owner-controlled switches (.env). All default OFF until the owner approves:
            #   ENABLE_AGENTS=1  headless Claude agents (research/content/social; uses the Claude plan)
            #   AUTO_DEPLOY=1    deploy to Netlify when checks pass and the site changed
            #   AUTO_COMMIT=1    commit + push data/site changes to GitHub
            if name in AGENT_STEPS and (a.skip_agents or a.dry_run or env("ENABLE_AGENTS") != "1"):
                results[name] = "skipped (ENABLE_AGENTS is off)"
                continue
            if name == "deploy" and env("AUTO_DEPLOY") != "1":
                results[name] = "skipped (AUTO_DEPLOY is off; site built and checked locally)"
                continue
            if name == "backup" and env("AUTO_COMMIT") != "1":
                results[name] = "skipped (AUTO_COMMIT is off; changes stay local)"
                continue
            if a.dry_run and name in {"deploy", "backup", "verify", "shorts_review", "health", "trending"}:
                results[name] = "skipped (dry run)"
                continue
            for attempt in (1, 2):
                try:
                    results[name] = globals()[f"step_{name}"](state, ctx)
                    break
                except Exception as e:
                    log(f"step {name} attempt {attempt} failed: {e}\n{traceback.format_exc()[-1500:]}")
                    results[name] = f"ERROR: {str(e)[:300]}"
                    if name in {"build", "trending"}:  # no retry: failed checks block deploy; agent runs are long
                        break
                    time.sleep(10)
            log(f"{name}: {results[name]}")
        results["report"] = step_report(state, ctx, results) if not a.dry_run else "skipped (dry run)"
        state["last_run"], state["last_results"] = TODAY, results
        save(STATE, state)
    finally:
        lock.unlink(missing_ok=True)
        try:  # re-encrypt private business data into data/secure/ (committed; unreadable without the key)
            import private_store
            log(private_store.sync())
        except Exception as e:  # noqa: BLE001
            log(f"private bundle sync skipped: {str(e)[:120]}")
    log("=== done ===")


if __name__ == "__main__":
    main()
