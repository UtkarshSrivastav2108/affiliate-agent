#!/usr/bin/env python3
"""Deal community discovery beyond Reddit/Quora: Indian deal forums, public Facebook groups, product-specific
communities, public Discord servers. Nothing is ever posted, joined or messaged from here.

Registry  data/community/communities.json   {"updated_at", "communities": {id: entry}}
Drafts    data/community/forum-drafts.json  {draft_id: {...}}  -> shown in the daily community report as
          "Manual publishing required" (no forum or group publishing is automated; logged-in browser automation is
          out of scope, and Meta removed the Facebook Groups API / publish_to_groups permission in April 2024).

Discovery: the isolated web-only agent (discover_trending.run_agent: WebSearch/WebFetch only, preflight-checked),
weekly (Mondays, or when the registry is older than 7 days). Telegram channels found here are not stored: they
belong to the telegram-growth registry (data/telegram-growth/channels.json) and are only counted.

Status per community: discovered | needs_review | posting_allowed_manual | not_allowed
  posting_allowed_manual needs the community's OWN quoted rules (rules_url + rules_quote) that explicitly allow deal
  submissions / promotional posts, and no forbidding rule in the quote. Anything unclear stays needs_review.

Drafts: only for posting_allowed_manual communities, verified products only, our wording (no prices, discounts,
ratings, stock claims). If a community requires a price/MRP/discount and we have no authorized verified price ->
skipped "needs verified price — skip". Disclosure always included.

Usage: python3 scripts/community_forums.py discover [--force] [--dry-run] | drafts [--dry-run] | list
"""
import argparse
import datetime as dt
import json
import re
import sys
import urllib.parse
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gs_common as gs  # noqa: E402
import community_common as cc  # noqa: E402

STATUSES = ("discovered", "needs_review", "posting_allowed_manual", "not_allowed")
PLATFORMS = ("forum", "facebook-group", "discord", "telegram", "other")
LINK_POLICIES = ("affiliate_allowed", "allows_links", "no_links", "unknown")
METHODS = ("deal_form", "thread", "comment", "admin_approved", "unknown")
STALE_DAYS = 7
DRAFTS_PER_COMMUNITY_WEEK = 1
PRODUCT_COOLDOWN_DAYS = 30
PRICE_FIELDS = re.compile(r"\b(price|mrp|discount|deal price|offer price|% ?off)\b", re.I)
ALLOW_DEALS = re.compile(r"(post|share|submit|add)\w*\W+(\w+\W+){0,5}?(deals?|offers?|promotions?|promotional posts?|"
                         r"product links?|affiliate links?)\W+(\w+\W+){0,6}?(allowed|permitted|welcome|encouraged|can|may)\b"
                         r"|(deals?|offers?|promotional posts?|affiliate links?|product links?)\W+(\w+\W+){0,4}?"
                         r"(are |is )?(allowed|permitted|welcome|encouraged)\b"
                         r"|(you can|you may|members can|anyone can|feel free to)\W+(\w+\W+){0,4}?(post|share|submit)\w*\W+"
                         r"(\w+\W+){0,3}?(deals?|offers?|links?)", re.I)
INDIA = re.compile(r"\b(india\w*|desi|amazon\.in|flipkart|meesho|myntra|₹|inr|rupee)\b", re.I)
DEALS = re.compile(r"\b(deals?|offers?|loot|coupons?|discounts?|shopping|bargains?|sale)\b", re.I)
CATEGORY_WORDS = {
    "Shiva Paintings": "pooja|puja|devotional|spiritual|shiva|mahadev|temple|mandir",
    "Deity Paintings": "pooja|puja|devotional|spiritual|god|deity",
    "Devotional": "pooja|puja|devotional|spiritual|diya|incense|agarbatti",
    "Car Dashboard Idols": "car|auto|dashboard",
    "Home Decor": "decor|interior|home|living room|wall art|diwali decor",
    "Gifts & Decor": "gift|decor|housewarming",
    "Home & Kitchen": "kitchen|cooking|home appliance|cookware|storage",
    "Electronics": "gadget|tech|electronics|smartwatch|audio",
    "Personal Care": "grooming|trimmer|personal care",
    "Fashion": "fashion|accessor|style",
    "Beauty": "beauty|skincare|makeup",
    "Keychains": "gift|keychain",
}
META_GROUPS_NOTE = ("Facebook groups are never automated: Meta deprecated the Facebook Groups API in Graph API v19.0 and "
                    "removed group permissions including publish_to_groups in April 2024 (Meta developer community threads "
                    "584177870580474 and 2076398286093257). Post by hand, only where the group's rules allow it.")


