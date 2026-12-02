#!/usr/bin/env python3
"""Automatic review of AI-discovered product candidates (owner, 1 Dec 2026: "no manual work at all").

Until now candidates waited in data/candidates/to-verify.json for a person to approve them (Amazon page checks were
disabled 29 Nov 2026), and 293 piled up. This agent replaces the person: a Claude CLI agent with ONLY the WebSearch
tool (no WebFetch, so no Amazon page is fetched by us or the agent) checks each candidate in search results:
the ASIN is a live amazon.in listing, the title matches, and the star rating shown in results.

  approve  live + title matches + stars >= candidate_review.MIN_STARS (3.5) + not audio
           -> data/candidates/verified-auto-<date>.json (merged by the next morning run like manual approvals)
  reject   stars below the minimum, not a match, audio, or unconfirmed twice
           -> data/candidates/verified-auto-<date>-rejected.json (never suggested again)
  retry    unconfirmed once (kept in the queue, attempts counted in data/candidates/auto-review-log.json)

Order: the learning loop's best categories first (devotional, car...), newest first. Prices are never recorded.

  python3 scripts/candidate_auto_review.py run [--limit 15] [--batch 5] [--dry-run]
"""
import argparse
import datetime as dt
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import candidate_review as cr  # noqa: E402
import gs_common as gs  # noqa: E402

NAME = "candidate-auto-review"
CLAUDE = gs.tool_path("claude")
ISOLATION = ["--model", "sonnet", "--permission-mode", "dontAsk", "--tools", "WebSearch", "--allowedTools", "WebSearch"]
CATEGORY_PAGE = {"Devotional": "devotional.html", "Shiva Paintings": "devotional.html", "Deity Paintings": "devotional.html",
                 "Car Dashboard Idols": "car.html", "Car Accessories": "car.html", "Home Decor": "home-decor.html",
                 "Gifts & Decor": "home-decor.html", "Home & Kitchen": "home-kitchen.html"}
PROMPT = """You check products for an Indian shopping site. Use ONLY web search (you have no other tool).
For each product below, search for its ASIN and title (for example: "{example} amazon.in") and look at the search
RESULTS only. Decide from what the results show:
- live: true only if a result is an amazon.in product page for exactly this ASIN.
- title_matches: true if that listing is the same kind of product as the title given (brand/model may differ slightly).
- stars: the average star rating shown in the results for that listing (like 4.2), or null if not shown.
- reviews: number of ratings shown, or null.
- evidence: the result URL you relied on.
Never guess. If unsure, use live=false or stars=null. Ignore prices.
Reply with ONLY a JSON array, one object per product: {{"asin","live","title_matches","stars","reviews","evidence"}}.

Products:
{items}"""


def base_title(title):
    """Title without variant details (bracketed size/colour/design, sizes like 36 x 48): two variants of one product
    share it. Two such pages had identical titles on 2 Dec 2026 and check_site blocked the morning deploy."""
    t = re.sub(r"\([^)]*\)|\[[^\]]*\]", " ", str(title or "").lower())
    t = re.sub(r"\b\d+(\.\d+)?\s*(x|\*)\s*\d+(\.\d+)?\s*(inch|inches|in|cm|mm)?\b", " ", t)
    return re.sub(r"[^a-z0-9]+", " ", t).strip()


def log_path():
    return gs.DATA / "candidates" / "auto-review-log.json"


def order(queue, weights):
    def key(p):
        w = float(weights.get(CATEGORY_PAGE.get(p.get("category"), ""), 0) or 0)
        return (-w, -int(re.sub(r"\D", "", str(p.get("discovered_at", ""))) or 0))
    return sorted(queue, key=key)


def _claude(prompt, timeout=600):
    with tempfile.TemporaryDirectory() as td:
        r = subprocess.run([CLAUDE, "-p", prompt, *ISOLATION], cwd=td, capture_output=True, text=True, timeout=timeout)
    return r.returncode, (r.stdout or "") + (r.stderr or "")


def parse(text):
    m = re.search(r"\[\s*\{.*\}\s*\]", text, re.S)
    if not m:
        return []
    try:
        rows = json.loads(m.group(0))
    except ValueError:
        return []
    return [r for r in rows if isinstance(r, dict) and cr.ASIN_RE.match(str(r.get("asin", "")))]


