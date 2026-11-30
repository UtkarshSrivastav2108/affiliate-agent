#!/usr/bin/env python3
"""Which Pinterest pins exist and when each one is released (read by guide_photos.py and build_feed.py).

Pinterest rewards a steady flow of FRESH pins (new image + new text) more than one pin per page, so:
  * every buying guide gets up to 3 pins: v1 = the guide title (on publish day), v2 = its first FAQ question
    (3 days later), v3 = its second FAQ question (6 days later); each with its own licensed topic photo;
  * every category / Hindi landing page gets a pin, one per day; a page gets its day once (data/seo/pin-schedule.json),
    in the order of what worked (scripts/performance_learner.py category weights; Hindi page first within a category).
A pin is only sent when it has a real, checked photo (owner rule: no text-only pins). Links carry UTM tags.

  python3 scripts/pin_plan.py        # list targets with release dates
"""
import datetime as dt
import html
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SITE = ROOT / "deals-site"
ROLL_START = dt.date(2026, 12, 1)
SCHEDULE = ROOT / "data" / "seo" / "pin-schedule.json"   # category pin -> release day, fixed once assigned
HINDI_OF = {"shiv-ji-ki-painting-aur-murti.html": "devotional.html", "car-dashboard-murti.html": "car.html",
            "ghar-sajane-ka-saman.html": "home-decor.html"}
VARIANT_GAP_DAYS = 3

# page, topic slug for guide_photos.topic_for, language, kicker, call to action
CATEGORIES = [
    ("shiv-ji-ki-painting-aur-murti.html", "shiv", "hi"),
    ("car-dashboard-murti.html", "car-dashboard", "hi"),
    ("ghar-sajane-ka-saman.html", "ghar-sajane", "hi"),
    ("devotional.html", "devotional", "en"),
    ("home-decor.html", "home-decor", "en"),
    ("car.html", "car-dashboard", "en"),
    ("home-kitchen.html", "home-kitchen", "en"),
    ("grooming.html", "grooming", "en"),
    ("fashion.html", "fashion", "en"),
    ("electronics.html", "electronics", "en"),
]


def _page_text(page, site=SITE):
    try:
        t = (site / page).read_text(encoding="utf-8")
    except OSError:
        return None, None
    h1 = re.search(r"<h1[^>]*>(.*?)</h1>", t, re.S)
    d = re.search(r'<meta name="description" content="([^"]*)"', t)
    clean = lambda s: html.unescape(re.sub(r"<[^>]+>", "", s)).strip()
    return (clean(h1.group(1)) if h1 else None), (html.unescape(d.group(1)).strip() if d else None)


def _short(text, n):
    text = " ".join((text or "").split())
    return text if len(text) <= n else text[: n - 1].rsplit(" ", 1)[0].rstrip(",;:") + "…"


def guide_targets(guides):
    out = []
    for g in guides:
        hi = g.get("lang") == "hi"
        try:
            pub = dt.date.fromisoformat(g.get("published") or str(ROLL_START))
        except ValueError:
            pub = ROLL_START
        base = {"kind": "guide", "slug": g["slug"], "lang": g.get("lang", "en"), "path": f"/guides/{g['slug']}.html",
                "topic": {"slug": g["slug"], "link_from": g.get("link_from", "")},
                "kicker": "हिंदी गाइड" if hi else "Buying guide", "cta": "पूरी गाइड पढ़ें" if hi else "Read the full guide"}
        out.append({**base, "key": g["slug"], "variant": 1, "title": g["h1"], "image_title": g["h1"],
                    "desc": g["desc"], "release": pub})
        for n, qa in enumerate((g.get("faq") or [])[:2], start=2):
            q, a = qa[0], qa[1]
            out.append({**base, "key": f"{g['slug']}--v{n}", "variant": n, "title": _short(q, 100),
                        "image_title": _short(q, 90), "desc": _short(a, 380),
                        "release": pub + dt.timedelta(days=VARIANT_GAP_DAYS * (n - 1))})
    return out


def category_targets(site=SITE, schedule=None, save=False, weights=None, today=None):
    import json
    path = Path(schedule) if schedule else SCHEDULE
    try:
        sched = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        sched = {}
    if weights is None:
        try:
            sys.path.insert(0, str(ROOT / "scripts"))
            import performance_learner as pl
            weights = pl.load().get("category_weight") or {}
        except Exception:  # noqa: BLE001
            weights = {}
    rows = []
    for i, (page, topic, lang) in enumerate(CATEGORIES):
        h1, desc = _page_text(page, site)
        if h1:
            rows.append((i, page, topic, lang, h1, desc))
    key = lambda page: "cat-" + page[:-5]
    todo = sorted((r for r in rows if key(r[1]) not in sched),
                  key=lambda r: (-float(weights.get(HINDI_OF.get(r[1], r[1]), 0) or 0), r[3] != "hi", r[0]))
    if todo:
        last = max((dt.date.fromisoformat(v) for v in sched.values()), default=ROLL_START - dt.timedelta(days=1))
        nxt = max(last + dt.timedelta(days=1), today or ROLL_START)
        for r in todo:
            sched[key(r[1])] = str(nxt)
            nxt += dt.timedelta(days=1)
        if save:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(sched, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    out = []
    for i, page, topic, lang, h1, desc in rows:
        hi = lang == "hi"
        image_title = h1 if hi else _short(re.split(r"[.:]", desc or h1)[0], 90)
        out.append({"kind": "category", "key": key(page), "slug": page[:-5], "lang": lang, "path": "/" + page,
                    "topic": {"slug": topic, "link_from": page}, "variant": 1, "title": _short(image_title, 100),
                    "image_title": image_title, "desc": _short(desc or h1, 380),
                    "kicker": "हमारी पसंद" if hi else "Our picks", "cta": "चीज़ें देखें" if hi else "See the picks",
                    "release": dt.date.fromisoformat(sched[key(page)])})
    return out


def targets(guides=None, site=SITE, save=False):
    if guides is None:
        sys.path.insert(0, str(ROOT / "scripts"))
        import guide_data
        guides = guide_data.GUIDES
    return guide_targets(guides) + category_targets(site, save=save)


if __name__ == "__main__":
    for t in targets():
        print(t["release"], t["key"], "|", t["image_title"][:60])
