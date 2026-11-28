#!/usr/bin/env python3
"""Automatic publishing (own subreddit only) and the daily community report.

  auto     Publish own-subreddit items in "ready" via the official Reddit API, only when EVERY precondition holds
           (cc.owned_preconditions): owner-confirmed entry in data/community/owned-subreddits.json with limits and
           content rules, Reddit credentials + a working token, the account moderates the subreddit, the sidebar or
           description contains the automation disclosure phrase, COMMUNITY_AUTO_PUBLISH=1 and REDDIT_AUTO_POST=1.
           Each failed precondition is recorded as a blocker in the report. Caps/cooldowns come from the file.
           Third-party subreddits are NEVER auto-published (`community_review.py approve <id>`). Quora is never
           auto-published (no supported API): QUORA_AUTO_POST=1 is logged and ignored.
  report   data/community/reports/<date>.md: four-way automation status, blockers, top opportunities, every ready
           draft fully formatted (Quora top 3 copy-ready with the exact question URL), and previous posts' performance
           (Reddit score/comments of OUR items via the API when credentials exist; Quora metrics unavailable).
Review commands live in scripts/community_review.py; `approve`, `reject`, `list`, `mark-posted` here are aliases.
Nothing counts as published without a URL returned by Reddit (or given by the owner for manual posts).
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gs_common as gs  # noqa: E402
import community_common as cc  # noqa: E402



def publish_item(it, items, client, actor):
    """approved -> published | failed (or stays approved when blocked by caps). Returns a message."""
    ok, why, text = cc.validate_draft(it)
    if not ok:
        it["error"] = f"draft checks: {why}"
        cc.transition(it, "failed", actor, it["error"])
        return f"{it['id']}: failed ({it['error']})"
    ok, why = cc.can_publish(it, items)
    if not ok:
        it["error"] = f"waiting: {why}"
        it.setdefault("history", []).append({"at": cc.stamp(), "from": "approved", "to": "approved", "actor": actor, "note": it["error"]})
        return f"{it['id']}: not posted yet ({why})"
    try:
        url = client.submit_self(it["community"], it["title"], text) if it["kind"] == "post" else client.comment(it["url"], text)
    except Exception as e:
        it["error"] = str(e)[:300]
        cc.transition(it, "failed", actor, it["error"])
        return f"{it['id']}: failed ({it['error']})"
    it.update(published_url=url, published_at=cc.stamp(), error="", draft=text,
              reddit_fullname=getattr(client, "last_fullname", None))
    if it["kind"] == "post":
        it["url"] = url
    cc.transition(it, "published", actor, f"Reddit confirmed: {url}")
    return f"{it['id']}: published {url}"


def state_path():
    return cc.DIR / "state.json"


def save_state(**kw):
    st = gs.load_json(state_path(), {})
    st.update(kw)
    gs.save_json(state_path(), st)


def cmd_auto(client_factory=cc.Reddit):
    items = cc.load_items()
    owned = [i for i in items.values() if i.get("status") == "ready" and i.get("publish_path") == "owned-auto"]
    notes = [cc.auto_publish_enabled("quora")[1]] if cc.switch("QUORA_AUTO_POST") else []
    subs = sorted({i["community"] for i in owned} | cc.owned_subreddits())
    blockers = {s: cc.owned_preconditions(s, client_factory) for s in subs}
    if not subs:
        blockers = {"(none)": ["no own subreddit configured in data/community/owned-subreddits.json"]}
    save_state(date=str(cc.today()), owned_blockers=blockers)
    if not owned:
        return "; ".join(["no own-subreddit items ready"] + notes)
    out = []
    client = None
    for it in owned:
        b = blockers.get(it["community"]) or []
        if b:
            out.append(f"{it['id']}: kept (blocked: {b[0]}{' +' + str(len(b) - 1) + ' more' if len(b) > 1 else ''})")
            continue
        client = client or client_factory()
        cc.transition(it, "approved", "auto", "own subreddit, all auto-publish preconditions met")
        out.append(publish_item(it, items, client, "auto"))
        cc.save_items(items)   # after every item: a crash mid-batch never loses state, a rerun resumes
    cc.save_items(items)
    return "; ".join(out + notes)


def pending(items=None):
    """Drafts that passed every automated gate (status ready), best first."""
    return sorted((i for i in (items or cc.load_items()).values() if i.get("status") == "ready"),
                  key=lambda i: -(i.get("score") or 0))


def performance(items, client_factory=cc.Reddit):
    """Rows for previously published items. Reddit metrics via /api/info for OUR fullnames; Quora: unavailable."""
    pubs = sorted((i for i in items.values() if i.get("status") == "published"), key=lambda i: i.get("published_at", ""), reverse=True)[:20]
    metrics, note = {}, ""
    names = [i["reddit_fullname"] for i in pubs if i["platform"] == "reddit" and i.get("reddit_fullname")]
    if names:
        if cc.reddit_status()[0] == gs.CONFIGURED:
            try:
                metrics = client_factory().info(names)
            except Exception as e:
                note = f"Reddit metrics unavailable ({str(e)[:80]})"
        else:
            note = "Reddit metrics unavailable (no API credentials)"
    rows = []
    for i in pubs:
        if i["platform"] == "reddit":
            m = metrics.get(i.get("reddit_fullname")) or {}
            stat = (f"score {m.get('score')}" + (f", {m['num_comments']} comments" if m.get("num_comments") is not None else "")) if m \
                else "metrics unavailable"
        else:
            stat = "metrics unavailable (Quora has no API; not scraped)"
        rows.append(f"| {i['published_at'][:16]} | {i['platform']} | {where(i)} | {i['published_url']} | {stat} |")
    return rows, note


def where(i):
    return f"r/{i['community']}" if i["platform"] == "reddit" else "Quora"


def fence(text):
    return "```text\n" + text.replace("```", "'''") + "\n```"


def cmd_report(date=None, client_factory=cc.Reddit):
    date = str(date or cc.today())
    items = cc.load_items()
    ready = pending(items)
    touched = [i for i in items.values() if any(h["at"][:10] == date for h in i.get("history", []))]
    discovered_today = [i for i in items.values() if str(i.get("discovered_at", ""))[:10] == date]
    pubs_today = [i for i in items.values() if str(i.get("published_at", ""))[:10] == date]
    fails = [i for i in touched if i.get("status") == "failed"]
    skipped_today = [i for i in touched if i.get("status") == "skipped"]
    opp = gs.load_json(cc.DIR / "opportunities" / f"{date}.json", {})
    blockers = gs.load_json(state_path(), {}).get("owned_blockers") or {
        s: cc.owned_preconditions(s, client_factory) for s in sorted(cc.owned_subreddits())} or \
        {"(none)": ["no own subreddit configured in data/community/owned-subreddits.json"]}
    status, missing = cc.reddit_status()
    auto_pub = [i for i in pubs_today if i["history"][-1].get("actor") == "auto"]
    quora_ready = [i for i in ready if i["platform"] == "quora"]
    reddit_ready = [i for i in ready if i["platform"] == "reddit"]
    try:
        import community_forums
        forum_ready = sum(1 for d in community_forums.load_drafts().values() if d.get("status") == "ready")
    except Exception:
        forum_ready = 0
    out = [f"# Community report {date}", "",
           "## Automation status", "",
           "| Stage | Status today |", "|---|---|",
           f"| Automated discovery | {len(discovered_today)} new opportunities "
           f"({'; '.join(opp.get('notes', [])) or 'ok'}) |",
           f"| Automated draft generation | {len(ready)} ready (passed every quality gate), {len(skipped_today)} skipped by gates today |",
           f"| Authorized automatic publishing | {len(auto_pub)} published to own subreddit; "
           + ("blocked: " + "; ".join(f"{s}: {', '.join(b)}" for s, b in blockers.items() if b) if any(blockers.values()) else "all preconditions met")
           + " |",
           f"| Manual publishing required by platform limits | {len(quora_ready)} Quora answers (no Quora publishing API); "
           f"{len(reddit_ready)} Reddit drafts (Reddit API: {status}" + (f", missing {', '.join(missing)}" if missing else "")
           + f"; new public API access closed by Reddit after 31 Oct 2026); {forum_ready} deal-forum/group submissions "
           "(no automated forum or Facebook-group posting) |", "",
           "No action is required for drafts to be prepared. Post one only if you want to: `copy`/`open` it, post it, then "
           "`python3 scripts/community_review.py mark-posted <id> <url>`.", "",
           "## Top opportunities", "", "| Score | Platform | Where | Status | Discussion |", "|---|---|---|---|---|"]
    top = sorted((i for i in items.values() if i.get("status") in ("discovered", "ready")), key=lambda i: -(i.get("score") or 0))[:8]
    out += [f"| {i.get('score')} | {i['platform']} | {where(i)} | {i['status']} | [{i['title'][:70]}]({i.get('url')}) |" for i in top] \
        or ["| - | - | - | none | - |"]
    out += ["", f"## Quora: top {min(3, len(quora_ready))} copy-ready answers", ""]
    for i in quora_ready[:3]:
        out += [f"### {i['title']}", f"Question: {i['url']}  ·  id `{i['id']}`  ·  score {i.get('score')}", "", fence(i["draft"]), ""]
    if not quora_ready:
        out += ["- none ready today", ""]
    rest = [i for i in ready if i not in quora_ready[:3]]
    out += [f"## Other ready drafts ({len(rest)})", ""]
    for i in rest:
        path = {"owned-auto": "own subreddit (auto when unblocked)", "api-after-approval": "approve to post via API",
                "manual": "post by hand"}.get(i.get("publish_path"), "")
        caution = "  ·  ⚠ rules not verified: read the subreddit rules first" if i.get("rules_status") == "unverified" else ""
        out += [f"### {where(i)} — {i['title']}", f"{i.get('url') or '(new post)'}  ·  id `{i['id']}`  ·  {path}{caution}", "",
                fence(i["draft"]), ""]
    if not rest:
        out += ["- none", ""]
    rows, note = performance(items, client_factory)
    out += ["## Previous posts' performance", ""] + ([note, ""] if note else []) + \
           ["| Published | Platform | Where | URL | Metrics |", "|---|---|---|---|---|"] + (rows or ["| - | - | - | none yet | - |"])
    try:
        import community_forums
        out += [""] + community_forums.report_section(date)
    except Exception as e:
        out += ["", f"## Deal communities beyond Reddit/Quora", "", f"- unavailable: {str(e)[:120]}"]
    out += ["", "## Published today (platform-confirmed URLs only)", ""] + \
           ([f"- {i['published_at'][11:16]} {i['platform']} {where(i)}: {i['published_url']}" for i in pubs_today] or ["- nothing"])
    out += ["", "## Failures today", ""] + ([f"- {i['id']} ({i['platform']}): {i.get('error')}" for i in fails] or ["- none"])
    out += ["", "## Skipped by quality gates today", ""] + \
           ([f"- {i['id']} {where(i)}: {i['title'][:60]} — {i['history'][-1].get('note')}" for i in skipped_today] or ["- none"])
    path = cc.DIR / "reports" / f"{date}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(out) + "\n")
    return f"report {path.relative_to(gs.ROOT)}: {len(ready)} ready, {len(pubs_today)} published, {len(fails)} failed"


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] in ("approve", "reject", "list", "mark-posted", "show", "edit", "skip", "copy", "open", "history", "publish"):
        import community_review
        return community_review.main(argv)
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["auto", "report"], nargs="?", default="report")
    a = ap.parse_args(argv)
    if a.cmd == "auto":
        gs.log(cc.NAME, cmd_auto())
    gs.log(cc.NAME, cmd_report())
    return 0


if __name__ == "__main__":
    sys.exit(main())