def registry_path():
    return gs.DATA / "community" / "communities.json"


def drafts_path():
    return gs.DATA / "community" / "forum-drafts.json"


def load_registry():
    reg = gs.load_json(registry_path(), {})
    reg.setdefault("communities", {})
    return reg


def save_registry(reg):
    gs.save_json(registry_path(), reg)


def load_drafts():
    return gs.load_json(drafts_path(), {})


def save_drafts(d):
    gs.save_json(drafts_path(), d)


# ------------------------------------------------------------------ normalisation / dedupe

def norm_url(url):
    u = urllib.parse.urlparse(str(url or "").strip())
    host = u.netloc.lower().removeprefix("www.").removeprefix("m.")
    return f"{host}{u.path.rstrip('/').lower()}" if host else ""


def platform_for(url, given=""):
    host = urllib.parse.urlparse(url).netloc.lower()
    if "reddit.com" in host or "quora.com" in host:
        return "excluded"
    if host.endswith("facebook.com") and "/groups/" in url:
        return "facebook-group"
    if host in ("t.me", "telegram.me") or host.endswith(".t.me"):
        return "telegram"
    if "discord.gg" in host or "discord.com" in host:
        return "discord"
    return given if given in PLATFORMS else "forum"


def community_id(url):
    return "c-" + re.sub(r"[^a-z0-9]+", "-", norm_url(url)).strip("-")[:70]


def relevance(entry):
    """(score 0-100, reasons). Deals/shopping focus, India, category overlap, public size. Never commission."""
    text = f"{entry.get('name', '')} {entry.get('topic', '')}"
    score, reasons = 0, []
    if DEALS.search(text):
        score += 35
        reasons.append("deals/shopping community")
    if INDIA.search(text) or ".in/" in entry.get("url", "") + "/":
        score += 20
        reasons.append("India focus")
    cats = [c for c, words in CATEGORY_WORDS.items() if re.search(rf"\b({words})", text, re.I)]
    if cats:
        score += min(35, 12 * len(cats))
        reasons.append("matches our categories: " + ", ".join(cats[:4]))
    m = entry.get("members")
    if isinstance(m, int) and m > 0:
        score += 10 if m >= 10000 else 5
        reasons.append(f"public member count {m:,} ({entry.get('members_source') or 'source not given'})")
    return min(100, score), reasons or ["no clear match"]


NEGATION = re.compile(r"\b(not|no|never|don'?t|do not|isn'?t|aren'?t|prohibited|banned|forbidden|without permission)\b", re.I)


def rule_sentences(quote):
    """(allow_sentences, forbid_sentences): an allow sentence must not contain a negation."""
    sents = [s.strip() for s in re.split(r"(?<=[.!?;])\s+|\n+", quote or "") if s.strip()]
    allow = [s for s in sents if ALLOW_DEALS.search(s) and not NEGATION.search(s)]
    topic = re.compile(r"self[- ]?promo|promot|advertis|affiliate|referral|\blinks?\b|\burls?\b|selling", re.I)
    forbid = [s for s in sents if (cc.FORBID_PROMO.search(s) or cc.FORBID_LINKS.search(s)) and topic.search(s)]
    return allow, forbid  # a bare "no spam" says nothing about deal posts -> doesn't count as forbidding


def classify(entry):
    """(status, reason) from the community's own quoted rules only. Conservative: mixed or unclear -> needs_review."""
    quote, url = (entry.get("rules_quote") or "").strip(), (entry.get("rules_url") or "").strip()
    if not quote or not url:
        return "needs_review", "no public rules quoted yet"
    allow, forbid = rule_sentences(quote)
    if forbid and not allow:
        return "not_allowed", "rules forbid promotion/affiliate posts or links"
    if entry.get("deal_submissions") == "not_allowed":
        return "not_allowed", "rules do not accept deal submissions"
    if entry.get("link_policy") == "no_links":
        return "not_allowed", "rules forbid links"
    if forbid and allow:
        return "needs_review", "rules both allow and restrict promotion; read them before posting"
    if entry.get("deal_submissions") == "allowed" and allow:
        return "posting_allowed_manual", "rules explicitly allow deal/promotional submissions (quoted)"
    return "needs_review", "rules quoted but don't clearly allow deal submissions"


