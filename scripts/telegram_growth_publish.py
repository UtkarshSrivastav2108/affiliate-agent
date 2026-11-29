#!/usr/bin/env python3
"""Telegram promo publishing at fixed daily slots, only to channels that authorized us.

No scheduler of its own: scripts/run_scheduled_post.sh (the existing com.goingsocial.telegram-post job,
08/11/14/17/20/23 h) calls `slots` after each normal post. A slot (TELEGRAM_PROMO_TIMES, default
"11:00,20:00") runs once, on the first job run inside its window (TELEGRAM_PROMO_SLOT_WINDOW_HOURS,
default 3); data/telegram-growth/slot-ledger.json makes it idempotent and restart-safe.

Each post needs ALL of: ENABLE_TELEGRAM_PROMOTION=1 · channel status approved_for_publishing (owner's
one-time recorded authorization + campaign) · a fresh check that our bot is the channel's admin with
can_post_messages · cooldown (TELEGRAM_PROMO_COOLDOWN_HOURS, default 24, per-channel override) · per-channel
daily cap (TELEGRAM_PROMO_PER_CHANNEL_DAILY, default 1, max 2) · global cap (TELEGRAM_PROMO_DAILY_CAP,
default 5) · a non-repeating draft. Our own @goingsocial gets at most TELEGRAM_PROMO_OWN_DAILY (default 1,
0 = off) promo post a day, never featuring a product telegram_post.py already posted today.
Every attempt (published / failed / blocked) goes to data/telegram-growth/publish-log.json; a link is
recorded only from Telegram's response.

Usage: python3 scripts/telegram_growth_publish.py slots [--dry-run] [--now 2026-11-29T20:05]
       python3 scripts/telegram_growth_publish.py run [--dry-run] [--channel u]   # publish now (same gates)
"""
import argparse
import datetime as dt
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gs_common as gs  # noqa: E402
import telegram_growth as tg  # noqa: E402

NAME = "telegram-promo"


def _int(key, default, lo=0, hi=1000):
    try:
        return max(lo, min(hi, int(gs.env(key, str(default)) or default)))
    except ValueError:
        return default


def slot_times():
    out = []
    for s in (gs.env("TELEGRAM_PROMO_TIMES", "11:00,20:00") or "11:00,20:00").split(","):
        try:
            h, m = s.strip().split(":")
            out.append(dt.time(int(h), int(m)))
        except ValueError:
            continue
    return sorted(out)


def due_slot(at, ledger):
    """The slot that should run now ('YYYY-MM-DD HH:MM'), or None."""
    window = dt.timedelta(hours=_int("TELEGRAM_PROMO_SLOT_WINDOW_HOURS", 3, 1, 12))
    for t in slot_times():
        start = dt.datetime.combine(at.date(), t)
        key = f"{at.date()} {t:%H:%M}"
        if start <= at < start + window and key not in ledger:
            return key
    return None


def published_entries(log, u=None):
    return [e for e in log if e.get("result") == "published" and (u is None or e.get("username") == u)]


def gate(u, ch, log, at, own=False):
    """None if this channel may get a post now, else the reason."""
    if not own:
        if ch.get("status") != "approved_for_publishing" or not (ch.get("approval") or {}).get("basis"):
            return "not approved for publishing"
        if not (ch.get("approval") or {}).get("campaign"):
            return "no authorized campaign"
    mine = published_entries(log, u)
    today = [e for e in mine if e["at"][:10] == str(at.date())]
    cap = _int("TELEGRAM_PROMO_OWN_DAILY", 1, 0, 2) if own else _int("TELEGRAM_PROMO_PER_CHANNEL_DAILY", 1, 1, 2)
    if len(today) >= cap:
        return f"daily cap reached ({cap})"
    hours = ch.get("cooldown_hours") or _int("TELEGRAM_PROMO_COOLDOWN_HOURS", 24, 1, 24 * 14)
    if own:
        hours = min(hours, 12)
    if mine:
        last = dt.datetime.fromisoformat(mine[-1]["at"])
        if at - last < dt.timedelta(hours=hours):
            return f"cooldown ({hours} h) until {(last + dt.timedelta(hours=hours)):%d %b %H:%M}"
    return None


