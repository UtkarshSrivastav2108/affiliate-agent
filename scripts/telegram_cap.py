#!/usr/bin/env python3
"""One daily cap for everything posted to OUR Telegram channel (@goingsocial): product posts, coupon posts and
our own promo post share TELEGRAM_DAILY_CAP (default 4; the daily wallpaper, posted from the Mac at 07:30, is the fifth). Partner-channel promo posts are other channels and are
not counted here (they have their own caps in telegram_growth_publish.py).

Ledger: data/history/telegram-daily.json {"YYYY-MM-DD": [{"at", "kind", "key"}]} — committed with the other
state by the cloud job, so separate runs/jobs see the same count. claim() before sending, release() if the send
fails, so a failed API call never uses up the day's quota and a retry cannot post twice.
"""
import datetime as dt
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gs_common as gs  # noqa: E402

KEEP_DAYS = 14


class CapReached(RuntimeError):
    pass


def ledger_path():
    return gs.DATA / "history" / "telegram-daily.json"


def daily_cap(env=None):
    env = env or gs.env
    try:
        return max(0, min(50, int(env("TELEGRAM_DAILY_CAP") or gs.automation("telegram_daily_cap", 4) or 4)))
    except ValueError:
        return 4


def _load(path):
    return gs.load_json(path, {})


def count(today=None, path=None):
    today = str(today or dt.date.today())
    return len(_load(path or ledger_path()).get(today, []))


def remaining(today=None, path=None, env=None):
    return max(0, daily_cap(env) - count(today, path))


def claim(kind, key, today=None, path=None, env=None):
    """Reserve one of today's posts. Raises CapReached when the day is full."""
    path = path or ledger_path()
    day = str(today or dt.date.today())
    with gs.FileLock("telegram-cap"):
        d = _load(path)
        if len(d.get(day, [])) >= daily_cap(env):
            raise CapReached(f"Telegram daily cap reached ({daily_cap(env)} posts on {day})")
        d.setdefault(day, []).append({"at": dt.datetime.now().isoformat(timespec="seconds"), "kind": kind, "key": str(key)})
        cutoff = str((dt.date.fromisoformat(day) - dt.timedelta(days=KEEP_DAYS)))
        d = {k: v for k, v in d.items() if k >= cutoff}
        gs.save_json(path, d)


def release(kind, key, today=None, path=None):
    """Give back a claim whose send failed."""
    path = path or ledger_path()
    day = str(today or dt.date.today())
    with gs.FileLock("telegram-cap"):
        d = _load(path)
        items = d.get(day, [])
        for i in range(len(items) - 1, -1, -1):
            if items[i].get("kind") == kind and items[i].get("key") == str(key):
                items.pop(i)
                break
        gs.save_json(path, d)


def kinds_today(today=None, path=None):
    out = {}
    for e in _load(path or ledger_path()).get(str(today or dt.date.today()), []):
        out[e["kind"]] = out.get(e["kind"], 0) + 1
    return out
