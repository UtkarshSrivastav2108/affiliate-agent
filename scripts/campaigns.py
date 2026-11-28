#!/usr/bin/env python3
"""Campaign engine + festival & retail-sale intelligence (one system).

Data: data/festivals.json (calendar), data/retailer-sales.json (sale events with confidence),
data/campaigns.json (campaigns over the shared offer database), data/catalog.json (offers),
data/products.json (verified products, consumed by the live site/feed/Telegram poster),
data/history/publish-log.json (what was published where: cooldowns + duplicate detection),
data/performance.json (optional, real clicks/orders/commission per product from network reports).

Rules: dates/discounts are never invented. Festival dates: verified / reported / predicted. Sales:
confirmed / reported / expected / historical_pattern / cancelled / completed — only confirmed or reported
sales with a start date can be "active". Prices: null unless from an authorized source (PA-API / network
feed), so no discounts are shown today.

CLI:
  python3 scripts/campaigns.py status            # campaigns with computed status + product counts
  python3 scripts/campaigns.py report            # opportunity report (markdown) to stdout
  python3 scripts/campaigns.py annotate          # write offer/campaign fields into data/catalog.json
  python3 scripts/campaigns.py queue --channel telegram [--count 6]   # prepare-only, cooldown-aware picks
  python3 scripts/campaigns.py timeline <campaign_id>
  python3 scripts/campaigns.py upcoming --days 30   # JSON: occasions in the next N days -> categories
Library: campaigns.upcoming_categories(days) for other modules (trending discovery, daily pool).
"""
import argparse
import datetime as dt
import hashlib
import json
import math
import sys
import urllib.parse
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gs_common as gs  # noqa: E402

AUTH_PRICE_SOURCES = {"pa-api", "network-feed"}
SALE_ACTIVE_OK = {"confirmed", "reported"}
PREP = [(-60, "Research: confirm event, map categories, configure campaign"),
        (-30, "Select products, keywords and gather price history (authorized sources only)"),
        (-14, "Build landing page + Pinterest / Telegram / Shorts drafts (only from verified offers)"),
        (-7, "Verify the official announcement and every affiliate link"),
        (-3, "Re-check availability; remove unavailable or 0%-commission items"),
        (0, "Event live: publish within daily limits; monitor clicks and errors"),
        (1, "Post-event report: clicks, orders, commission, EPC (real data only)")]


def today():
    return dt.date.today()


def d(s):
    return dt.date.fromisoformat(s) if isinstance(s, str) and s else s


def load(name, default):
    return gs.load_json(gs.DATA / name, default)


# ------------------------------------------------------------------ calendar maths

def nth_weekday(year, month, weekday, n):
    first = dt.date(year, month, 1)
    return first + dt.timedelta(days=(weekday - first.weekday()) % 7 + 7 * (n - 1))


def easter(year):
    """Gregorian Easter (anonymous algorithm)."""
    a, b, c = year % 19, year // 100, year % 100
    dd, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - dd - g + 15) % 30
    i, k = c // 4, c % 4
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    month = (h + l - 7 * m + 114) // 31
    day = ((h + l - 7 * m + 114) % 31) + 1
    return dt.date(year, month, day)


