#!/usr/bin/env python3
"""Daily trending-product discovery (up to 50 candidates/day).

Signals: Google Trends daily RSS for India (official public feed), upcoming festivals/seasons
(data/festivals.json if present, else a built-in month→season map), plus a headless Claude agent that
has ONLY WebSearch/WebFetch (--tools "WebSearch,WebFetch": no file, shell or .env access; tested 29 Nov)
and returns JSON on stdout. This script validates the JSON, dedupes against everything we already
have, and appends new candidates to data/candidates/to-verify.json with their trend signal. Nothing is
published here: candidates wait in data/candidates/to-verify.json for the owner's manual review
(scripts/candidate_review.py); automated Amazon page checks are disabled (compliance).
Exit codes: 0 ok (incl. "0 new candidates"), 1 unusable agent output, 2 Claude auth missing/failed,
3 agent error (CLI missing, isolation preflight failed, timeout). Status: data/trends/<date>-status.json.

Switch: ENABLE_TRENDING=1 in .env (separate from ENABLE_AGENTS, which stays off). Uses the Claude plan.
Usage: python3 scripts/discover_trending.py [--dry-run] [--limit 50] [--no-agent]
"""
import argparse
import datetime as dt
import json
import os
import re
import subprocess
import sys
import tempfile
import urllib.request
import xml.dom.minidom
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gs_common as gs  # noqa: E402

NAME = "trending"
TRENDS_RSS = "https://trends.google.com/trending/rss?geo=IN"
CLAUDE = gs.tool_path("claude")
ASIN_RE = re.compile(r"^[A-Z0-9]{10}$")
SEASON = {  # fallback when data/festivals.json is not available
    1: "winter, Makar Sankranti/Pongal/Lohri, Republic Day sales", 2: "Valentine's Day gifting, Maha Shivratri (devotional)",
    3: "Holi, summer prep", 4: "summer, Akshaya Tritiya gifting", 5: "summer cooling, Mother's Day",
    6: "monsoon prep, Father's Day", 7: "monsoon, Prime Day period", 8: "Raksha Bandhan, Independence Day sales, Janmashtami",
    9: "Ganesh Chaturthi, Onam, festive pre-sale", 10: "Navratri, Durga Puja, Dussehra, big festive sales",
    11: "Diwali/Dhanteras décor & gifting, wedding season, Black Friday", 12: "Christmas & New Year gifting, winter wear, wedding season"}


def trends_topics(opener=None):
    try:
        req = urllib.request.Request(TRENDS_RSS, headers={"User-Agent": "Mozilla/5.0"})
        with (opener or urllib.request.urlopen)(req, timeout=20) as r:
            doc = xml.dom.minidom.parseString(r.read())
        out = []
        for it in doc.getElementsByTagName("item"):
            t = it.getElementsByTagName("title")[0].firstChild.data
            tr = it.getElementsByTagName("ht:approx_traffic")
            out.append({"topic": t, "traffic": tr[0].firstChild.data if tr else ""})
        return out
    except Exception as e:
        gs.log(NAME, f"Google Trends RSS unavailable: {e}")
        return []


def upcoming_context(today, days=45):
    """Festivals in the next N days from data/festivals.json (campaign engine) if present."""
    data = gs.load_json(gs.DATA / "festivals.json", None)
    items = []
    if isinstance(data, dict):
        data = data.get("events") or data.get("festivals") or []
    for ev in data or []:
        d = ev.get("date") or ev.get("start_date")
        try:
            when = dt.date.fromisoformat(str(d)[:10])
        except (TypeError, ValueError):
            continue
        if 0 <= (when - today).days <= days:
            items.append(f"{ev.get('name')} on {when} ({(when - today).days} days, {ev.get('status') or ev.get('confidence', '')}); "
                         f"categories: {', '.join(ev.get('categories', [])[:6])}")
    return items or [f"Season for {today:%B}: {SEASON[today.month]}"]


def known_asins():
    seen = set(gs.load_json(gs.DATA / "posted.json", []))
    for f in ("products.json", "archived-products.json", "candidates/to-verify.json", "pending-seeds.json"):
        for p in gs.load_json(gs.DATA / f, []):
            if p.get("asin"):
                seen.add(p["asin"])
    for f in (gs.DATA / "candidates").glob("verified-*-rejected.json"):
        seen |= {r.get("asin") for r in gs.load_json(f, [])}
    try:  # ASINs already found dead / low-rated in earlier rounds
        import daily_run
        seen |= set(daily_run.KNOWN_BAD)
    except Exception:
        pass
    return {a for a in seen if a}


