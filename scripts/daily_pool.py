#!/usr/bin/env python3
"""Daily publish pool: a balanced 10–20 verified products → data/pool/YYYY-MM-DD.json.

Only verified, eligible products (gs_common.eligible_products: 3.5★+, available, our link, not 0%).
Scores are kept separate and explained:
  trend_score (0-100)  from the product's recorded trend signal and how fresh it is
  deal_score  (0-100)  only from verified price drops (data/price-drops.json, PA-API); 0 otherwise
  base_score  (0-100)  commission/audience/rating score from daily_run.score (or stored _score)
  final = 0.5*base + 0.4*trend + 0.1*deal
Balance: at most 4 per category, at least 3 evergreen picks when available, cooldown: not in the pool
in the previous 3 days. Channels consume the pool (Telegram windows, website /trending, feed).
Usage: python3 scripts/daily_pool.py [--size 15] [--date YYYY-MM-DD]
"""
import argparse
import datetime as dt
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gs_common as gs  # noqa: E402

TREND_BASE = {"bestseller": 70, "google-trends": 60, "article": 50, "festival": 50, "season": 40}
PER_CATEGORY = 4
COOLDOWN_DAYS = 3


def trend_score(p, today):
    t = p.get("trend") or {}
    base = TREND_BASE.get(t.get("source"), 0)
    if not base:
        return 0
    try:
        found = dt.date.fromisoformat(str(p.get("discovered_at", ""))[:10])
        age = (today - found).days
    except ValueError:
        age = 7
    return max(0, base - 8 * max(0, age))


def deal_score(p, drops):
    d = drops.get(p.get("asin"))
    return min(100, 3 * d["pct"]) if d and p.get("price_source") == "pa-api" else 0


def base_score(p):
    if isinstance(p.get("_score"), (int, float)):
        return p["_score"]
    try:
        import daily_run
        return daily_run.score(p)
    except Exception:
        return 50


FOCUS_BOOST = 15  # revenue-sprint focus products (scripts/focus_products.py) rank higher in the daily pool


def focus_keys():
    """Keys of the current focus campaign (data/revenue/focus-latest.json), empty if none."""
    data = gs.load_json(gs.DATA / "revenue" / "focus-latest.json", {})
    return {f.get("key") for f in data.get("focus", []) if f.get("key")}


def build(products, today, recent_pool_keys, drops, size=15, focus=None):
    ok, _ = gs.eligible_products(products)
    focus = focus_keys() if focus is None else set(focus)
    rows = []
    for p in ok:
        k = gs.product_key(p)
        if k in recent_pool_keys:
            continue
        ts, ds, bs = trend_score(p, today), deal_score(p, drops), base_score(p)
        boost = FOCUS_BOOST if k in focus else 0
        rows.append({"key": k, "title": p["title"], "category": p["category"], "store": p.get("store", "amazon"),
                     "trend_score": ts, "deal_score": ds, "base_score": round(bs, 1), "focus": bool(boost),
                     "final": round(0.5 * bs + 0.4 * ts + 0.1 * ds + boost, 1),
                     "kind": "trending" if ts else ("deal" if ds else "evergreen"),
                     "trend": p.get("trend") or None})
    rows.sort(key=lambda r: -r["final"])
    pool, per_cat = [], {}
    evergreen = [r for r in rows if r["kind"] == "evergreen"]
    for r in evergreen[:3] + rows:  # guarantee a few evergreen picks, then best overall
        if len(pool) >= size or r in pool or per_cat.get(r["category"], 0) >= PER_CATEGORY:
            continue
        pool.append(r)
        per_cat[r["category"]] = per_cat.get(r["category"], 0) + 1
    pool.sort(key=lambda r: -r["final"])
    return pool


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--size", type=int, default=15)
    ap.add_argument("--date")
    a = ap.parse_args(argv)
    today = dt.date.fromisoformat(a.date) if a.date else dt.date.today()
    recent = set()
    for i in range(1, COOLDOWN_DAYS + 1):
        old = gs.load_json(gs.DATA / "pool" / f"{today - dt.timedelta(days=i)}.json", {})
        recent |= {r["key"] for r in old.get("items", [])}
    products = gs.load_json(gs.DATA / "products.json", [])
    drops = gs.load_json(gs.DATA / "price-drops.json", {})
    pool = build(products, today, recent, drops, max(10, min(20, a.size)))
    kinds = {k: sum(1 for r in pool if r["kind"] == k) for k in ("trending", "deal", "evergreen")}
    note = "" if len(pool) >= 10 else f"only {len(pool)} eligible products after cooldown/balance rules"
    gs.save_json(gs.DATA / "pool" / f"{today}.json", {"date": str(today), "size": len(pool), "mix": kinds,
                                                       "note": note, "items": pool})
    gs.log("daily-pool", f"{today}: {len(pool)} products {kinds} {note}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