def occurrences(year, data=None):
    """All calendar events for a year: fixed + rule-based (computed), dated (per-year, sourced), seasons."""
    data = data or load("festivals.json", {})
    srcs = data.get("sources", {})
    out = []
    for f in data.get("fixed", []):
        out.append({**f, "date": dt.date(year, f["month"], f["day"]), "status": "fixed", "source_url": None})
    for r in data.get("rules", []):
        if r["rule"] == "nth_weekday":
            day = nth_weekday(year, r["month"], r["weekday"], r["n"])
        elif r["rule"] == "day_after_nth_weekday":
            day = nth_weekday(year, r["month"], r["weekday"], r["n"]) + dt.timedelta(days=r["offset"])
        elif r["rule"] == "easter":
            day = easter(year) + dt.timedelta(days=r["offset"])
        else:
            continue
        out.append({**r, "date": day, "status": "computed", "source_url": None})
    for e in data.get("dated", []):
        if e.get("date") and d(e["date"]).year == year:
            src = srcs.get(e.get("source") or "", {})
            out.append({**e, "date": d(e["date"]), "end": d(e.get("end")), "source_url": src.get("url"), "source_title": src.get("title")})
    for s in data.get("seasons", []):
        sm, sd = map(int, s["start_md"].split("-"))
        em, ed = map(int, s["end_md"].split("-"))
        start = dt.date(year, sm, sd)
        end = dt.date(year + (1 if (em, ed) < (sm, sd) else 0), em, ed)
        out.append({**s, "date": start, "end": end, "season": True, "source_url": None})
    return sorted(out, key=lambda x: x["date"])


def calendar_between(start, end, data=None):
    evs = []
    for y in range(start.year, end.year + 1):
        evs += [e for e in occurrences(y, data) if start <= e["date"] <= end or (e.get("end") and start <= e["end"] and e["date"] <= end)]
    return sorted(evs, key=lambda x: x["date"])


def find_event(festival_id, year, data=None):
    return next((e for e in occurrences(year, data) if e["id"] == festival_id), None)


# ------------------------------------------------------------------ sales

def sale_status(s, on=None):
    on = on or today()
    conf = s.get("confidence")
    if conf == "cancelled":
        return "cancelled"
    start, end, exp_end = d(s.get("start")), d(s.get("end")), d(s.get("expected_end"))
    if conf == "completed" or (end and end < on):
        return "completed"
    if not start:
        return "unscheduled"            # expected / historical pattern: no dates to act on
    if start > on:
        return "upcoming"
    if conf not in SALE_ACTIVE_OK:
        return "unconfirmed"
    if end and start <= on <= end:
        return "active"
    if not end:                         # start reported, end not announced
        return "active" if (exp_end and on <= exp_end) else "likely_ended"
    return "completed"


def sales(on=None):
    on = on or today()
    return [{**s, "status": sale_status(s, on)} for s in load("retailer-sales.json", {}).get("sales", [])]


# ------------------------------------------------------------------ campaigns

def campaign_status(c, on=None, sale_map=None, data=None):
    on = on or today()
    if c.get("status_override"):
        return c["status_override"]
    kind = c.get("kind")
    if kind == "evergreen":
        return "active"
    if kind == "retail_sale":
        s = (sale_map or {s["id"]: s for s in sales(on)}).get(c.get("sale_id"))
        if not s:
            return "paused"
        return {"active": "active", "upcoming": "upcoming", "unscheduled": "upcoming", "unconfirmed": "upcoming",
                "completed": "expired", "likely_ended": "expired", "cancelled": "expired"}[s["status"]]
    if kind == "festival":
        ev = find_event(c["festival_id"], c.get("year", on.year), data)
        if not ev or not ev.get("date"):
            return "upcoming"
        start = ev["date"] - dt.timedelta(days=c.get("window_days_before", 0))
        end = ev.get("end") or ev["date"]
        if on < start:
            return "upcoming"
        return "active" if on <= end else "expired"
    return "paused"


def campaigns(on=None):
    on = on or today()
    cfg = load("campaigns.json", {})
    smap = {s["id"]: s for s in sales(on)}
    fdata = load("festivals.json", {})
    out = []
    for c in cfg.get("campaigns", []):
        c = {**cfg.get("defaults", {}), **c}
        c["status"] = campaign_status(c, on, smap, fdata)
        if c.get("sale_id"):
            c["sale"] = smap.get(c["sale_id"])
        if c.get("festival_id"):
            c["event"] = find_event(c["festival_id"], c.get("year", on.year), fdata)
        out.append(c)
    return out


def store_of(p):
    return p.get("store", "amazon")