def parse_agent_output(text, known=None, limit=40):
    """Validate the agent JSON -> (communities, telegram_refs, error). Reddit/Quora dropped, dedup by URL/name."""
    m = re.search(r"BEGIN_JSON\s*(\[.*?\])\s*END_JSON", text or "", re.S)
    if not m:
        return [], [], "no JSON between BEGIN_JSON/END_JSON"
    try:
        raw = json.loads(m.group(1))
    except json.JSONDecodeError as e:
        return [], [], f"invalid JSON: {e}"
    known = set(known or ())
    out, tg, seen = [], [], set()
    for o in raw if isinstance(raw, list) else []:
        if not isinstance(o, dict):
            continue
        url = str(o.get("url", "")).strip()
        if not url.startswith(("https://", "http://")) or not o.get("name"):
            continue
        plat = platform_for(url, str(o.get("platform", "")))
        key = norm_url(url)
        name_key = (plat, re.sub(r"\W+", " ", str(o["name"]).lower()).strip())
        if plat == "excluded" or key in seen or name_key in seen or key in known:
            continue
        seen.update({key, name_key})
        if plat == "telegram":
            tg.append(url)
            continue
        members = o.get("members")
        members = int(members) if isinstance(members, (int, float)) and members > 0 and o.get("members_source") else None
        rf = o.get("required_fields") if isinstance(o.get("required_fields"), list) else []
        entry = {
            "id": community_id(url), "name": str(o["name"])[:120], "url": url, "platform": plat,
            "topic": str(o.get("topic", ""))[:240],
            "members": members, "members_source": str(o.get("members_source") or "")[:300] if members else "",
            "members_seen_at": cc.today().isoformat() if members else "",
            "rules_url": str(o.get("rules_url") or "")[:300], "rules_quote": str(o.get("rules_quote") or "")[:1200],
            "link_policy": o.get("link_policy") if o.get("link_policy") in LINK_POLICIES else "unknown",
            "deal_submissions": o.get("deal_submissions") if o.get("deal_submissions") in ("allowed", "not_allowed") else "unknown",
            "submission_method": o.get("submission_method") if o.get("submission_method") in METHODS else "unknown",
            "required_fields": [str(f)[:40] for f in rf][:8],
            "format_notes": str(o.get("format_notes") or "")[:500],
            "account_requirements": str(o.get("account_requirements") or "")[:200],
            "official_api": str(o.get("official_api") or "")[:300],
        }
        out.append(entry)
        if len(out) >= limit:
            break
    return out, tg, None


def upsert(reg, entries, actor="auto"):
    """Add new communities / refresh rules of known ones. Owner overrides ("override_status") always win."""
    added = updated = 0
    now = cc.stamp()
    by_url = {norm_url(e["url"]): cid for cid, e in reg["communities"].items()}
    for e in entries:
        cid = by_url.get(norm_url(e["url"]), e["id"])
        score, reasons = relevance(e)
        status, why = classify(e)
        cur = reg["communities"].get(cid)
        if cur is None:
            e.update(relevance=score, relevance_reasons=reasons, status=status, status_reason=why, discovered_at=now,
                     updated_at=now, history=[{"at": now, "from": None, "to": status, "actor": actor, "note": why}])
            reg["communities"][cid] = e
            added += 1
            continue
        keep = {k: cur[k] for k in ("discovered_at", "history", "override_status", "override_note") if k in cur}
        prev = cur.get("status")
        cur.update(e)
        cur.update(keep, relevance=score, relevance_reasons=reasons, updated_at=now)
        if cur.get("override_status") in STATUSES:
            status, why = cur["override_status"], f"owner override: {cur.get('override_note', '')}".strip()
        if status != prev:
            cur["history"].append({"at": now, "from": prev, "to": status, "actor": actor, "note": why})
        cur.update(status=status, status_reason=why)
        updated += 1
    reg["updated_at"] = now
    return added, updated


def due(reg, ref=None):
    """Weekly cadence: Mondays, or when the registry is missing/older than STALE_DAYS."""
    ref = ref or cc.now()
    last = reg.get("updated_at")
    return not last or ref.weekday() == 0 and cc.days_since(last, ref) >= 1 or cc.days_since(last, ref) > STALE_DAYS


# ------------------------------------------------------------------ discovery

def agent_prompt(products, known_urls):
    cats = sorted({p.get("category") for p in products if p.get("category")})
    return ((gs.ROOT / "agents" / "community-forums-discovery.md").read_text()
            + f"\n\n## Today: {cc.today()}\n### Our product categories (verified catalog)\n" + ", ".join(cats)
            + "\n### Already known (skip these URLs)\n" + "\n".join(sorted(known_urls)[:80]) + "\n")


