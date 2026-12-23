#!/usr/bin/env python3
"""Turn discovered community items into checked drafts (nothing is posted here).

  * Own subreddit (data/community/owned-subreddits.json): one template post per verified product, built only
    from verified fields (title, blurb, our category page). No affiliate link, disclosure included.
  * Third-party Reddit threads and Quora questions (status "discovered"): written by the isolated web-only agent
    (agents/community-drafts.md), then validated in Python (cc.validate_draft): no affiliate/retailer links, at
    most one Going Social link and only where allowed, no price/discount/rating/stock claims, disclosure added
    when a product or the site is mentioned, near-duplicates rejected, answer-only communities never mention
    products. Subreddits whose rules forbid promotion never reach the agent.
Quality gates (all automatic): relevance >= cc.RELEVANCE_MIN, sensitive-topic filter (self-harm/medical/legal/
financial distress -> skipped; religious practice -> answer-only), answer-first structure, length bounds, links
only where allowed, disclosure, near-duplicate check, language match (cc.validate_draft).
Statuses: discovered -> draft_generated -> ready (passed every gate: ready to post, no review needed) | skipped
(failed a gate / no honest answer / rules forbid; reason in history). Items in product cooldown stay discovered.

Usage: python3 scripts/community_draft.py [--dry-run] [--no-agent] [--max 6]
"""
import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gs_common as gs  # noqa: E402
import community_common as cc  # noqa: E402
import community_discover as disc  # noqa: E402


def owned_text(p, sub="own"):
    page = cc.product_page_url(p, f"reddit_{sub}", "post", f"owned-{gs.product_key(p)}")
    return (f"{p.get('blurb') or p['title']}\n\n"
            f"Why it's on our list: it is a verified pick in our {p.get('category', 'picks')} collection "
            f"(we check listings before adding them). Check the current price and details on the retailer's "
            f"page before you buy; they change often.\n\nDetails: {page}\n\n{cc.DISCLOSURE_LINK}")


def owned_items(products, items):
    out = []
    for sub in sorted(cc.owned_subreddits()):
        n = 0
        for p in products:
            if n >= cc.OWNED_PER_DAY:
                break
            title = p["title"] if len(p["title"]) <= 120 else p["title"][:120].rsplit(" ", 1)[0]
            it = cc.new_item("reddit", "", title, kind="post", community=sub, source="owned-template",
                             discussion_id=f"owned-{sub}-{gs.product_key(p)}-{cc.today()}")
            if it["id"] in items:
                continue
            it.update(product_asins=[gs.product_key(p)], rules_status="owned", publish_path="owned-auto", mentions_product=True,
                      score=100, score_explanation={"note": "own subreddit post from verified product data"})
            ok, why = cc.can_publish(it, items)
            if not ok:
                continue
            it["draft"] = owned_text(p, sub)
            cc.transition(it, "draft_generated", "auto", "template from verified product fields")
            ok, why, text = cc.validate_draft(it, True)
            it["draft"] = text
            cc.transition(it, "ready" if ok else "skipped", "auto", why or "passed draft checks")
            out.append(it)
            n += 1
    return out


def promoted_recently(asin, items, days=cc.PRODUCT_COOLDOWN_DAYS):
    return any(asin in (i.get("product_asins") or [])[:1] and i.get("mentions_product") and i.get("rules_status") != "owned"
               and i.get("status") in ("ready", "approved", "published")
               and cc.days_since(i.get("published_at") or i["history"][-1]["at"]) < days for i in items.values())


def candidates(it, products):
    """Up to MAX_PRODUCTS verified products that clear the relevance threshold for this discussion."""
    by_key = {gs.product_key(p): p for p in products}
    out = []
    for k in it.get("product_asins", []):
        p = by_key.get(k)
        if not p:
            continue
        _, ex = disc.score({"title": it.get("title", ""), "excerpt": it.get("excerpt", "")}, p, it.get("rules_status") or "unverified")
        if ex["relevance"]["points"] >= cc.RELEVANCE_MIN:
            out.append(p)
    return out[: cc.MAX_PRODUCTS]


def agent_prompt(todo, products):
    lines = []
    for it in todo:
        cands = [] if cc.is_answer_only(it) or cc.link_policy(it) == "none" else candidates(it, products)
        lines.append(json.dumps({"id": it["id"], "platform": it["platform"], "url": it["url"], "title": it["title"],
                                 "candidate_products": [{"key": gs.product_key(p), "title": p["title"][:100],
                                                         "category": p.get("category"), "blurb": p.get("blurb", "")[:200]}
                                                        for p in cands],
                                 "mention_products": bool(cands),
                                 "language": "Hindi (Devanagari)" if cc.devanagari_ratio(it["title"]) >= 0.3
                                 else "English (simple Hinglish only if the asker writes Hinglish)"},
                                ensure_ascii=False))
    return (gs.ROOT / "agents" / "community-drafts.md").read_text() + "\n\n## Items\n" + "\n".join(lines)