def products_for(c, products=None):
    products = products if products is not None else load("products.json", [])
    ok, _ = gs.eligible_products(products)
    return [p for p in ok if p.get("category") in c.get("categories", []) and store_of(p) in c.get("retailers", [])]


def campaign_tag(c):
    """Optional per-campaign Amazon tracking ID (AMAZON_TAG_<ID>), else the website tag."""
    key = "AMAZON_TAG_" + c["id"].upper().replace("-", "_")
    return gs.env(key) or gs.amazon_tag("web")


# ------------------------------------------------------------------ offers: identity, discount, verification, score

def identity(p):
    if p.get("asin"):
        return "amzn:" + p["asin"].upper()
    u = urllib.parse.urlparse(p.get("product_url") or p.get("url") or "")
    return "url:" + (u.netloc.lower().removeprefix("www.") + u.path.rstrip("/")).lower()


def find_duplicates(products):
    seen, dups = {}, []
    for p in products:
        i = identity(p)
        if i in seen:
            dups.append((seen[i], gs.product_key(p), i))
        else:
            seen[i] = gs.product_key(p)
    return dups


def verified_discount(current, reference, current_source, reference_source):
    """Percentage only when BOTH prices come from authorized sources and reference > current > 0."""
    if current_source not in AUTH_PRICE_SOURCES or reference_source not in AUTH_PRICE_SOURCES:
        return None
    if not (isinstance(current, (int, float)) and isinstance(reference, (int, float))) or current <= 0 or reference <= current:
        return None
    return round((reference - current) / reference * 100)


def offer_issues(o, on=None):
    """Reasons an offer must NOT be published as a deal (empty list = OK)."""
    on = on or today()
    issues = []
    if o.get("status") not in ("verified", "approved", "published"):
        issues.append("not verified")
    if o.get("availability") is False:
        issues.append("unavailable")
    if not gs.is_our_link(o.get("affiliate_url")):
        issues.append("affiliate link missing or not ours")
    if o.get("discount_pct") is not None and verified_discount(o.get("price_current"), o.get("price_original"),
                                                               o.get("price_source"), o.get("price_original_source")) is None:
        issues.append("discount without two verified prices")
    if o.get("expiry") and d(o["expiry"]) < on:
        issues.append("offer expired")
    if o.get("commission_note"):
        issues.append(o["commission_note"])
    return issues


def performance():
    return load("performance.json", {})


def score_offer(p, c=None, perf=None):
    """Base score from daily_run.score (commission, audience, social proof, price band) +
    campaign priority + festival relevance + real performance (EPC) when it exists."""
    from daily_run import score as base_score
    s = base_score(p)
    if c:
        s += c.get("priority", 0) * 0.1
    pr = (perf if perf is not None else performance()).get(gs.product_key(p))
    if pr and pr.get("clicks"):
        epc = (pr.get("commission") or 0) / pr["clicks"]
        s += min(20, epc * 10)          # proven earners rise; capped
    return round(s, 1)


# ------------------------------------------------------------------ cooldowns + duplicate detection

def publish_log():
    return load("history/publish-log.json", [])


def content_hash(text):
    return hashlib.sha1(" ".join((text or "").lower().split()).encode()).hexdigest()[:16]


def can_publish(channel, product_key, campaign_id, url, text, log, now, cfg):
    """Return (ok, reason). Product-, campaign- and channel-level cooldowns, daily limits,
    duplicate URL / product / content detection."""
    cd = cfg.get("cooldown_days", {})
    limits = cfg.get("daily_limits", {})
    ch = [e for e in log if e["channel"] == channel]
    tday = now.date().isoformat()
    for e in ch:
        at = dt.datetime.fromisoformat(e["at"])
        if e["product"] == product_key and now - at < dt.timedelta(days=cd.get("product", 7)):
            return False, "product cooldown"
        if url and e.get("url") == url and now - at < dt.timedelta(days=cd.get("product", 7)):
            return False, "duplicate URL"
        if text and e.get("hash") == content_hash(text):
            return False, "duplicate content"
        if campaign_id and e.get("campaign") == campaign_id and cd.get("campaign") and now - at < dt.timedelta(days=cd["campaign"]):
            return False, "campaign cooldown"
    recent = [dt.datetime.fromisoformat(e["at"]) for e in ch]
    if recent and now - max(recent) < dt.timedelta(hours=cd.get("channel_hours", 0)) and cd.get("channel_hours"):
        return False, "channel gap"
    if sum(1 for e in ch if e["at"].startswith(tday)) >= limits.get(channel, 10 ** 6):
        return False, "channel daily limit"
    return True, "ok"


