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
    import shutil
    return shutil.which(name) or (f"/opt/homebrew/bin/{name}" if Path(f"/opt/homebrew/bin/{name}").exists() else name)


CLAUDE = gs_tool("claude")
VERIFY_BATCH = int(os.environ.get("VERIFY_BATCH", "50"))  # ~6 s each; Amazon rate-limits bursts

# Expected commission by category (research/affiliate-market-2026.md, Amazon India fee schedule
# checked Nov 2026; devotional assumed "All other" 5%, LOW confidence). Used only for scoring.
COMMISSION = {"Shiva Paintings": 5.0, "Deity Paintings": 5.0, "Car Dashboard Idols": 5.0, "Keychains": 5.0,
              "Devotional": 5.0, "Home Decor": 3.61, "Gifts & Decor": 3.61, "Home & Kitchen": 3.2,
              "Car Accessories": 3.78, "Fashion": 5.63, "Beauty": 6.4, "Personal Care": 5.0, "Electronics": 2.24}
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

def step_merge(state, ctx):
    products = load(DATA / "products.json", [])
    have = {p.get("asin") or p.get("url") for p in products}
    merged = set(state.setdefault("merged_files", []))
    added, rejected = 0, 0
    for f in sorted((DATA / "candidates").glob("verified-*.json")):
        if f.name in merged:
            continue
        for p in load(f, []):
            a = p.get("asin")
            ok = (a and a not in have and a not in KNOWN_BAD and (p.get("_stars") or 0) >= MIN_STARS
                  and p.get("_available", True) and not p.get("_commission_note"))
            if ok:
                p.setdefault("store", "amazon")
                p["added"] = TODAY
                p["_score"] = score(p)
                products.append(p)
                have.add(a)
                added += 1
            else:
                rejected += 1
                reason = ("duplicate" if a in have else "known bad" if a in KNOWN_BAD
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
    queue = load(DATA / "candidates" / "to-verify.json", [])
    if not queue:
        return "queue empty"
    batch, rest = queue[:VERIFY_BATCH], queue[VERIFY_BATCH:]
    src = DATA / "candidates" / f"batch-{TODAY}.json"
    out = DATA / "candidates" / f"verified-{TODAY}.json"
    if out.exists():
        return "already verified a batch today"
    save(src, batch)
    run([PY, "scripts/verify_asins.py", str(src), str(out), str(MIN_STARS)], timeout=900, check=False)
    pending = load(str(out).replace(".json", "") + "-pending.json", [])
    save(DATA / "candidates" / "to-verify.json", pending + rest)  # captcha'd items go back on top
    src.unlink(missing_ok=True)
    ctx["verified_today"] = len(load(out, []))
    ctx["captcha_pending"] = len(pending)
    # merge immediately so today's build includes them
    return f"checked {len(batch) - len(pending)}, passed {ctx['verified_today']}, back in queue {len(pending)}; " + step_merge(state, ctx)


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
    for f in sorted((ROOT / "deals-site").rglob("*")):
        if f.is_file():
            h.update(f.relative_to(ROOT).as_posix().encode())
            h.update(f.read_bytes())
    return h.hexdigest()


def step_build(state, ctx):
    run([PY, "scripts/build_site.py"])
    run([PY, "scripts/build_feed.py"], check=False)
    out = run([PY, "scripts/check_site.py"], check=False)
    ctx["checks_ok"] = out.strip().endswith("OK")
    if not ctx["checks_ok"]:
        raise RuntimeError("site checks failed; deploy blocked:\n" + out[-800:])
    return "build + checks OK"


def step_deploy(state, ctx):
    if not ctx.get("checks_ok"):
        return "skipped (checks not OK)"
    h = site_hash()
    if state.get("last_deploy_hash") == h:
        return "site unchanged since last deploy"
    site_id = env("NETLIFY_SITE_ID")
    if not site_id:
        raise RuntimeError("NETLIFY_SITE_ID missing")
    out = run([gs_tool("netlify"), "deploy", "--prod", "--dir", "deals-site", "--site", site_id,
               "--message", f"daily run {TODAY}"], timeout=600)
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
    earnings = run([PY, "scripts/earnings_report.py"], check=False)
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
    lines += ["", "## Earnings (from data/earnings-log.csv)", "```", earnings.strip(), "```", "",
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
                  + (f", errors: {', '.join(errors)}" if errors else ", no errors") + f". Report: reports/daily/{TODAY}.md")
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
    return run([PY, "scripts/daily_summary.py"]).strip()


def step_trending(state, ctx):
    """Daily trend discovery with the isolated web-only agent (scripts/discover_trending.py).
    Separate switch ENABLE_TRENDING=1; ENABLE_AGENTS stays off. Python validates everything."""
    if env("ENABLE_TRENDING") != "1":
        return "skipped (ENABLE_TRENDING is off)"
    out = run([PY, "scripts/discover_trending.py", "--limit", "50"], timeout=2400, check=False)
    tail = [l for l in out.strip().splitlines() if "[trending]" in l][-1:] or ["no output"]
    return tail[0].split("] ", 1)[-1]


def step_pool(state, ctx):
    """Balanced 10–20 product pool for today's channels (scripts/daily_pool.py)."""
    out = run([PY, "scripts/daily_pool.py"], check=False)
    tail = [l for l in out.strip().splitlines() if "[daily-pool]" in l][-1:] or ["no output"]
    return tail[0].split("] ", 1)[-1]


STEPS = ["catalog", "trending", "merge", "verify", "pool", "research", "content", "social", "build", "deploy", "feed_check",
         "telegram_queue", "shorts_review", "backup", "summary"]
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
            if a.dry_run and name in {"deploy", "backup", "verify", "shorts_review"}:
                results[name] = "skipped (dry run)"
                continue
            for attempt in (1, 2):
                try:
                    results[name] = globals()[f"step_{name}"](state, ctx)
                    break
                except Exception as e:
                    log(f"step {name} attempt {attempt} failed: {e}\n{traceback.format_exc()[-1500:]}")
                    results[name] = f"ERROR: {str(e)[:300]}"
                    if name in {"build"}:  # don't retry failed checks; block deploy instead
                        break
                    time.sleep(10)
            log(f"{name}: {results[name]}")
        results["report"] = step_report(state, ctx, results) if not a.dry_run else "skipped (dry run)"
        state["last_run"], state["last_results"] = TODAY, results
        save(STATE, state)
    finally:
        lock.unlink(missing_ok=True)
    log("=== done ===")


if __name__ == "__main__":
    main()