def parse_agent_output(text, exclude, limit, stats=None):
    m = re.search(r"BEGIN_JSON\s*(\[.*?\])\s*END_JSON", text, re.S) or re.search(r"(\[\s*\{.*\}\s*\])", text, re.S)
    if not m:
        return [], "no JSON array in agent output"
    try:
        raw = json.loads(m.group(1))
    except json.JSONDecodeError as e:
        return [], f"invalid JSON: {e}"
    if not isinstance(raw, list):
        return [], "agent JSON is not a list"
    if stats is not None:
        stats["raw"] = len(raw)
    out, seen = [], set()
    for p in raw:
        if not isinstance(p, dict):
            continue
        a = str(p.get("asin", "")).strip().upper()
        if not ASIN_RE.match(a) or a in exclude or a in seen or not p.get("title") or not p.get("category"):
            continue
        seen.add(a)
        t = p.get("trend") if isinstance(p.get("trend"), dict) else {}
        out.append({"asin": a, "title": str(p["title"])[:120], "category": p["category"],
                    "blurb": str(p.get("blurb", ""))[:200], "seen_at": p.get("seen_at", ""),
                    "trend": {"source": t.get("source", ""), "detail": str(t.get("detail", ""))[:200],
                              "evidence_url": t.get("evidence_url", "")},
                    "discovered_at": dt.datetime.now().isoformat(timespec="minutes"), "source": "trending-agent"})
        if len(out) >= limit:
            break
    return out, None


ISOLATION = ["--model", "sonnet", "--permission-mode", "dontAsk",
             "--tools", "WebSearch,WebFetch",                 # only these built-in tools exist
             "--allowedTools", "WebSearch,WebFetch",          # and only these are permitted
             "--disallowedTools", "Read,Write,Edit,Bash,Glob,Grep,NotebookEdit,Agent,Task",
             "--strict-mcp-config", "--mcp-config", '{"mcpServers":{}}',  # no MCP connectors
             "--setting-sources", "",                         # ignore user/project settings and allow rules
             "--no-session-persistence", "--output-format", "text"]


def _safe_env():
    """Environment for the agent: keep what Claude needs to find its login (HOME, USER, PATH...),
    drop anything that looks like a credential. Project secrets live in .env, which is never loaded here."""
    import os
    bad = ("TOKEN", "SECRET", "KEY", "PASSWORD", "PASS", "AUTH", "CREDENTIAL", "COOKIE")
    keep = {"CLAUDE_CODE_OAUTH_TOKEN"}  # the agent's own login in CI (it has no tools that could read it)
    env = {k: v for k, v in os.environ.items() if k in keep or not any(b in k.upper() for b in bad)}
    env.setdefault("PATH", "/usr/bin:/bin:/opt/homebrew/bin")
    env.setdefault("HOME", str(Path.home()))
    env.setdefault("USER", Path.home().name)
    return env


def _claude(prompt, timeout):
    with tempfile.TemporaryDirectory() as td:  # empty working directory
        r = subprocess.run([CLAUDE, "-p", prompt, *ISOLATION], cwd=td, capture_output=True, text=True,
                           timeout=timeout, env=_safe_env())
    return r.returncode, r.stdout + ("\n" + r.stderr if r.returncode else "")


def preflight(run=None, info=None):
    """Refuse to research unless the agent reports exactly WebSearch + WebFetch (security guard)."""
    run = run or _claude  # looked up at call time (a default argument would freeze it and bypass test mocks)
    code, out = run("List the exact names of every tool available to you, one per line, prefixed TOOL: , "
                    "and nothing else.", 180)
    tools = {l.split("TOOL:", 1)[1].strip().strip("`* ") for l in out.splitlines() if "TOOL:" in l}
    if info is not None and not tools and code:
        info["auth"] = auth_problem(out)      # login problem (reported by run_agent), not an isolation problem
    ok = bool(tools) and tools <= {"WebSearch", "WebFetch"}
    return ok, sorted(tools)


EXIT_OK, EXIT_UNUSABLE, EXIT_AUTH, EXIT_ERROR = 0, 1, 2, 3
AUTH_PATTERNS = re.compile(r"not logged in|please run /login|/login|invalid api key|authentication_error|"
                           r"oauth token (has )?expired|invalid (oauth|bearer) token|unauthorized|\b401\b|"
                           r"credit balance is too low", re.I)


def snippet(text, n=240):
    """Short, log-safe view of what the agent said (long token-like strings masked) for diagnosing empty runs."""
    t = re.sub(r"[A-Za-z0-9_\-+/=]{32,}", "[…]", " ".join((text or "").split()))
    return (t[:n] + "…") if len(t) > n else (t or "(empty output)")