def record_publish(channel, product_key, campaign_id, url, text, at=None):
    log = publish_log()
    log.append({"channel": channel, "product": product_key, "campaign": campaign_id, "url": url,
                "hash": content_hash(text), "at": (at or dt.datetime.now()).isoformat(timespec="seconds")})
    gs.save_json(gs.DATA / "history" / "publish-log.json", log[-5000:])


def select(channel, count, on=None, now=None, products=None, exclude=None, log=None):
    """Pick up to `count` products for a channel across ACTIVE campaigns: highest-priority first,
    round-robin so no campaign takes everything (per-campaign cap = its daily limit for the channel),
    skipping anything blocked by cooldowns/duplicates. Prepare-only: nothing is sent or recorded."""
    on = on or today()
    now = now or dt.datetime.combine(on, dt.time(9))
    cfg = load("campaigns.json", {}).get("defaults", {})
    log = publish_log() if log is None else log
    exclude = set(exclude or [])
    perf = performance()
    active = sorted([c for c in campaigns(on) if c["status"] == "active" and channel in c.get("channels", [])],
                    key=lambda c: -c.get("priority", 0))
    pools = {c["id"]: sorted(products_for(c, products), key=lambda p: -score_offer(p, c, perf)) for c in active}
    picked, used, taken = [], set(), {c["id"]: 0 for c in active}
    while len(picked) < count and any(pools.values()):
        progressed = False
        for c in active:
            pool, cap = pools[c["id"]], c.get("daily_limits", {}).get(channel, count)
            while pool and taken[c["id"]] < cap:
                p = pool.pop(0)
                k = gs.product_key(p)
                if k in used or k in exclude:
                    continue
                ok, why = can_publish(channel, k, c["id"], gs.affiliate_link(p, channel), None, log, now, cfg)
                if not ok:
                    continue
                picked.append({"campaign": c["id"], "product": k, "title": p["title"], "category": p["category"],
                               "score": score_offer(p, c, perf)})
                used.add(k)
                taken[c["id"]] += 1
                progressed = True
                break
            if len(picked) >= count:
                break
        if not progressed:
            break
    return picked


# ------------------------------------------------------------------ preparation timeline + upcoming

def prep_timeline(event_date, on=None, verified_products=0):
    on = on or today()
    tasks = []
    for off, task in PREP:
        due = event_date + dt.timedelta(days=off)
        state = "done/past" if due < on else ("due today" if due == on else "upcoming")
        blocked = verified_products == 0 and off in (-14, 0)
        tasks.append({"t": f"T{off:+d}" if off else "T0", "due": due.isoformat(), "task": task, "state": state,
                      "blocked": "no verified offers yet" if blocked else None})
    return tasks


