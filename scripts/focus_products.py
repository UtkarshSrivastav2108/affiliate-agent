#!/usr/bin/env python3
"""Focus campaign: the 10 products most worth pushing today, with a transparent score and a reason per factor.

Score 0-100 (not commission-only):
  demand        20  recorded trend signal / today's pool trend score (no signal -> evergreen baseline)
  social proof  20  rating above 3.5 (60%) + review volume (40%)
  commission    20  estimated commission per order (price x official category rate); unknown price -> partial
  category rate  5  official fee-schedule rate for the product's fee category
  usefulness    15  everyday, problem-solving product types score higher than pure decor
  video fit     10  products that show well in a 15-second demo (lights, gadgets, organisers, wall art)
  season        10  matches an upcoming festival/campaign (data/festivals.json) or the current month's needs
Penalties: 0% commission -> excluded; fewer than 20 reviews -10; rating under 3.8 -5; unknown price -5.
Diversity: at most 2 per category and 2 per product type.
Output: data/revenue/focus-<date>.json and data/revenue/focus-latest.json (read by daily_pool.py: +15 ranking boost).
"""
import argparse
import datetime as dt
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gs_common as gs  # noqa: E402
import revenue_common as rc  # noqa: E402

NAME = "focus"
# product types come from product_images.product_type()
EVERYDAY = {"kettle", "mixer", "chopper", "container", "tiffin", "bulb", "trimmer", "hairdryer", "powerbank", "cable",
            "shelves", "clock", "keyboard", "watch", "speaker", "doormat", "organiser", "basket", "heater", "throw",
            "shawl", "runner"}
DEVOTIONAL = {"idol", "shiva-painting", "incense", "mala", "keychain", "buddha", "painting", "showpiece"}
VIDEO = {"lights", "moonlamp", "chopper", "trimmer", "hairdryer", "mixer", "kettle", "shelves", "organiser", "wallart",
         "shiva-painting", "painting", "idol", "buddha", "watch", "powerbank", "clock", "candle", "diffuser", "frame"}
WINTER = {"heater", "throw", "shawl", "kettle"}
PER_CATEGORY, PER_TYPE, TOP = 2, 2, 10


def upcoming_categories(today):
    try:
        import campaigns
        cats = set()
        for occ in campaigns.upcoming_categories(30, on=today):
            cats |= set(occ.get("categories", []))
        return cats
    except Exception:
        return set()


def pool_trend(today):
    pool = gs.load_json(gs.DATA / "pool" / f"{today}.json", {})
    return {i.get("key"): i.get("trend_score", 0) for i in pool.get("items", [])}


def score(p, today, season_cats, trend_map, fs=None):
    """(total, factors{name: (points, reason)}, excluded_reason or None). Deterministic for the same inputs."""
    eco = rc.economics(p, fs)
    kind = rc.product_type(p)
    f = {}
    rate = eco["rate_pct"]["value"]
    if rate == 0:
        return 0.0, {}, "0% commission on this product type/price (fee schedule)"
    if p.get("_commission_note"):
        return 0.0, {}, p["_commission_note"]
    ts = trend_map.get(gs.product_key(p), 0)
    src = (p.get("trend") or {}).get("source")
    d = max(ts / 100, 0.7 if src else 0.0, 0.25)
    f["demand"] = (round(20 * d, 1), f"trend signal: {src or 'none recorded'}; pool trend score {ts}" if (src or ts)
                   else "no trend signal (evergreen baseline)")
    stars, reviews = p.get("_stars") or 0, p.get("_reviews") or 0
    sp = 0.6 * max(0.0, min(1.0, (stars - 3.5) / 1.5)) + 0.4 * min(1.0, math.log10(reviews + 1) / 4)
    f["social_proof"] = (round(20 * sp, 1), f"{stars}★ from {reviews} reviews (verified on the store)")
    comm = eco["est_commission_per_order"]["value"]
    if comm is None:
        f["commission"] = (8.0, "price unknown: partial credit")
    else:
        f["commission"] = (round(20 * min(1.0, comm / 60), 1), f"≈₹{comm:.0f}/order (estimate: price x {rate}%)")
    f["category_rate"] = (round(5 * (rate or 0) / 6.4, 1), f"{eco['fee_category']} {rate}% ({eco['fee_confidence']})")
    use = 1.0 if kind in EVERYDAY else 0.75 if kind in DEVOTIONAL else 0.55
    f["usefulness"] = (round(15 * use, 1), f"type '{kind or 'unknown'}': " +
                       ("everyday / solves a problem" if use == 1.0 else "devotional need" if use == 0.75 else "decor / nice-to-have"))
    vid = 1.0 if kind in VIDEO else 0.5
    f["video_fit"] = (10.0 * vid, "shows well in a 15-second demo" if vid == 1.0 else "harder to demo")
    seas = 1.0 if p.get("category") in season_cats else (1.0 if kind in WINTER and today.month in (11, 12, 1) else 0.0)
    f["season"] = (10.0 * seas, "matches an upcoming festival/campaign or winter need" if seas else "no seasonal hook")
    pen = []
    if reviews < 20:
        pen.append((-10, f"only {reviews} reviews"))
    if stars < 3.8:
        pen.append((-5, f"rating {stars}"))
    if comm is None:
        pen.append((-5, "unknown price"))
    if pen:
        f["penalties"] = (sum(x for x, _ in pen), "; ".join(w for _, w in pen))
    total = round(sum(v[0] for v in f.values()), 1)
    return total, f, None


def select(products, today=None, top=TOP):
    today = today or dt.date.today()
    ok, _ = gs.eligible_products(products)
    fs, seasons, trends = rc.fee_schedule(), upcoming_categories(today), pool_trend(today)
    scored, excluded = [], []
    for p in ok:
        total, factors, why = score(p, today, seasons, trends, fs)
        if why:
            excluded.append({"key": gs.product_key(p), "title": p["title"][:80], "reason": why})
            continue
        scored.append((total, p, factors))
    scored.sort(key=lambda x: (-x[0], gs.product_key(x[1])))
    picked, per_cat, per_type = [], {}, {}
    for total, p, factors in scored:
        kind = rc.product_type(p)
        if per_cat.get(p["category"], 0) >= PER_CATEGORY or per_type.get(kind, 0) >= PER_TYPE:
            continue
        picked.append({"key": gs.product_key(p), "title": p["title"], "category": p["category"], "type": kind,
                       "score": total, "factors": {k: {"points": v[0], "reason": v[1]} for k, v in factors.items()},
                       "economics": rc.economics(p, fs), "link": gs.affiliate_link(p, "web")})
        per_cat[p["category"]] = per_cat.get(p["category"], 0) + 1
        per_type[kind] = per_type.get(kind, 0) + 1
        if len(picked) >= top:
            break
    return picked, excluded


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--top", type=int, default=TOP)
    a = ap.parse_args(argv)
    today = dt.date.today()
    picked, excluded = select(gs.load_json(gs.DATA / "products.json", []), today, a.top)
    out = {"date": str(today), "method": __doc__.split("Output:")[0].strip(), "focus": picked, "excluded": excluded}
    gs.save_json(gs.DATA / "revenue" / f"focus-{today}.json", out)
    gs.save_json(gs.DATA / "revenue" / "focus-latest.json", out)
    gs.log(NAME, f"focus campaign: {len(picked)} products (excluded {len(excluded)}) -> data/revenue/focus-{today}.json")
    return 0


if __name__ == "__main__":
    sys.exit(main())