def parse_agent(text):
    m = re.search(r"BEGIN_JSON\s*(\[.*?\])\s*END_JSON", text or "", re.S)
    if not m:
        return {}, "no JSON between BEGIN_JSON/END_JSON"
    try:
        raw = json.loads(m.group(1))
    except json.JSONDecodeError as e:
        return {}, f"invalid JSON: {e}"
    return {str(r.get("id")): r for r in raw if isinstance(r, dict) and r.get("id")}, None


def previous_drafts(items, exclude_id=None):
    return [i["draft"] for i in items.values() if i.get("draft") and i["id"] != exclude_id
            and i.get("status") in ("ready", "approved", "published")]


def coupon_note(it, text, db=None, today=None):
    """If the question names a merchant that has a LIVE coupon (coupons_lib.is_live), add one line pointing to OUR
    coupon page for that merchant, with the link disclosure. Only where links are allowed, never on answer-only
    items, never when the draft already has two links. No discount amounts (they would read as price claims).
    Returns (text, coupon_id or None)."""
    if cc.is_answer_only(it) or not cc.link_allowed(it) or len(cc.links_in(text or "")) >= cc.MAX_LINKS:
        return text, None
    try:
        import coupons_lib as cl
        db = db if db is not None else cl.load()
        live = cl.live_coupons(db, today)
    except Exception:  # noqa: BLE001 - coupons are optional for drafts
        return text, None
    q = f" {it.get('title', '')} {it.get('excerpt', '')} ".lower()
    brands = cl.by_id(db, "brands", "slug")
    for c in live:
        name = brands.get(c["brand"], {}).get("name", "")
        if len(name) >= 3 and re.search(rf"(?<![a-z0-9]){re.escape(name.lower())}(?![a-z0-9])", q):
            url = f"{gs.SITE_URL}/coupons/{c['brand']}.html?utm_source={it.get('platform', 'community')}&utm_medium=community"
            note = (f"If you're buying from {name} anyway, the offers its affiliate programme currently supplies are listed "
                    f"here (terms are set by {name}): {url}")
            body = (text or "").replace(cc.DISCLOSURE, "").rstrip()
            if cc.DISCLOSURE_LINK not in body:
                body = f"{body}\n\n{note}\n\n{cc.DISCLOSURE_LINK}"
            else:
                body = body.replace(cc.DISCLOSURE_LINK, f"{note}\n\n{cc.DISCLOSURE_LINK}")
            return body, c["id"]
    return text, None


def apply_draft(it, text, mentions_product, items, actor="auto"):
    """Store a (fully composed) draft and run the checks. Returns (ok, reason)."""
    text, cid = coupon_note(it, text)
    if cid:
        it["coupon_id"] = cid
    it.update(draft=text or "", mentions_product=bool(mentions_product))
    if it["status"] == "discovered":
        cc.transition(it, "draft_generated", actor, "draft written")
    ok, why, checked = cc.validate_draft(it, cc.link_allowed(it), previous_drafts(items, it["id"]))
    if ok:
        it["draft"] = checked
    elif why.startswith("mentions commission"):  # never kept in the public repo (the pre-deploy test checks items.json)
        it["draft"] = ""
    return ok, why


def relevance(it, products):
    """Relevance points (of 40) for the item's best product; recomputed for items without an explanation."""
    ex = (it.get("score_explanation") or {}).get("relevance")
    if isinstance(ex, dict):
        return ex.get("points", 0)
    by_key = {gs.product_key(p): p for p in products}
    best = [by_key[a] for a in it.get("product_asins", []) if a in by_key][:1]
    if not best:
        return 0
    total, expl = disc.score({"title": it.get("title", ""), "excerpt": it.get("excerpt", ""), "posted_at": it.get("posted_at")},
                             best[0], it.get("rules_status") or "unverified")
    it["score_explanation"] = expl
    return expl["relevance"]["points"]


def gate_topic(it):
    """Sensitive-topic filter. Returns a skip reason, or None (may set answer_only)."""
    topic, policy = cc.sensitive_topic(f"{it.get('title', '')} {it.get('excerpt', '')}")
    if policy == "skip":
        return f"sensitive topic ({topic}): not answered"
    if policy == "answer-only" and not it.get("answer_only"):
        it["answer_only"] = True
        it.setdefault("history", []).append({"at": cc.stamp(), "from": it["status"], "to": it["status"], "actor": "auto",
                                             "note": f"sensitive topic ({topic}): answer-only, no products or links"})
    return None