def upcoming(on=None, horizon=90):
    on = on or today()
    end = on + dt.timedelta(days=horizon)
    evs = [e for e in calendar_between(on, end) if not e.get("season") and (e.get("end") or e["date"]) >= on]
    future = [e for e in calendar_between(on, on + dt.timedelta(days=400)) if not e.get("season") and e["date"] >= on]
    sl = sales(on)
    confirmed = sorted([s for s in sl if s["confidence"] in SALE_ACTIVE_OK and s["status"] in ("upcoming", "active")],
                       key=lambda s: s.get("start") or "9999")
    expected = [s for s in sl if s["confidence"] in ("expected", "historical_pattern") and s["status"] in ("unscheduled", "upcoming")]
    camps = campaigns(on)
    deadlines = []
    for c in camps:
        ev_date = (c.get("event") or {}).get("date") or d((c.get("sale") or {}).get("start"))
        if not ev_date or c["status"] in ("expired", "paused", "completed") or not c.get("channels"):
            continue  # tracking-only campaigns (no channels) have no prep work
        n = len(products_for(c))
        for t in prep_timeline(ev_date, on, n):
            if t["state"] != "done/past":
                deadlines.append({**t, "campaign": c["id"]})
    deadlines.sort(key=lambda t: t["due"])
    days = lambda x: (x - on).days
    nxt = lambda pred: next((e for e in future if pred(e)), None)
    return {"today": on.isoformat(), "festivals_90d": evs,
            "next_festival": nxt(lambda e: e.get("type") in ("religious",) or e.get("religion")),
            "next_shopping_event": nxt(lambda e: e.get("shopping") or e.get("major")),
            "next_confirmed_sale": confirmed[0] if confirmed else None,
            "next_expected_sales": expected[:5], "next_prep_deadline": deadlines[0] if deadlines else None,
            "deadlines": deadlines[:10], "campaigns": camps, "sales": sl, "days": days}


def upcoming_categories(days=30, on=None):
    """Public helper for other modules (trending discovery / daily pool): occasions in the next `days`
    with their mapped catalogue categories. Status tells how certain the date is."""
    on = on or today()
    out = []
    for e in calendar_between(on, on + dt.timedelta(days=days)):
        if (e.get("end") or e["date"]) < on:
            continue
        out.append({"id": e["id"], "name": e["name"], "date": e["date"].isoformat(),
                    "end": e["end"].isoformat() if e.get("end") else None, "days": (e["date"] - on).days,
                    "status": e.get("status"), "season": bool(e.get("season")), "categories": e.get("categories", [])})
    return out


# ------------------------------------------------------------------ offer database annotation

def annotate():
    """Add offer + campaign fields to catalog records (single source of truth). Idempotent."""
    import catalog as catmod
    cat = catmod.load()
    products = load("products.json", [])
    by_key = {gs.product_key(p): p for p in products}
    camps = campaigns()
    log = publish_log()
    perf = performance()
    membership = {}
    for c in camps:
        for p in products_for(c, products):
            membership.setdefault(gs.product_key(p), []).append(c["id"])
    changed = 0
    for k, rec in cat.items():
        p = by_key.get(k, {})
        last_pub = dict(rec.get("channels", {}))
        for e in log:
            if e["product"] == k:
                last_pub[e["channel"]] = max(last_pub.get(e["channel"], ""), e["at"])
        pr = perf.get(k, {})
        offer = {
            "offer_id": identity(p) if p else ("url:" + k if not k.startswith("B0") else "amzn:" + k),
            "name": rec.get("title"), "category": rec.get("category"),
            "retailer": {"amazon": "Amazon India", "wishlink": "Amazon India (via Wishlink)", "meesho": "Meesho",
                         "flipkart": "Flipkart"}.get(rec.get("store") or "", rec.get("store")),
            "affiliate_source": {"amazon": "amazon-associates", "wishlink": "wishlink", "meesho": "earnkaro",
                                 "flipkart": "earnkaro"}.get(rec.get("store") or ""),
            "affiliate_url": gs.affiliate_link(p, "web") if p else None,
            "source_url": (f"https://www.amazon.in/dp/{p['asin']}" if p.get("asin") else p.get("product_url") or (k if k.startswith("http") else None)),
            "price_current": p.get("price_inr") if p.get("price_source") in AUTH_PRICE_SOURCES else None,
            "price_source": p.get("price_source") if p.get("price_source") in AUTH_PRICE_SOURCES else "unavailable (PA-API locked; page prices are internal only)",
            "price_original": None, "price_original_source": None, "discount_pct": None,
            "rating": rec.get("stars"), "review_count": p.get("_reviews"),
            "availability": p.get("_available", True if rec.get("status") in ("verified", "published") else None),
            "verified_at": rec.get("verified_at"), "expiry": None,
            "campaign_ids": sorted(membership.get(k, [])),
            "content_status": {ch: "published" for ch in last_pub} or "none",
            "last_published_at": last_pub,
            "clicks": pr.get("clicks"), "orders": pr.get("orders"), "commission": pr.get("commission"),
            "commission_note": p.get("_commission_note"),
        }
        if rec.get("offer") != offer:
            rec["offer"] = offer
            changed += 1
    catmod.save(cat)
    dups = find_duplicates(products)
    return changed, dups


