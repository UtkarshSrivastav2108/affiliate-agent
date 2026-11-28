#!/usr/bin/env python3
"""Micro-influencer discovery: public business info only, scored, with outreach drafts. Never sends anything.

The research runs through the same isolated web-only agent as trending discovery (discover_trending:
--tools WebSearch,WebFetch, preflight check, credential-free env, empty temp dir). It returns JSON; this
script validates it, drops anything without a public profile URL, dedupes against the registry, scores each
creator, and writes:
  data/influencers/registry.json   {key: creator + score + status + history}
  data/influencers/drafts/<key>.md personalised, honest partnership note for the OWNER to send
Statuses: discovered -> qualified | not_relevant -> contacted -> responded -> partner | declined.
No automated messages; contacting stays with the owner (or later the capped SMTP outreach of
telegram_growth — hook documented in docs/growth/README.md). No money is offered or spent.

Switch: ENABLE_INFLUENCER_DISCOVERY=1 (default 0) for the agent run. --from-file JSON for offline runs.
Usage: python3 scripts/influencer_discovery.py [--from-file f.json] [--limit 25]
       python3 scripts/influencer_discovery.py set-status <key> <status> [note]
"""
import argparse
import datetime as dt
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gs_common as gs  # noqa: E402

NAME = "influencers"
def reg_path():
    return gs.DATA / "influencers" / "registry.json"


STATUSES = {"discovered", "qualified", "not_relevant", "contacted", "responded", "partner", "declined"}
NICHES = {"amazon finds": ["Home & Kitchen", "Electronics", "Home Decor"], "home decor": ["Home Decor", "Gifts & Decor"],
          "kitchen": ["Home & Kitchen"], "gadgets": ["Electronics"], "budget shopping": ["Home & Kitchen", "Electronics"],
          "fashion accessories": ["Fashion"], "pooja": ["Shiva Paintings", "Deity Paintings", "Devotional", "Car Dashboard Idols"],
          "devotional": ["Shiva Paintings", "Deity Paintings", "Devotional", "Keychains"]}
URL_RE = re.compile(r"^https://[^\s]+$")


def key_for(c):
    return f"{c.get('platform', '?')}:{str(c.get('handle') or c.get('profile_url')).lower().lstrip('@')}"


def parse(text, limit=25):
    m = re.search(r"BEGIN_JSON\s*(\[.*?\])\s*END_JSON", text or "", re.S)
    if not m:
        return [], "no JSON in agent output"
    try:
        raw = json.loads(m.group(1))
    except json.JSONDecodeError as e:
        return [], f"invalid JSON: {e}"
    out, seen = [], set()
    for c in raw if isinstance(raw, list) else []:
        if not isinstance(c, dict) or not URL_RE.match(str(c.get("profile_url", ""))) or not c.get("niches"):
            continue
        k = key_for(c)
        if k in seen:
            continue
        seen.add(k)
        f = c.get("followers") if isinstance(c.get("followers"), dict) else {}
        if not (isinstance(f.get("count"), int) and URL_RE.match(str(f.get("source_url", "")))):
            f = None  # no public, sourced count -> unknown (never estimated)
        bc = c.get("business_contact") if isinstance(c.get("business_contact"), dict) else None
        if bc and not URL_RE.match(str(bc.get("source_url", ""))):
            bc = None  # contact only when its public source is given
        out.append({"key": k, "name": str(c.get("name", ""))[:80], "handle": c.get("handle"), "platform": c.get("platform"),
                    "profile_url": c["profile_url"], "niches": [str(n).lower() for n in c["niches"]][:6],
                    "language": c.get("language"), "region": c.get("city_or_region"), "followers": f,
                    "business_contact": bc, "content_signals": [str(s)[:120] for s in c.get("content_signals", [])][:5],
                    "evidence_urls": [u for u in c.get("evidence_urls", []) if URL_RE.match(str(u))][:5]})
        if len(out) >= limit:
            break
    return out, None


def score(c, catalog_categories):
    """0–100 with per-factor parts; unknown data scores 0 for that factor (never assumed)."""
    cats = {cat for n in c["niches"] for k, v in NICHES.items() if k in n for cat in v}
    relevance = min(40, 15 * len(cats & set(catalog_categories)))
    f = (c.get("followers") or {}).get("count")
    audience = 0 if f is None else (25 if 2_000 <= f <= 100_000 else 10 if f < 250_000 else 0)
    if c.get("language") in ("hi", "hinglish", "en") or (c.get("region") or ""):
        audience = audience + 5 if f is not None else audience
    quality = min(20, 5 * len(c.get("content_signals", [])))
    engagement = 0  # only from a public, sourced figure; the agent is told not to estimate
    parts = {"relevance": relevance, "audience": min(30, audience), "content": quality, "engagement": engagement}
    return sum(parts.values()), parts, sorted(cats)