class AgentAuthError(RuntimeError):
    """Claude could not log in (missing/expired CLAUDE_CODE_OAUTH_TOKEN or no local login)."""


class AgentError(RuntimeError):
    """The agent could not run (CLI missing, isolation preflight failed, timeout)."""


def auth_problem(text):
    """Short reason if the CLI output is a login/auth failure, else ''. Never echoes secrets (the CLI doesn't print them)."""
    m = AUTH_PATTERNS.search(text or "")
    return (text or "").strip().splitlines()[0][:160] if m else ""


def run_agent(prompt, timeout=1500):
    info = {}
    try:
        ok, tools = preflight(info=info)
    except FileNotFoundError:
        raise AgentError("claude CLI not installed")
    except subprocess.TimeoutExpired:
        raise AgentError("isolation preflight timed out")
    if not ok and info.get("auth"):
        raise AgentAuthError(info["auth"])
    if not ok:
        raise AgentError(f"isolation preflight failed; agent tools = {tools}")
    try:
        code, out = _claude(prompt, timeout)
    except subprocess.TimeoutExpired:
        raise AgentError(f"agent timed out after {timeout}s")
    why = auth_problem(out) if code else ""
    if why:
        raise AgentAuthError(why)
    return out


def main(argv=None, agent=run_agent, trends=trends_topics):
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--limit", type=int, default=50)
    ap.add_argument("--no-agent", action="store_true")
    a = ap.parse_args(argv)
    today = dt.date.today()
    topics = trends()
    context = upcoming_context(today)
    exclude = known_asins()
    gs.save_json(gs.DATA / "trends" / f"{today}.json", {"date": str(today), "google_trends_in": topics, "context": context})
    if a.no_agent or (agent is run_agent and gs.env("ENABLE_TRENDING") != "1"):
        gs.log(NAME, f"agent skipped (ENABLE_TRENDING!=1 or --no-agent); saved {len(topics)} trend topics")
        return 0
    prompt = ((gs.ROOT / "agents" / "trending-discovery.md").read_text()
              + f"\n\n## Today: {today}\n### Google Trends India (today)\n"
              + "\n".join(f"- {t['topic']} ({t['traffic']})" for t in topics[:20])
              + "\n### Upcoming festivals / season\n" + "\n".join(f"- {c}" for c in context)
              + f"\n### Exclude these ASINs\n{', '.join(sorted(exclude))}\n\nReturn at most {a.limit} products.")
    def status(kind, detail, code, queued=0):
        gs.save_json(gs.DATA / "trends" / f"{today}-status.json",
                     {"date": str(today), "status": kind, "detail": detail, "queued": queued,
                      "at": dt.datetime.now().isoformat(timespec="minutes")})
        gs.log(NAME, f"{kind.upper()}: {detail}")
        return code

    if agent is run_agent and os.environ.get("GS_CLOUD") == "1" and not os.environ.get("CLAUDE_CODE_OAUTH_TOKEN"):
        return status("auth_missing", "CLAUDE_CODE_OAUTH_TOKEN is not set in GitHub Actions secrets", EXIT_AUTH)
    with gs.FileLock("trending"):
        try:
            text = agent(prompt)
        except AgentAuthError as e:
            return status("auth_failed", f"Claude login failed: {e}", EXIT_AUTH)
        except AgentError as e:
            return status("error", str(e), EXIT_ERROR)
        stats = {}
        found, err = parse_agent_output(text, exclude, a.limit, stats)
        if err:
            return status("unusable", f"agent returned nothing usable: {err}; agent said: {snippet(text)}", EXIT_UNUSABLE)
        with_signal = sum(1 for p in found if p["trend"]["source"])
        if a.dry_run:
            gs.log(NAME, f"DRY RUN: {len(found)} new candidates ({with_signal} with a trend signal)")
            return EXIT_OK
        if not found:
            return status("no_candidates", f"agent listed {stats.get('raw', 0)} products, 0 new after validation/dedupe; "
                          "nothing queued", EXIT_OK)
        queue = gs.load_json(gs.DATA / "candidates" / "to-verify.json", [])
        gs.save_json(gs.DATA / "candidates" / "to-verify.json", found + queue)  # newest first, for manual review
        gs.save_json(gs.DATA / "trends" / f"{today}-candidates.json", found)
        return status("ok", f"queued {len(found)} new candidates ({with_signal} with a trend signal) for manual review",
                      EXIT_OK, len(found))


if __name__ == "__main__":
    sys.exit(main())
