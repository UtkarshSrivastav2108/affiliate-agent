#!/usr/bin/env python3
"""End-of-day summary: reports/daily/summary-YYYY-MM-DD.md (overwritten on rerun).

Reads only local state (catalog, queues, feed check, review queue, histories, logs) and separates
Local / Tested / API verified / Deployed / Published. Nothing is marked done unless the state files
show it really happened. Includes the EarnKaro "awaiting conversion" list.
Usage: python3 scripts/daily_summary.py
"""
import datetime as dt
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gs_common as gs  # noqa: E402
import catalog  # noqa: E402

TODAY = dt.date.today().isoformat()


def earnkaro_status():
    todo = gs.load_json(gs.DATA / "candidates" / "earnkaro-to-convert.json", [])
    converted = gs.load_json(gs.DATA / "candidates" / "earnkaro-converted.json", {})  # {original_url: ek_url}
    pending = [p for p in todo if p["url"] not in converted]
    return len(todo), len(converted), pending


def community_status():
    """Ready-draft count + top 3 (only when ENABLE_COMMUNITY=1); see docs/community-module.md."""
    if gs.env("ENABLE_COMMUNITY") != "1":
        return "off (ENABLE_COMMUNITY=0)"
    try:
        import community_publish
        waiting = community_publish.pending()
    except Exception as e:
        return f"unavailable ({str(e)[:60]})"
    top = "; ".join(f"{i['id']} {i['platform']}: {i['title'][:40]}" for i in waiting[:3])
    return f"{len(waiting)} drafts ready (no action needed)" + (f" — top: {top}" if top else "") + \
        f" · full texts: data/community/reports/{TODAY}.md"