# ------------------------------------------------------------------ opportunity report

def report_lines(on=None):
    on = on or today()
    u = upcoming(on)
    days = u["days"]
    L = [f"## Goingsocial Opportunity Report ({u['today']})", ""]
    nf, ns = u["next_festival"], u["next_shopping_event"]
    if nf:
        L.append(f"- **Next festival:** {nf['name']} on {nf['date']} ({days(nf['date'])} days, {nf.get('status')})")
    if ns:
        L.append(f"- **Next shopping event:** {ns['name']} on {ns['date']} ({days(ns['date'])} days, {ns.get('status')})")
    cs = u["next_confirmed_sale"]
    L.append(f"- **Next confirmed/reported sale:** " + (f"{cs['name']} ({cs['retailer']}) start {cs.get('start') or '?'}, "
             f"end {cs.get('end') or 'not announced'}, {cs['confidence']}, status {cs['status']}" if cs else "none on record"))
    np_ = u["next_prep_deadline"]
    if np_:
        L.append(f"- **Next prep deadline:** {np_['due']} ({np_['t']}) {np_['campaign']}: {np_['task']}" + (f" — blocked: {np_['blocked']}" if np_.get("blocked") else ""))
    L += ["", "### Festivals & occasions, next 90 days", "", "| Date | Event | Days | Status | Our categories |", "|---|---|---|---|---|"]
    for e in u["festivals_90d"]:
        L.append(f"| {e['date']} | {e['name']} | {days(e['date'])} | {e.get('status')} | {', '.join(e.get('categories', [])[:4]) or '-'} |")
    L += ["", "### Retail sales: confirmed/reported vs expected (kept separate)", "", "**Confirmed / reported (dates from a source):**", ""]
    rep = [s for s in u["sales"] if s["confidence"] in SALE_ACTIVE_OK]
    L += [f"- {s['name']} — {s['retailer']}: {s.get('start') or '?'} → {s.get('end') or 'end not announced'} · {s['confidence']} · **{s['status']}** · [source]({s['source_url']})" for s in rep] or ["- none"]
    L += ["", "**Expected / historical pattern (NOT confirmed — no dates promised):**", ""]
    L += [f"- {s['name']} — {s['retailer']}: {s.get('expected_window', 'window unknown')} · {s['confidence']}" for s in u["sales"] if s["confidence"] in ("expected", "historical_pattern")][:12]
    new = [s for s in u["sales"] if s.get("last_verified") == u["today"] and s["confidence"] in SALE_ACTIVE_OK]
    L += ["", f"**Newly checked today:** {', '.join(s['name'] for s in new) or 'none'}", ""]
    L += ["### Campaigns", "", "| Campaign | Status | Priority | Verified products | Page |", "|---|---|---|---|---|"]
    for c in u["campaigns"]:
        L.append(f"| {c['name']} | {c['status']} | {c.get('priority')} | {len(products_for(c))} | {c.get('page') or '-'} |")
    L += ["", "### Prep deadlines", ""]
    L += [f"- {t['due']} {t['t']} · {t['campaign']}: {t['task']}" + (f" (blocked: {t['blocked']})" if t.get("blocked") else "") for t in u["deadlines"]] or ["- none"]
    # offers needing work
    cat = load("catalog.json", {})
    reverify = [r for r in cat.values() if r.get("status") in ("verified", "published") and r.get("verified_at")
                and (on - d(str(r["verified_at"])[:10])).days > 14]
    expired = [r for r in cat.values() if r.get("status") == "expired"]
    L += ["", "### Offers", "", f"- Need re-verification (>14 days old): {len(reverify)}",
          f"- Expired / unavailable: {len(expired)}",
          f"- Telegram posts made before verification: {sum(1 for r in cat.values() if r.get('published_unverified'))}"]
    perf = performance()
    if perf:
        clicks = sum(v.get("clicks", 0) for v in perf.values())
        orders = sum(v.get("orders", 0) for v in perf.values())
        comm = sum(v.get("commission", 0) for v in perf.values())
        L += ["", f"### Revenue (real reports only)", "", f"- Clicks {clicks} · orders {orders} · commission ₹{comm:,.0f} · "
              f"conversion {orders / clicks * 100 if clicks else 0:.2f}% · EPC ₹{comm / clicks if clicks else 0:.2f}"]
    else:
        L += ["", "### Revenue (real reports only)", "", "- No product-level performance data yet (needs channel tracking IDs + network reports). Totals: `python3 scripts/earnings_report.py`."]
    act = [c for c in u["campaigns"] if c["status"] == "active" and c.get("page")]
    best = max(act, key=lambda c: (c.get("priority", 0), len(products_for(c))), default=None)
    L += ["", f"- **Best campaign right now (by priority × verified offers; no sales data yet):** {best['name'] if best else 'none'}"]
    rec = []
    if np_:
        rec.append(f"{np_['task']} for {np_['campaign']} by {np_['due']}")
    rec.append("Create Amazon channel tracking IDs so campaigns get real click/order data")
    L += ["- **Recommended next action:** " + "; ".join(rec), ""]
    return L


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["status", "report", "annotate", "queue", "timeline", "upcoming"])
    ap.add_argument("--days", type=int, default=30)
    ap.add_argument("arg", nargs="?")
    ap.add_argument("--channel", default="telegram")
    ap.add_argument("--count", type=int, default=6)
    a = ap.parse_args(argv)
    if a.cmd == "status":
        for c in campaigns():
            print(f"{c['status']:9} p{c.get('priority', 0):<3} {len(products_for(c)):>3} products  {c['id']}")
    elif a.cmd == "report":
        print("\n".join(report_lines()))
    elif a.cmd == "annotate":
        changed, dups = annotate()
        print(f"catalog offers annotated: {changed} changed; duplicates: {len(dups)}")
        for x in dups:
            print("  duplicate:", x)
    elif a.cmd == "queue":
        posted = set(load("posted.json", [])) if a.channel == "telegram" else set()
        picks = select(a.channel, a.count, exclude=posted)
        out = {"date": today().isoformat(), "channel": a.channel, "status": "prepared (not sent)", "picks": picks}
        gs.save_json(gs.DATA / "queues" / f"campaign-{a.channel}-{today().isoformat()}.json", out)
        print(f"campaign queue ({a.channel}): {len(picks)} picks prepared, nothing sent")
        for p in picks:
            print(f"  [{p['campaign']}] {p['title'][:60]} (score {p['score']})")
    elif a.cmd == "upcoming":
        print(json.dumps(upcoming_categories(a.days), indent=1, ensure_ascii=False))
    elif a.cmd == "timeline":
        c = next((c for c in campaigns() if c["id"] == a.arg), None)
        if not c:
            raise SystemExit("unknown campaign")
        ev = (c.get("event") or {}).get("date") or d((c.get("sale") or {}).get("start"))
        if not ev:
            raise SystemExit("no confirmed date for this campaign yet")
        for t in prep_timeline(ev, verified_products=len(products_for(c))):
            print(f"{t['due']} {t['t']:>4} {t['state']:10} {t['task']}" + (f"  [blocked: {t['blocked']}]" if t["blocked"] else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