def publish(dry_run=False, only=None, at=None, slot=None, call=tg.tg_call):
    at = at or dt.datetime.now()
    reg = tg.load_registry()
    log = gs.load_json(tg.DIR / "publish-log.json", [])
    results = []

    def record(u, result, **kw):
        e = tg.append_log("publish-log.json", {"at": at.isoformat(timespec="seconds"), "username": u,
                                               "result": result, "slot": slot, **kw})
        log.append(e)
        results.append(e)
        gs.log(NAME, f"@{u}: {result} {kw.get('link') or kw.get('reason', '')}")

    if gs.env("ENABLE_TELEGRAM_PROMOTION") != "1" and not dry_run:
        gs.log(NAME, "promotion disabled (ENABLE_TELEGRAM_PROMOTION is off); nothing posted")
        return [{"result": "blocked", "reason": "ENABLE_TELEGRAM_PROMOTION is off"}]
    global_cap = _int("TELEGRAM_PROMO_DAILY_CAP", 5, 0, 50)
    stats = tg.channel_stats(reg)
    own = sorted(tg.own_channels() - {"goingsocial"}) or ["goingsocial"]
    targets = [(u, reg[u], False) for u in sorted(reg, key=lambda k: -tg.priority(reg[k], stats))
               if reg[u].get("status") == "approved_for_publishing" and u not in tg.own_channels()]
    work = dict(reg)  # own channel is handled here only; it is never stored in the partner registry
    if _int("TELEGRAM_PROMO_OWN_DAILY", 1, 0, 2) > 0:
        own_u = own[0]
        work[own_u] = tg.new_channel(own_u, title="Going Social Deals", source="own")
        targets.append((own_u, work[own_u], True))
    exclude = tg.posted_today_keys(at.date())
    for u, ch, is_own in targets:
        if only and u != tg.norm(only):
            continue
        if sum(1 for e in published_entries(log) if e["at"][:10] == str(at.date())) >= global_cap:
            record(u, "blocked", reason=f"global daily cap reached ({global_cap})")
            break
        why = gate(u, ch, log, at, own=is_own)
        if why:
            record(u, "blocked", reason=why)
            continue
        if not is_own:
            perm = tg.check_permissions(u, reg, call) if not dry_run else {"ok": True}
            if not perm.get("ok"):
                record(u, "blocked", reason=f"bot is not an admin with Post messages ({perm.get('status')})")
                continue
        text = tg.make_draft(u, work, exclude_keys=exclude)
        if not text:
            record(u, "blocked", reason="no non-repeating draft available")
            continue
        did = tg.save_draft(u, text, status="dry-run" if dry_run else "draft")
        if dry_run:
            results.append({"username": u, "result": "dry-run", "draft_id": did, "text": text})
            continue
        if is_own:  # our channel: shares the channel-wide daily cap with product and coupon posts
            import telegram_cap
            try:
                telegram_cap.claim("promo", did, today=at.date())
            except telegram_cap.CapReached as e:
                record(u, "blocked", reason=str(e))
                continue
        try:
            res = call("sendMessage", {"chat_id": f"@{u}", "text": text, "parse_mode": "HTML",
                                       "link_preview_options": {"is_disabled": False, "prefer_large_media": True,
                                                                "url": tg.tracked_url(u, "/", (ch.get("approval") or {}).get("campaign"))}})
            mid = res.get("message_id")
            uname = (res.get("chat") or {}).get("username") or u
            if not mid:
                raise tg.TgError("NO_ID", "Telegram response had no message_id")
            record(u, "published", message_id=mid, link=f"https://t.me/{uname}/{mid}", draft_id=did)
        except tg.TgError as e:
            if is_own:
                telegram_cap.release("promo", did, today=at.date())
            record(u, "failed", reason=str(e)[:200], draft_id=did)
    tg.save_registry(reg)
    return results


def slots(dry_run=False, at=None, call=tg.tg_call):
    at = at or dt.datetime.now()
    with gs.FileLock("telegram-promo"):
        ledger = gs.load_json(tg.DIR / "slot-ledger.json", {})
        key = due_slot(at, ledger)
        if not key:
            gs.log(NAME, "no promo slot due")
            return None
        if gs.env("ENABLE_TELEGRAM_PROMOTION") != "1" and not dry_run:
            gs.log(NAME, f"slot {key}: promotion disabled (ENABLE_TELEGRAM_PROMOTION is off)")
            return []
        res = publish(dry_run=dry_run, at=at, slot=key, call=call)
        if not dry_run:
            ledger[key] = {"done_at": tg.now(), "published": sum(1 for r in res if r.get("result") == "published"),
                           "blocked": sum(1 for r in res if r.get("result") == "blocked"),
                           "failed": sum(1 for r in res if r.get("result") == "failed")}
            gs.save_json(tg.DIR / "slot-ledger.json", ledger)
        return res


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["slots", "run"])
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--channel")
    ap.add_argument("--now", help="pretend time (testing), e.g. 2026-11-29T20:05")
    a = ap.parse_args(argv)
    at = dt.datetime.fromisoformat(a.now) if a.now else None
    res = slots(a.dry_run, at) if a.cmd == "slots" else publish(a.dry_run, a.channel, at)
    for r in res or []:
        print(f"{r.get('username', '-')}: {r['result']} {r.get('link') or r.get('reason') or ''}")
        if a.dry_run and r.get("text"):
            print(r["text"], "\n---")
    return 0


if __name__ == "__main__":
    sys.exit(main())