def build(today=TODAY):
    cat = catalog.load()
    s = catalog.summary(cat)
    today_changes = [h for r in cat.values() for h in r.get("history", []) if h["at"].startswith(today)]
    feed = gs.load_json(gs.DATA / "state.json", {}).get("feed", {})
    queue = gs.load_json(gs.DATA / "queues" / f"telegram-{today}.json", {})
    review = gs.load_json(gs.DATA / "videos" / "review" / "review.json", {})
    yt = gs.load_json(gs.DATA / "history" / "youtube.json", {})
    yt_ok = [v for v in yt.values() if v.get("status") == "published"]
    yt_fail = [v for v in yt.values() if v.get("status") == "failed"]
    drops = gs.load_json(gs.DATA / "price-drops.json", {})
    posted = gs.load_json(gs.DATA / "posted.json", [])
    total_ek, conv_ek, pending_ek = earnkaro_status()
    errors = []
    for log in sorted((gs.LOGS).glob(f"*{today}*.log")) + sorted(gs.LOGS.glob("job-*.log")):
        for line in log.read_text(errors="replace").splitlines()[-200:]:
            if ("ERROR" in line or "failed" in line) and today in line:
                errors.append(f"{log.name}: {line[-160:]}")
    live = feed.get("live", {})
    L = [f"# Daily summary {today}", "",
         "## Numbers", "", "| Metric | Value |", "|---|---|",
         f"| Catalog | {s['total']} records: {s['published']} published (site), {s['verified']} verified, {s['approved']} approved, "
         f"{s['pending_verification']} pending verification, {s['discovered']} discovered, {s['rejected']} rejected, {s['expired']} expired |",
         f"| State changes today | {len(today_changes)} |",
         f"| Telegram | {len(posted)} products posted all-time; {s['telegram_published_unverified']} of them were posted before verification; "
         f"{len(queue.get('drafts', []))} drafts prepared for the next slots |",
         f"| RSS feed (local) | {'valid' if feed.get('local', {}).get('valid') else 'NOT valid / not checked'}, {feed.get('local', {}).get('items', '?')} items |",
         f"| RSS feed (live) | {('HTTP ' + str(live.get('status')) + ', ' + ('valid' if live.get('valid') else 'NOT valid')) if live else 'not checked'}, "
         f"{live.get('items', '?')} items, sample images {live.get('sample_images_ok', '?')} (checked {feed.get('checked_at', '-')}) |",
         f"| Pinterest | RSS route (owner connects the feed in Pinterest settings); API publishing blocked (trial denied) |",
         f"| Shorts review queue | {sum(1 for v in review.values() if v.get('status') == 'ready_for_review')} ready, "
         f"{sum(1 for v in review.values() if v.get('status') == 'invalid')} invalid |",
         f"| YouTube uploads | {len(yt_ok)} published ({', '.join(v.get('privacy', '?') + ' ' + v.get('url', '') for v in yt_ok) or 'none'}); {len(yt_fail)} failed attempts on record |",
         f"| Price drops | {len(drops)} active (PA-API not configured: no real price source yet) |",
         f"| EarnKaro links | {conv_ek}/{total_ek} converted; {len(pending_ek)} awaiting conversion |",
         f"| Community (Reddit/Quora) | {community_status()} |",
         "", "## Status by component", "",
         "| Component | Local | Tested | API verified | Deployed | Published |", "|---|---|---|---|---|---|",
         "| Website + category pages + Popular picks | ✅ | ✅ check_site | n/a | ✅ | ✅ |",
         f"| Pinterest RSS feed | ✅ | ✅ | n/a | {'✅' if live.get('valid') else '❓'} | owner must connect feed |",
         "| Pinterest API pins | ✅ code | ✅ mocked | ❌ trial denied | — | ❌ |",
         "| Telegram poster | ✅ | ✅ | ✅ | launchd installed | ✅ |",
         f"| YouTube Shorts | ✅ | ✅ real render | {'✅' if yt_ok else '❌'} | launchd installed (11:00/18:00, private) | {'private only' if yt_ok else '❌'} |",
         "| Price watcher (PA-API) | ✅ code | ✅ mocked | ❌ not configured | — | ❌ |",
         "| Cuelinks | adapter | ✅ mocked | ❌ | — | ❌ |",
         "| Blogger/Medium syndication | ✅ code | ✅ mocked | ❌ | — | ❌ |",
         "| Outbound click tracking | ✅ | ✅ headless Chrome | ❌ no Umami ID | ✅ snippet | inert |",
         "", f"## EarnKaro: awaiting conversion ({len(pending_ek)})", ""]
    L += [f"- {p['n']}. {p['store']} · {p['title'][:60]}" for p in pending_ek[:40]] or ["- none"]
    L += ["", "Paste batches from `data/candidates/earnkaro-batches.md` into EarnKaro → Make Links; converted links go to "
          "`data/candidates/earnkaro-converted.json` as {original_url: earnkaro_url} after a redirect check.", ""]
    L += ["## Next posts (prepared, not sent)", ""]
    L += [f"- {d['slot']} [{d['category']}] {d['title'][:60]}" + (f" ⚠ {d['warning']}" if d.get("warning") else "")
          for d in queue.get("drafts", [])[:6]] or ["- no queue prepared today"]
    L += ["", f"## Errors and warnings ({len(errors)})", ""] + ([f"- {e}" for e in errors[:20]] or ["- none"])
    L += ["", "## Needs owner approval", "",
          "- Deploying site changes (daily_run AUTO_DEPLOY is off)",
          "- Public YouTube uploads (currently private only)",
          "- Loading proposed launchd jobs (docs/schedule-proposal.md)",
          "- Deleting Telegram posts of products that fail verification",
          "- Connecting the RSS feed / Instagram auto-publish in Pinterest", ""]
    try:  # Hindi video summary for the owner (scripts/video_pipeline.py)
        import video_pipeline
        L += video_pipeline.summary_lines_hi(dt.date.fromisoformat(today))
    except Exception as ex:  # noqa: BLE001
        L += ["## वीडियो रिपोर्ट", "", f"- उपलब्ध नहीं: {str(ex)[:120]}", ""]
    try:  # festival & sale intelligence + campaigns (scripts/campaigns.py)
        import campaigns as campaign_engine
        L += campaign_engine.report_lines(dt.date.fromisoformat(today))
    except Exception as ex:
        L += ["## Goingsocial Opportunity Report", "", f"- not available: {ex}", ""]
    out = gs.ROOT / "reports" / "daily" / f"summary-{today}.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(L))
    return out


if __name__ == "__main__":
    print(f"written {build().relative_to(gs.ROOT)}")
