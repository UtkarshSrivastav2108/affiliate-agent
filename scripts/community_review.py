#!/usr/bin/env python3
"""Owner review CLI for community items (data/community/items.json).

  list [--platform reddit|quora] [--status STATUS] [--all]   default: ready drafts (passed every automated gate)
  show <id>                 title, excerpt, URL, community, rules, score per factor, matched ASINs, draft, history
  edit <id>                 open the draft in $EDITOR (default: nano), re-run the quality gates -> ready
  approve <id>              ready -> approved (only needed for third-party Reddit API posting). Reddit + api-after-approval/owned-auto + credentials:
                            publishes now through the official API (rules re-checked, caps enforced).
                            Manual items (Quora, rules silent/unverified): approved, then copy/open/post by hand.
  publish <id>              retry publishing an approved Reddit item (same checks as approve)
  reject <id> [reason...]   -> rejected
  skip <id> [reason...]     -> skipped
  copy <id>                 draft to the clipboard (macOS pbcopy)
  open <id>                 open the discussion URL in the browser (macOS open)
  mark-posted <id> <url>    record something posted by hand (URL must be on the item's platform)
  history <id>              processing history
"""
import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile
import textwrap
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gs_common as gs  # noqa: E402
import community_common as cc  # noqa: E402
import community_draft as cdraft  # noqa: E402
import community_publish as cpub  # noqa: E402

PLATFORM_URL = {"reddit": r"^https://(www\.|old\.|new\.)?reddit\.com/", "quora": r"^https://([a-z]+\.)?quora\.com/"}


class ReviewError(Exception):
    pass


def get(items, iid):
    if iid not in items:
        close = [k for k in items if k.startswith(iid)]
        if len(close) == 1:
            return items[close[0]]
        raise ReviewError(f"no item with id {iid!r}" + (f" (did you mean {', '.join(close[:3])}?)" if close else ""))
    return items[iid]


def where(it):
    return f"r/{it['community']}" if it["platform"] == "reddit" else "Quora"


def cmd_list(items, platform=None, status=None, show_all=False):
    rows = [i for i in items.values() if (show_all or (i.get("status") == (status or "ready")))
            and (not platform or i["platform"] == platform)]
    if not rows:
        return f"no items ({'all' if show_all else 'status ' + (status or 'ready')}" + (f", {platform}" if platform else "") + ")"
    rows.sort(key=lambda i: (i["status"], -(i.get("score") or 0)))
    return "\n".join(f"{i['id']}  {i['status']:<15} {where(i):<24} score {i.get('score', 0):>5}  "
                     f"{','.join(i.get('product_asins', [])[:2]):<23} {i['title'][:60]}" for i in rows)


def cmd_show(items, iid):
    it = get(items, iid)
    ex = it.get("score_explanation") or {}
    factors = [f"    {k:<10} {v['points']}/{v['max']}  {v['why']}" for k, v in ex.items() if isinstance(v, dict)]
    path = {"owned-auto": "own subreddit: auto-publish when switches are on, or `approve`",
            "api-after-approval": "third-party, rules explicitly allow: `approve` publishes via the API",
            "manual": "post by hand (copy/open), then `mark-posted`"}.get(it.get("publish_path"), it.get("publish_path"))
    return "\n".join([
        f"{it['id']}  [{it['status']}]  {it['platform']} {it.get('kind')}  {where(it)}",
        f"title:    {it['title']}", f"url:      {it.get('url') or '(new post in own subreddit)'}",
        f"excerpt:  {textwrap.shorten(it.get('excerpt') or '-', 300)}",
        f"rules:    {it.get('rules_status')}  -> {path}",
        f"products: {', '.join(it.get('product_asins', [])) or '-'}",
        f"score:    {it.get('score')}"] + factors + [
        f"published: {it.get('published_url') or '-'}", f"error:    {it.get('error') or '-'}",
        "draft:", textwrap.indent(it.get("draft") or "(no draft yet)", "    ")])