def cmd_discover(force=False, dry_run=False, agent=None):
    reg = load_registry()
    if not force and not due(reg):
        return f"forums: discovery not due (registry updated {reg.get('updated_at', '')[:10]}, weekly cadence)"
    import community_discover as disc
    products = disc.verified_products()
    if agent is None:
        import discover_trending as dtg
        agent = dtg.run_agent  # isolated: WebSearch/WebFetch only, preflight-checked
    known = {norm_url(e["url"]) for e in reg["communities"].values()}
    text = agent(agent_prompt(products, {e["url"] for e in reg["communities"].values()}))
    found, tg, err = parse_agent_output(text, known)
    if err:
        return f"forums: agent returned nothing usable ({err})"
    if dry_run:
        return f"forums DRY RUN: {len(found)} new communities, {len(tg)} Telegram links (telegram-growth registry)"
    added, updated = upsert(reg, found)
    reg["telegram_refs"] = sorted(set(reg.get("telegram_refs", [])) | set(tg))
    save_registry(reg)
    by = {}
    for e in reg["communities"].values():
        by[e["status"]] = by.get(e["status"], 0) + 1
    return f"forums: {added} new, {updated} refreshed; registry {len(reg['communities'])} {by}; {len(tg)} Telegram links noted"


# ------------------------------------------------------------------ drafts (manual posting only)

def has_verified_price(p):
    ok, _ = gs.eligible_products([p], need_price=True)
    return bool(ok)


def topic_products(entry, products, n=3):
    text = f"{entry.get('name', '')} {entry.get('topic', '')}"
    cats = [c for c, words in CATEGORY_WORDS.items() if re.search(rf"\b({words})", text, re.I)]
    picked = [p for p in products if p.get("category") in cats] if cats else (products if DEALS.search(text) else [])
    return picked[:n * 4]


def draft_link(entry, p):
    if entry.get("link_policy") == "no_links":
        return ""
    if entry.get("link_policy") == "affiliate_allowed":
        link = gs.affiliate_link(p, "community")
        if link:
            return link
    slug = re.sub(r"[^a-z0-9]+", "_", norm_url(entry["url"]).split("/")[0]).strip("_")[:30] or "forum"
    return cc.product_page_url(p, f"forum_{slug}", "deal_post", entry["id"])


def compose_submission(entry, p):
    title = p["title"] if len(p["title"]) <= 90 else p["title"][:90].rsplit(" ", 1)[0]
    blurb = (p.get("blurb") or "").strip()
    suits = cc.SUITS.get(p.get("category"), "useful if it matches what you need")
    link = draft_link(entry, p)
    body = (f"{title}\n\n{blurb + ' ' if blurb else ''}It is {suits}. Price and delivery are shown on the store page "
            f"and change often, so please check before buying.")
    if link:
        body += f"\n{link}"
    body += "\n\n" + (cc.DISCLOSURE_LINK if link else cc.DISCLOSURE)
    return title, body, link


def validate_submission(body, link):
    if cc.CLAIM_RE.search(body):
        return False, "contains a price/discount/rating/stock claim"
    if "Disclosure:" not in body:
        return False, "disclosure missing"
    if len(cc.links_in(body)) > 1:
        return False, "more than one link"
    if link and not (cc.is_site_url(link) or cc.is_tagged_affiliate(link)):
        return False, "link is not ours"
    return True, ""


def needs_price(entry):
    return any(PRICE_FIELDS.search(f) for f in entry.get("required_fields", [])) or bool(PRICE_FIELDS.search(entry.get("format_notes", "")))