def draft(c, cats):
    first = (c.get("name") or c.get("handle") or "there").split()[0]
    niche = ", ".join(c["niches"][:2])
    return (f"Hi {first},\n\nI run Going Social Deals (https://goingsocial-deals.netlify.app, Telegram t.me/goingsocial), "
            f"a small Indian site that lists well-rated Amazon finds. I liked your {niche} content on {c.get('platform')} "
            f"({c['profile_url']}).\n\nWould you be open to a simple collaboration? For example, we feature your posts "
            f"to our audience, and if you share products you genuinely like from our list ({', '.join(cats[:3]) or 'home and kitchen'}), "
            "we can share what we learn about what our readers click. We are a new site, so I'd rather be upfront: "
            "we can't offer paid fees right now.\n\nIf that sounds interesting, just reply here. Thanks!\n"
            "— Going Social Deals\n\n(No reply needed if it's not a fit; we won't follow up more than once.)")


def update_registry(found, today=None):
    today = today or dt.datetime.now().isoformat(timespec="minutes")
    reg = gs.load_json(reg_path(), {})
    catalog = {p.get("category") for p in gs.load_json(gs.DATA / "products.json", [])}
    new = 0
    for c in found:
        total, parts, cats = score(c, catalog)
        if c["key"] in reg:
            reg[c["key"]].update({k: v for k, v in c.items() if v})  # refresh public data, keep status/history
            reg[c["key"]]["score"], reg[c["key"]]["score_parts"] = total, parts
            continue
        status = "qualified" if total >= 40 else "discovered" if total >= 20 else "not_relevant"
        reg[c["key"]] = {**c, "score": total, "score_parts": parts, "matched_categories": cats, "status": status,
                         "history": [{"at": today, "from": None, "to": status, "actor": "auto"}]}
        if status == "qualified":
            d = gs.DATA / "influencers" / "drafts" / (re.sub(r"[^a-z0-9]+", "-", c["key"]) + ".md")
            d.parent.mkdir(parents=True, exist_ok=True)
            d.write_text(draft(c, cats) + "\n")
        new += 1
    gs.save_json(reg_path(), reg)
    return new, reg


def set_status(key, status, note=""):
    if status not in STATUSES:
        raise SystemExit(f"status must be one of {sorted(STATUSES)}")
    reg = gs.load_json(reg_path(), {})
    if key not in reg:
        raise SystemExit(f"unknown creator {key}")
    old = reg[key]["status"]
    reg[key]["status"] = status
    reg[key].setdefault("history", []).append({"at": dt.datetime.now().isoformat(timespec="minutes"), "from": old,
                                               "to": status, "actor": "cli", "note": note})
    gs.save_json(reg_path(), reg)


def main(argv=None, agent=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv[:1] == ["set-status"]:
        set_status(argv[1], argv[2], " ".join(argv[3:]))
        return 0
    ap = argparse.ArgumentParser()
    ap.add_argument("--from-file")
    ap.add_argument("--limit", type=int, default=25)
    a = ap.parse_args(argv)
    if a.from_file:
        text = "BEGIN_JSON " + Path(a.from_file).read_text() + " END_JSON"
    else:
        if agent is None and gs.env("ENABLE_INFLUENCER_DISCOVERY") != "1":
            gs.log(NAME, "skipped (ENABLE_INFLUENCER_DISCOVERY is off)")
            return 0
        import discover_trending as dtg
        run = agent or dtg.run_agent
        known = ", ".join(sorted(gs.load_json(reg_path(), {}))[:200])
        prompt = (gs.ROOT / "agents" / "influencer-discovery.md").read_text() + f"\n\nAlready known (skip): {known or 'none'}\n"
        with gs.FileLock("influencers"):
            text = run(prompt)
    found, err = parse(text, a.limit)
    if err:
        gs.log(NAME, f"nothing usable: {err}")
        return 1
    new, reg = update_registry(found)
    q = sum(1 for v in reg.values() if v["status"] == "qualified")
    gs.log(NAME, f"{len(found)} creators parsed, {new} new; {q} qualified with drafts in data/influencers/drafts (owner sends)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