def cmd_history(items, iid):
    it = get(items, iid)
    return "\n".join(f"{h['at']}  {str(h.get('from')):<15} -> {h['to']:<15} {h.get('actor', ''):<9} {h.get('note', '')}"
                     for h in it.get("history", []))


def run_editor(text):
    editor = os.environ.get("EDITOR") or ("nano" if shutil.which("nano") else "vi")
    with tempfile.NamedTemporaryFile("w+", suffix=".md", delete=False) as f:
        f.write(text)
        path = f.name
    try:
        subprocess.run([*editor.split(), path], check=True)
        return Path(path).read_text()
    finally:
        os.unlink(path)


def cmd_edit(items, iid, editor=run_editor, mentions_product=None):
    it = get(items, iid)
    if it["status"] == "published":
        raise ReviewError(f"{it['id']} is already published")
    new = editor(it.get("draft") or "").strip()
    if not new:
        raise ReviewError("empty draft; nothing changed")
    if mentions_product is not None:
        it["mentions_product"] = mentions_product
    probe = {**it, "draft": new}
    ok, why, checked = cc.validate_draft(probe, cc.link_allowed(it), cdraft.previous_drafts(items, it["id"]))
    if not ok:
        raise ReviewError(f"edited draft failed the checks ({why}); nothing saved")
    it.update(draft=checked, error="")
    if it["status"] == "discovered":
        cc.transition(it, "draft_generated", "cli", "draft written by owner")
    cc.transition(it, "ready", "cli", "edited by owner; quality gates passed")
    return f"{it['id']}: draft saved, status ready"


def cmd_approve(items, iid, client_factory=cc.Reddit, publish_only=False):
    it = get(items, iid)
    if publish_only:
        if it["status"] != "approved":
            raise ReviewError(f"{it['id']} is {it['status']}; only approved items can be published")
    else:
        if it["status"] != "ready":
            raise ReviewError(f"{it['id']} is {it['status']}; only ready items can be approved")
        if not it.get("draft"):
            raise ReviewError(f"{it['id']} has no draft")
        cc.transition(it, "approved", "cli", "approved by owner")
    if it["platform"] == "quora":
        return f"{it['id']}: approved. Quora has no publishing API: `copy {it['id']}`, `open {it['id']}`, post it, then `mark-posted {it['id']} <answer-url>`"
    if it.get("publish_path") == "manual":
        return f"{it['id']}: approved. r/{it['community']} rules do not explicitly allow this, so the tool will not post it; post by hand then `mark-posted`"
    status, missing = cc.reddit_status()
    if status != gs.CONFIGURED:
        return f"{it['id']}: approved, not posted: Reddit NOT_CONFIGURED (missing {', '.join(missing)}). Post by hand + `mark-posted`, or add credentials and run `publish {it['id']}`"
    try:
        client = client_factory()
        if it.get("publish_path") == "api-after-approval":
            reg = cc.load_rules()["subreddits"].get(it["community"], {})
            if not reg.get("override") and cc.days_since(reg.get("fetched_at")) > cc.RULES_MAX_AGE_DAYS:
                cc.record_rules(it["community"], client.rules(it["community"]))
    except Exception as e:
        it["error"] = f"Reddit unavailable: {str(e)[:200]}"
        return f"{it['id']}: approved, not posted ({it['error']}); retry with `publish {it['id']}`"
    if it.get("publish_path") == "api-after-approval":
        it["rules_status"] = cc.rules_status(it["community"])
        if it["rules_status"] != "verified-allows":
            it["publish_path"] = cc.publish_path("reddit", it["rules_status"])
            cc.transition(it, "ready", "cli", f"rules changed to {it['rules_status']}; not posted")
            return f"{it['id']}: r/{it['community']} rules no longer explicitly allow this; not posted (back to ready)"
    elif it.get("publish_path") == "owned-auto" and cc.rules_status(it["community"]) != "owned":
        raise ReviewError(f"r/{it['community']} is no longer in owned-subreddits.json")
    return cpub.publish_item(it, items, client, "cli")