def select(items, products, limit):
    """Cheap gates (duplicate question, sensitive topic, relevance, rules) run on EVERY discovered item each day;
    only the best `limit` survivors go to the draft agent."""
    keys = {gs.product_key(p) for p in products}
    todo, used, skipped = [], set(), []
    seen_titles = {cc.title_key(i) for i in items.values() if i.get("status") not in ("discovered", "skipped", "rejected")
                   and i.get("kind") != "post"}
    for it in sorted((i for i in items.values() if i.get("status") == "discovered" and i.get("kind") != "post"),
                     key=lambda i: (-(i.get("score") or 0), i.get("discovered_at", ""))):
        if cc.title_key(it) in seen_titles:
            cc.transition(it, "skipped", "auto", "duplicate of a question already handled (same title, other URL)")
            skipped.append(it)
            continue
        seen_titles.add(cc.title_key(it))
        why = gate_topic(it)
        if not why and relevance(it, products) < cc.RELEVANCE_MIN:
            why = f"low relevance ({relevance(it, products)}/40 < {cc.RELEVANCE_MIN})"
        if why:
            cc.transition(it, "skipped", "auto", why)
            skipped.append(it)
            continue
        if it["platform"] == "reddit":
            it["rules_status"] = cc.rules_status(it.get("community"))
            it["publish_path"] = cc.publish_path("reddit", it["rules_status"])
            if it["rules_status"] == "verified-forbids":
                cc.transition(it, "skipped", "auto", "subreddit rules forbid promotion/links/bots")
                skipped.append(it)
                continue
        if len(todo) >= limit:
            continue  # passed the cheap gates; drafted on a later day
        asins = [a for a in it.get("product_asins", []) if a in keys and a not in used and not promoted_recently(a, items)]
        if not asins and not cc.is_answer_only(it):
            continue  # stays discovered; may be drafted on a later day
        if asins:
            it["product_asins"] = asins + [a for a in it["product_asins"] if a not in asins]
            used.add(asins[0])
        todo.append(it)
    return todo, skipped


def main(argv=None, agent=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--no-agent", action="store_true")
    ap.add_argument("--max", type=int, default=6, help="max third-party drafts per day (Reddit + Quora)")
    a = ap.parse_args(argv)
    products = disc.verified_products()
    items = cc.load_items()
    owned = owned_items(products, items)
    todo, skipped = select(items, products, a.max)
    results = []
    gates_failed = [i for i in skipped]
    if todo and not a.no_agent and not a.dry_run:
        if agent is None:
            import discover_trending as dtg
            agent = dtg.run_agent  # isolated web-only agent, preflight-checked
        try:
            replies, err = parse_agent(agent(agent_prompt(todo, products)))
        except Exception as e:
            replies, err = None, str(e)[:200]
        if err:
            gs.log(cc.NAME, f"draft agent: {err}")
        if replies is not None and not (err and not replies):
            for it in todo:
                r = replies.get(it["id"])
                if not r:
                    cc.transition(it, "skipped", "auto", "agent found no honest helpful answer or the thread is unavailable")
                    continue
                allowed = {gs.product_key(p): p for p in candidates(it, products)}
                chosen = [allowed[k] for k in (r.get("products") or []) if k in allowed][: cc.MAX_PRODUCTS]
                answer = r.get("answer") or r.get("text") or ""
                if cc.links_in(answer):
                    cc.transition(it, "draft_generated", "auto", "draft written")
                    cc.transition(it, "skipped", "auto", "agent put a link inside the answer (links are added by the system)")
                    continue
                text, mentions = cc.compose(it, answer, chosen)
                it["product_asins"] = [gs.product_key(p) for p in chosen] + [a for a in it["product_asins"]
                                                                               if a not in {gs.product_key(p) for p in chosen}]
                ok, why = apply_draft(it, text, mentions, items)
                cc.transition(it, "ready" if ok else "skipped", "auto", why or "passed draft checks")
                results.append(it)
    counts = {}
    for it in owned + results + skipped:
        counts[it["status"]] = counts.get(it["status"], 0) + 1
    import community_forums  # deal-forum submissions: template-based (no agent), manual posting only
    f_ready, f_skipped = community_forums.cmd_drafts(dry_run=a.dry_run)
    forums_note = f"; forums: {len(f_ready)} ready deal submissions, {len(f_skipped)} skipped"
    if a.dry_run:
        gs.log(cc.NAME, f"DRY RUN drafts: {len(owned)} own-subreddit, {len(todo)} third-party would be drafted{forums_note}")
        return 0
    cc.add_items(items, owned)
    cc.save_items(items)
    passed = sum(1 for i in results if i["status"] == "ready")
    sent = 0 if a.no_agent else len(todo)
    gs.log(cc.NAME, f"drafts: {counts or 'none'}; {sent} sent to the draft agent, {passed} passed all quality gates, "
                    f"{len(gates_failed)} skipped before drafting (topic/relevance/rules){forums_note}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
