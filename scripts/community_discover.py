#!/usr/bin/env python3
"""Daily Reddit/Quora opportunity discovery for verified products (no posting here).

Sources:
  * Reddit official API (OAuth script app) when REDDIT_* credentials are configured: subreddit rules
    (/r/{sub}/about/rules, refreshed every 7 days into data/community/subreddit-rules.json) and
    in-subreddit search (past week, newest). Forbidden subreddits are skipped before searching.
  * Otherwise, and always for Quora: the isolated web-only Claude agent (WebSearch/WebFetch only,
    preflight-checked; see discover_trending.ISOLATION). Rules from that path stay "unverified".
New items land in data/community/items.json with status "discovered" (dedup by platform + discussion id/url),
plus a daily snapshot data/community/opportunities/<date>.json. Ranking: relevance 40, recency 20, rules 25,
buyer intent 15 (with a per-factor explanation). Commission is never a ranking factor.

Usage: python3 scripts/community_discover.py [--dry-run] [--no-agent] [--limit 20]
"""
import argparse
import datetime as dt
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gs_common as gs  # noqa: E402
import community_common as cc  # noqa: E402

TERMS = {
    "Shiva Paintings": ["shiva painting", "mahadev wall art", "pooja room decor"],
    "Deity Paintings": ["god painting", "pooja room decor", "spiritual wall art"],
    "Car Dashboard Idols": ["car dashboard idol", "car dashboard decor"],
    "Car Accessories": ["car accessories", "car organiser"],
    "Home Decor": ["wall decor", "living room decor", "home decor ideas"],
    "Gifts & Decor": ["housewarming gift", "gift ideas"],
    "Home & Kitchen": ["kitchen essentials", "kitchen organiser"],
    "Personal Care": ["trimmer", "grooming kit"],
    "Electronics": ["gadget recommendation", "smartwatch"],
    "Keychains": ["keychain gift"],
    "Devotional": ["pooja items", "puja room"],
    "Fashion": ["handbag", "fashion accessories"],
    "Beauty": ["skincare", "makeup kit"],
}
INTENT = re.compile(r"\b(which|what|best|recommend\w*|suggest\w*|buy|buying|worth|where|help me|looking for|ideas?|vs)\b|\?", re.I)
REDDIT_URL = re.compile(r"^https://(www\.|old\.)?reddit\.com/r/(\w+)/comments/([a-z0-9]+)(/[^?#\s]*)?", re.I)
QUORA_URL = re.compile(r"^https://(www\.)?quora\.com/(?!profile/|q/|topic/|search|answer/)[A-Za-z0-9][^?#\s]*$")
STOP = {"the", "and", "for", "with", "inch", "from", "your", "this", "that", "what", "which", "best", "are", "how"}
MIN_SCORE = 30


def verified_products(date=None):
    """Verified products, today's pool first (pool order), then the rest of products.json."""
    ok, _ = gs.eligible_products(gs.load_json(gs.DATA / "products.json", []))
    pool = gs.load_json(gs.DATA / "pool" / f"{date or cc.today()}.json", {})
    order = {i.get("key"): n for n, i in enumerate(pool.get("items", []))}
    return sorted(ok, key=lambda p: order.get(gs.product_key(p), 10 ** 6))


def terms_for(p):
    return TERMS.get(p.get("category"), [p.get("category", "").lower()])


def tokens(s):
    return {w.rstrip("s") for w in re.findall(r"[a-z]{3,}", (s or "").lower())} - STOP


def product_tokens(p):
    return tokens(" ".join(terms_for(p)) + " " + p.get("category", "") + " " + p.get("title", ""))


def match_products(text, products, hint=None, n=3):
    """Products ranked by token overlap with the discussion; an agent hint (if verified) is kept first."""
    t = tokens(text)
    scored = sorted(((len(t & product_tokens(p)), i, p) for i, p in enumerate(products)), key=lambda x: (-x[0], x[1]))
    out = [p for s, _, p in scored if s > 0][:n]
    hinted = [p for p in products if gs.product_key(p) == hint]
    if hinted:
        out = hinted + [p for p in out if p is not hinted[0]][: n - 1]
    return out