def decide(p, r, attempts):
    """('approve', stars) | ('reject', reason) | ('retry', reason)."""
    if p.get("category") == "Electronics" and cr.AUDIO.search(str(p.get("title", ""))):
        return "reject", "audio: 0% commission risk"
    if not r:
        return ("reject", "not confirmed by search twice") if attempts >= 1 else ("retry", "no answer for this product")
    try:
        stars = float(r.get("stars")) if r.get("stars") is not None else None
    except (TypeError, ValueError):
        stars = None
    if r.get("live") is True and r.get("title_matches") is True and stars is not None:
        if stars >= cr.MIN_STARS:
            return "approve", stars
        return "reject", f"rating {stars} below {cr.MIN_STARS}"
    if r.get("live") is True and r.get("title_matches") is False:
        return "reject", "search listing is a different product"
    return ("reject", "not confirmed by search twice") if attempts >= 1 else ("retry", "not confirmed in search results")


def run(limit=15, batch=5, dry_run=False, agent=None, today=None):
    today = today or dt.date.today()
    agent = agent or _claude
    queue = gs.load_json(cr.queue_path(), [])
    log = gs.load_json(log_path(), {})
    try:
        import performance_learner as pl
        weights = pl.load().get("category_weight") or {}
    except Exception:  # noqa: BLE001
        weights = {}
    todo = order([p for p in queue if cr.ASIN_RE.match(str(p.get("asin", "")))], weights)[:limit]
    listed = gs.load_json(gs.DATA / "products.json", [])
    listed = {base_title(p.get("title")) for p in (listed.get("products", []) if isinstance(listed, dict) else listed)}
    result = {"approved": 0, "rejected": 0, "retry": 0, "checked": 0}
    for i in range(0, len(todo), batch):
        chunk = todo[i:i + batch]
        items = "\n".join(f"- ASIN {p['asin']}: {p.get('title', '')[:120]}" for p in chunk)
        try:
            code, out = agent(PROMPT.format(example=chunk[0]["asin"], items=items))
        except subprocess.TimeoutExpired:
            gs.log(NAME, "agent timed out; stopping this run")
            break
        rows = {r["asin"]: r for r in parse(out)}
        if not rows:
            gs.log(NAME, f"agent gave no usable answer (exit {code}): {out.strip()[:160]!r}")
        for p in chunk:
            a = p["asin"]
            entry = log.setdefault(a, {"attempts": 0})
            what, detail = decide(p, rows.get(a), entry["attempts"])
            if what == "approve" and base_title(p.get("title")) in listed:
                what, detail = "reject", "variant of a product already listed (same title without size/colour/design)"
            entry.update(last=str(today), outcome=what, detail=str(detail), evidence=(rows.get(a) or {}).get("evidence"))
            result["checked"] += 1
            if dry_run:
                gs.log(NAME, f"DRY RUN {a}: {what} ({detail})")
                continue
            if what == "approve":
                cr.take(a)
                listed.add(base_title(p.get("title")))
                cr.append(f"verified-auto-{today}.json", {**p, "_stars": detail, "_available": True, "store": "amazon",
                                                          "_verified_by": f"search-check agent (WebSearch only), {today}",
                                                          "verified_at": dt.datetime.now().isoformat(timespec="minutes"),
                                                          "_evidence": (rows.get(a) or {}).get("evidence")})
                result["approved"] += 1
            elif what == "reject":
                cr.take(a)
                cr.append(f"verified-auto-{today}-rejected.json", {**p, "reason": detail})
                result["rejected"] += 1
            else:
                entry["attempts"] += 1
                result["retry"] += 1
    if not dry_run:
        gs.save_json(log_path(), log)
    gs.log(NAME, f"{result} (queue left: {len(gs.load_json(cr.queue_path(), []))})")
    return result


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["run"])
    ap.add_argument("--limit", type=int, default=15)
    ap.add_argument("--batch", type=int, default=5)
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args(argv)
    if not CLAUDE:
        gs.log(NAME, "claude CLI not installed: skipped")
        return 0
    run(a.limit, a.batch, a.dry_run)
    return 0


if __name__ == "__main__":
    sys.exit(main())