def cmd_drafts(dry_run=False, ref=None):
    ref = ref or cc.now()
    import community_discover as disc
    products = disc.verified_products()
    reg, drafts = load_registry(), load_drafts()
    allowed = sorted((e for e in reg["communities"].values() if e.get("status") == "posting_allowed_manual"),
                     key=lambda e: -(e.get("relevance") or 0))
    made, skipped = [], []
    for e in allowed:
        recent = [d for d in drafts.values() if d["community_id"] == e["id"] and cc.days_since(d["created_at"], ref) < 7]
        if len(recent) >= DRAFTS_PER_COMMUNITY_WEEK:
            continue
        used = {d["product_key"] for d in drafts.values() if d["community_id"] == e["id"]
                and cc.days_since(d["created_at"], ref) < PRODUCT_COOLDOWN_DAYS}
        cands = [p for p in topic_products(e, products) if gs.product_key(p) not in used]
        if not cands:
            continue
        p = cands[0]
        did = f"f-{e['id'][2:30]}-{gs.product_key(p)}-{ref.date().isoformat()}"
        if needs_price(e) and not has_verified_price(p):
            d = {"id": did, "community_id": e["id"], "product_key": gs.product_key(p), "status": "skipped",
                 "reason": "needs verified price — skip", "created_at": cc.stamp()}
            skipped.append(d)
        else:
            title, body, link = compose_submission(e, p)
            ok, why = validate_submission(body, link)
            d = {"id": did, "community_id": e["id"], "community": e["name"], "platform": e["platform"], "url": e["url"],
                 "product_key": gs.product_key(p), "title": title, "body": body, "link": link,
                 "submission_method": e.get("submission_method"), "format_notes": e.get("format_notes", ""),
                 "status": "ready" if ok else "skipped", "reason": why, "created_at": cc.stamp()}
            (made if ok else skipped).append(d)
        if not dry_run:
            drafts[did] = d
    if not dry_run:
        save_drafts(drafts)
    return made, skipped


# ------------------------------------------------------------------ report section

def report_section(date=None):
    """Markdown lines for the daily community report (manual publishing only)."""
    date = str(date or cc.today())
    reg, drafts = load_registry(), load_drafts()
    comms = reg["communities"]
    by = {s: [e for e in comms.values() if e.get("status") == s] for s in STATUSES}
    ready = [d for d in drafts.values() if d.get("status") == "ready"]
    ready.sort(key=lambda d: d["created_at"], reverse=True)
    out = ["## Deal communities beyond Reddit/Quora (manual publishing only)", "",
           f"Registry: {len(comms)} communities (posting allowed by rules, manual: {len(by['posting_allowed_manual'])}; "
           f"needs review: {len(by['needs_review']) + len(by['discovered'])}; not allowed: {len(by['not_allowed'])}). "
           f"Last discovery: {reg.get('updated_at', 'never')[:10]} (weekly). Telegram channels go to the telegram-growth registry"
           + (f" ({len(reg.get('telegram_refs', []))} noted)." if reg.get("telegram_refs") else "."), "",
           META_GROUPS_NOTE, "",
           "| Relevance | Platform | Community | Status | Rules | Links |", "|---|---|---|---|---|---|"]
    top = sorted(comms.values(), key=lambda e: -(e.get("relevance") or 0))[:10]
    out += [f"| {e.get('relevance')} | {e['platform']} | [{e['name'][:50]}]({e['url']}) | {e['status']} | "
            f"{('[rules](' + e['rules_url'] + ')') if e.get('rules_url') else 'not found'} | {e.get('link_policy')} |" for e in top] \
        or ["| - | - | none yet | - | - | - |"]
    out += ["", f"### Ready deal submissions ({len(ready)}), post by hand", ""]
    for d in ready[:5]:
        out += [f"**{d['community']}** ({d['platform']}, {d.get('submission_method')}) — {d['url']}  ·  id `{d['id']}`",
                (f"Format: {d['format_notes']}" if d.get("format_notes") else ""), "",
                "```text\n" + f"{d['title']}\n\n{d['body']}".replace("```", "'''") + "\n```", ""]
    if not ready:
        out += ["- none (submissions are drafted only where a community's own rules allow deal posts)", ""]
    sk = [d for d in drafts.values() if d.get("status") == "skipped" and str(d.get("created_at", ""))[:10] == date]
    if sk:
        out += ["Skipped today: " + "; ".join(f"{d['community_id']} ({d['reason']})" for d in sk[:6]), ""]
    return out


def main(argv=None, agent=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["discover", "drafts", "list"])
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args(argv)
    if a.cmd == "discover":
        gs.log(cc.NAME, cmd_discover(a.force, a.dry_run, agent))
    elif a.cmd == "drafts":
        made, skipped = cmd_drafts(a.dry_run)
        gs.log(cc.NAME, f"forums{' DRY RUN' if a.dry_run else ''}: {len(made)} ready submissions, {len(skipped)} skipped")
    else:
        for e in sorted(load_registry()["communities"].values(), key=lambda e: -(e.get("relevance") or 0)):
            print(f"{e.get('relevance'):>3}  {e['status']:<24} {e['platform']:<15} {e['name'][:50]}  {e['url']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