def score(o, product, status, ref=None):
    """(total 0-100, explanation). Relevance 40, recency 20, rules 25, buyer intent 15. Never commission."""
    ref = ref or cc.now()
    text = f"{o.get('title', '')} {o.get('excerpt', '')}"
    overlap = sorted(tokens(text) & product_tokens(product))
    rel = round(min(1.0, len(overlap) / 2) * 40, 1)
    age_h = cc.days_since(o.get("posted_at"), ref) * 24 if o.get("posted_at") else None
    rec = 6 if age_h is None else 20 if age_h < 24 else 14 if age_h < 72 else 8 if age_h < 168 else 2
    rules = {"owned": 25, "verified-allows": 25, "verified-silent": 12, "platform-policy": 12, "unverified": 6}.get(status, 0)
    intents = sorted({m.group(0).lower() for m in INTENT.finditer(o.get("title", ""))})
    intent = min(15, 5 * len(intents))
    expl = {"relevance": {"points": rel, "max": 40, "why": f"shared terms with {gs.product_key(product)}: {', '.join(overlap) or 'none'}"},
            "recency": {"points": rec, "max": 20, "why": f"posted {round(age_h)} h ago" if age_h is not None else "posting time unknown"},
            "rules": {"points": rules, "max": 25, "why": f"rules status {status}"},
            "intent": {"points": intent, "max": 15, "why": f"buyer-intent cues: {', '.join(intents) or 'none'}"},
            "commission": "not used for ranking"}
    return round(rel + rec + rules + intent, 1), expl


def from_reddit_api(products, client, max_requests=30):
    out, reqs = [], 0
    reg = cc.load_rules()
    for sub in cc.candidate_subreddits(reg)[:8]:
        e = reg["subreddits"].get(sub, {})
        if not e.get("fetched_at") or cc.days_since(e["fetched_at"]) > cc.RULES_MAX_AGE_DAYS:
            try:
                cc.record_rules(sub, client.rules(sub))
                reqs += 1
            except Exception as ex:
                gs.log(cc.NAME, f"rules for r/{sub} unavailable: {str(ex)[:120]}")
                continue
        if cc.rules_status(sub) == "verified-forbids":
            continue
        for term in list(dict.fromkeys(t for p in products[:10] for t in terms_for(p)))[:3]:
            if reqs >= max_requests:
                return out
            reqs += 1
            for post in client.search(sub, term, limit=8):
                if post.get("locked") or post.get("archived") or post.get("removed_by_category"):
                    continue
                out.append({"platform": "reddit", "url": "https://www.reddit.com" + post.get("permalink", ""),
                            "title": post.get("title", ""), "subreddit": sub, "excerpt": (post.get("selftext") or "")[:600],
                            "posted_at": dt.datetime.fromtimestamp(post.get("created_utc", 0)).isoformat(timespec="seconds"),
                            "source": "reddit-api"})
    return out


def agent_prompt(products, subs, limit):
    lines = [f"- {gs.product_key(p)} | {p.get('category')} | {p.get('title')[:80]} | search terms: {', '.join(terms_for(p))}"
             for p in products[:15]]
    return ((gs.ROOT / "agents" / "community-discovery.md").read_text()
            + f"\n\n## Today: {cc.today()}\n### Verified products (use ONLY these keys)\n" + "\n".join(lines)
            + "\n### Preferred subreddits (rules are checked separately)\n" + ", ".join(f"r/{s}" for s in subs[:15])
            + f"\n\nReturn at most {limit} opportunities in total.")


def parse_agent(text, product_keys, limit):
    m = re.search(r"BEGIN_JSON\s*(\[.*?\])\s*END_JSON", text or "", re.S)
    if not m:
        return [], "no JSON between BEGIN_JSON/END_JSON"
    try:
        raw = json.loads(m.group(1))
    except json.JSONDecodeError as e:
        return [], f"invalid JSON: {e}"
    out, seen = [], set()
    for o in raw if isinstance(raw, list) else []:
        url = str(o.get("url", "")).strip()
        pk = str(o.get("product_key", "")).strip()
        if pk not in product_keys or url in seen or not o.get("title"):
            continue
        rm, qm = REDDIT_URL.match(url), QUORA_URL.match(url)
        if rm:
            url = f"https://www.reddit.com/r/{rm.group(2)}/comments/{rm.group(3).lower()}/"
            item = {"platform": "reddit", "subreddit": rm.group(2).lower()}
        elif qm:
            item = {"platform": "quora", "subreddit": ""}
        else:
            continue
        seen.add(url)
        item.update({"url": url, "title": str(o["title"])[:200], "product_key": pk, "excerpt": str(o.get("excerpt") or "")[:600],
                     "posted_at": str(o.get("posted_at") or "")[:19], "source": "web-agent"})
        out.append(item)
        if len(out) >= limit:
            break
    return out, None