def cmd_close(items, iid, to, reason):
    it = get(items, iid)
    if to not in cc.TRANSITIONS.get(it["status"], set()):
        raise ReviewError(f"{it['id']} is {it['status']}; cannot mark it {to}")
    cc.transition(it, to, "cli", reason or f"{to} by owner")
    return f"{it['id']}: {to}"


def cmd_mark_posted(items, iid, url):
    it = get(items, iid)
    if not re.match(PLATFORM_URL[it["platform"]], url or ""):
        raise ReviewError(f"URL must be a {it['platform']} URL (got {url!r})")
    if it["status"] == "ready":
        cc.transition(it, "approved", "cli", "approved by owner (posted by hand)")
    if it["status"] != "approved":
        raise ReviewError(f"{it['id']} is {it['status']}; only ready/approved items can be marked posted")
    it.update(published_url=url, published_at=cc.stamp(), error="")
    cc.transition(it, "published", "cli", f"posted by hand: {url}")
    return f"{it['id']}: recorded as published by hand: {url}"


def cmd_copy(items, iid, runner=subprocess.run):
    it = get(items, iid)
    if not it.get("draft"):
        raise ReviewError(f"{it['id']} has no draft")
    if not shutil.which("pbcopy"):
        raise ReviewError("pbcopy not available (macOS only); use `show` and copy the draft manually")
    runner(["pbcopy"], input=it["draft"], text=True, check=True)
    return f"{it['id']}: draft copied to the clipboard"


def cmd_open(items, iid, runner=subprocess.run):
    it = get(items, iid)
    url = it.get("published_url") or it.get("url") or (f"https://www.reddit.com/r/{it['community']}/submit" if it["kind"] == "post" else "")
    if not url:
        raise ReviewError(f"{it['id']} has no URL")
    if not shutil.which("open"):
        raise ReviewError(f"`open` not available; URL: {url}")
    runner(["open", url], check=True)
    return f"opened {url}"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    ls = sub.add_parser("list")
    ls.add_argument("--platform", choices=["reddit", "quora"])
    ls.add_argument("--status", choices=cc.STATUSES)
    ls.add_argument("--all", action="store_true")
    for name in ("show", "edit", "approve", "publish", "copy", "open", "history"):
        sub.add_parser(name).add_argument("id")
    for name in ("reject", "skip"):
        p = sub.add_parser(name)
        p.add_argument("id")
        p.add_argument("reason", nargs="*")
    mp = sub.add_parser("mark-posted")
    mp.add_argument("id")
    mp.add_argument("url")
    a = ap.parse_args(argv)
    items = cc.load_items()
    try:
        if a.cmd == "list":
            print(cmd_list(items, a.platform, a.status, a.all))
            return 0
        msg = {"show": lambda: cmd_show(items, a.id), "history": lambda: cmd_history(items, a.id),
               "edit": lambda: cmd_edit(items, a.id), "approve": lambda: cmd_approve(items, a.id),
               "publish": lambda: cmd_approve(items, a.id, publish_only=True),
               "reject": lambda: cmd_close(items, a.id, "rejected", " ".join(a.reason)),
               "skip": lambda: cmd_close(items, a.id, "skipped", " ".join(a.reason)),
               "copy": lambda: cmd_copy(items, a.id), "open": lambda: cmd_open(items, a.id),
               "mark-posted": lambda: cmd_mark_posted(items, a.id, a.url)}[a.cmd]()
    except (ReviewError, ValueError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    print(msg)
    if a.cmd in ("edit", "approve", "publish", "reject", "skip", "mark-posted"):
        cc.save_items(items)
        gs.log(cc.NAME, f"review {a.cmd}: {msg}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