def to_items(raw, products, ref=None):
    """Raw opportunities -> scored, rules-checked items (forbidden and weak ones dropped)."""
    reg = cc.load_rules()
    out = []
    for o in raw:
        status = "platform-policy" if o["platform"] == "quora" else cc.rules_status(o.get("subreddit"), reg)
        if status == "verified-forbids":
            continue
        matched = match_products(f"{o.get('title', '')} {o.get('excerpt', '')}", products, o.get("product_key"))
        if not matched:
            continue
        total, expl = score(o, matched[0], status, ref)
        if total < MIN_SCORE:
            continue
        it = cc.new_item(o["platform"], o["url"], o.get("title", ""), kind="answer" if o["platform"] == "quora" else "comment",
                         community=o.get("subreddit") or "", excerpt=o.get("excerpt", ""), source=o.get("source", ""))
        expl["rules"]["why"] += f" ({cc.explain_rules(reg['subreddits'].get(o.get('subreddit') or ''))})" if o["platform"] == "reddit" \
            else " (Quora policy: helpful answers allowed, disclose affiliations, no affiliate links)"
        it.update(product_asins=[gs.product_key(p) for p in matched], score=total, score_explanation=expl,
                  rules_status=status, publish_path=cc.publish_path(o["platform"], status), posted_at=o.get("posted_at", ""))
        out.append(it)
    out.sort(key=lambda x: -x["score"])
    return out


def run_forums(a, production, forum_agent):
    """Weekly deal-community discovery (forums, public FB groups, Discord) — community_forums.py.
    Only in real runs: never with --dry-run/--no-agent, and in tests only when a forum_agent is injected."""
    if a.dry_run or a.no_agent or not (production or forum_agent):
        return None
    try:
        import community_forums
        return community_forums.cmd_discover(agent=forum_agent)
    except Exception as e:
        return f"forums: {str(e)[:160]}"


def main(argv=None, agent=None, reddit_factory=cc.Reddit, forum_agent=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--no-agent", action="store_true")
    ap.add_argument("--limit", type=int, default=20)
    a = ap.parse_args(argv)
    production = agent is None
    if not cc.load_rules()["subreddits"]:
        gs.log(cc.NAME, f"seeded rules registry with {cc.seed_from_research()} subreddits from research (unverified)")
    products = verified_products()
    if not products:
        gs.log(cc.NAME, "no verified products; nothing to discover")
        return 0
    raw, notes = [], []
    status, missing = cc.reddit_status()
    if status == gs.CONFIGURED:
        try:
            raw += from_reddit_api(products, reddit_factory())
        except Exception as e:
            notes.append(f"reddit api: {str(e)[:160]}")
    else:
        notes.append(f"reddit api NOT_CONFIGURED (missing {', '.join(missing)}); web agent used for Reddit threads")
    if a.no_agent:
        notes.append("agent skipped (--no-agent: no Claude login in this run)")
    else:
        if agent is None:
            import discover_trending as dtg
            agent = dtg.run_agent  # isolated: WebSearch/WebFetch only, preflight-checked
        try:
            said = agent(agent_prompt(products, cc.candidate_subreddits(), a.limit))
            found, err = parse_agent(said, {gs.product_key(p) for p in products}, a.limit)
            raw += found
            if err or not found:   # keep what the agent said so an empty day can be diagnosed from the report
                import discover_trending as _dtg
                notes.append(f"agent: {err or 'no threads returned'}; agent said: {_dtg.snippet(said)}")
        except Exception as e:
            notes.append(f"agent: {str(e)[:160]}")
    found = to_items(raw, products)[: a.limit]
    items = cc.load_items()
    if a.dry_run:
        fresh = [i for i in found if i["id"] not in items]
        gs.log(cc.NAME, f"DRY RUN discover: {len(fresh)} new of {len(found)} opportunities; notes: {notes}")
        return 0
    added = cc.add_items(items, found)
    cc.save_items(items)
    by_platform = {p: sum(1 for i in added if i["platform"] == p) for p in ("reddit", "quora")}
    gs.save_json(cc.DIR / "opportunities" / f"{cc.today()}.json",
                 {"date": str(cc.today()), "generated_at": cc.stamp(), "notes": notes, "ids": [i["id"] for i in found]})
    gs.log(cc.NAME, f"discovered {len(added)} new opportunities {by_platform} ({len(found) - len(added)} already known)"
           + (f"; notes: {notes}" if notes else ""))
    forums = run_forums(a, production, forum_agent)
    if forums:
        gs.log(cc.NAME, forums)
    return 0


if __name__ == "__main__":
    sys.exit(main())
