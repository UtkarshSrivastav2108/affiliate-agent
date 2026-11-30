#!/usr/bin/env python3
"""Product notes: a short, unique buying note for every product page, so product pages can be indexed by Google.

Until a product has a note, its page stays noindex (a one-line blurb is too thin to index). With a note it gets:
"About this product" (2-3 sentences), "Good for" (2-4 points), "Check before you buy" (3-5 points, specific to the
product type) and 2-3 FAQs (visible + FAQPage JSON-LD), and goes into the sitemap.

  python3 scripts/product_notes.py run [--batch 10] [--max 20] [--dry-run]   # morning run: up to --max products a day
  python3 scripts/product_notes.py status

Writer: the Claude CLI with no tools (scripts/guide_writer.ask_claude), one call per batch. Facts about a product may
come only from its own title/listing title/blurb; everything else is general buying advice. Each note must pass
validate() (lengths, no prices/ratings/reviews/discounts/commission/guarantees/medical claims) or it is not saved.
Output: data/seo/product-notes.json {ASIN: {...}}. Fully automatic; nothing waits for approval.
"""
import argparse
import datetime as dt
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gs_common as gs  # noqa: E402
import guide_writer as gw  # noqa: E402

NAME = "product-notes"
NOTES = gs.DATA / "seo" / "product-notes.json"


def load():
    return gs.load_json(NOTES, {})


def todo(products, notes):
    """Products without a note, devotional + home first (our strongest categories), then the rest."""
    order = {"Shiva Paintings": 0, "Car Dashboard Idols": 0, "Devotional": 0, "Deity Paintings": 0, "Keychains": 1,
             "Home Decor": 1, "Home & Kitchen": 1, "Gifts & Decor": 1}
    rest = [p for p in products if p.get("asin") and p["asin"] not in notes]
    return sorted(rest, key=lambda p: (order.get(p.get("category"), 2), p["asin"]))


def prompt(batch, today):
    rows = "\n".join(json.dumps({"asin": p["asin"], "title": p["title"], "listing_title": p.get("amazon_title", ""),
                                 "category": p.get("category", ""), "blurb": p.get("blurb", "")}, ensure_ascii=False)
                     for p in batch)
    return f"""You write short buying notes for product pages on an Indian shopping site that links to Amazon India.
Readers are first-time online shoppers in India. Plain, warm Indian English. No hype words ("amazing", "must-have").

Products (one JSON object per line):
{rows}

For EACH product write:
- "summary": 2-3 sentences (150-420 characters): what it is and who it suits. Facts ONLY from its title/listing_title/blurb,
  marked "as listed" at least once.
- "good_for": 2-4 short points (each under 110 characters): situations or people it suits.
- "check": 3-5 short points (each under 140 characters): what to check on the store page before buying this TYPE of
  product (size, material, power, compatibility, care, return policy...). General, verifiable advice only.
- "faq": 2-3 [question, answer] pairs people really ask about this type of product (answers under 300 characters).

Hard rules: never mention prices, discounts, offers, ratings, stars, reviews, sales numbers, stock, delivery times,
commission or guarantees. No medical or health claims. Devotional items: describe customs as traditions, never as
results. Do not invent specifications that are not in the given text; say "check the store page" instead.
Answer with ONE JSON object only (no markdown fence): {{"ASIN": {{"summary": "...", "good_for": [...], "check": [...],
"faq": [["...", "..."]]}}, ...}} with every ASIN above as a key. Today is {today}."""


def validate(n):
    errs = []
    if not isinstance(n, dict):
        return ["not an object"]
    s = n.get("summary", "")
    if not (isinstance(s, str) and 150 <= len(s) <= 450):
        errs.append("summary length")
    gf, ck, fq = n.get("good_for"), n.get("check"), n.get("faq")
    if not (isinstance(gf, list) and 2 <= len(gf) <= 4 and all(isinstance(x, str) and 8 <= len(x) <= 130 for x in gf)):
        errs.append("good_for")
    if not (isinstance(ck, list) and 3 <= len(ck) <= 5 and all(isinstance(x, str) and 10 <= len(x) <= 170 for x in ck)):
        errs.append("check")
    if not (isinstance(fq, list) and 2 <= len(fq) <= 3 and all(isinstance(x, list) and len(x) == 2 and all(isinstance(y, str) and y for y in x)
                                                               and len(x[1]) <= 360 for x in fq)):
        errs.append("faq")
    text = gw.NEGATED.sub(" ", json.dumps(n, ensure_ascii=False))
    hit = gw.BANNED.search(text)
    if hit:
        errs.append(f"banned wording: {hit.group(0)!r}")
    return errs


def run(batch=10, max_n=20, dry_run=False, today=None, ask=None):
    today = str(today or dt.date.today())
    products = gs.load_json(gs.DATA / "products.json", [])
    notes = load()
    queue = todo(products, notes)[:max_n]
    saved, rejected = [], {}
    for i in range(0, len(queue), batch):
        part = queue[i:i + batch]
        try:
            out = gw.parse((ask or gw.ask_claude)(prompt(part, today))) or {}
        except Exception as e:  # noqa: BLE001
            gs.log(NAME, f"writer error: {str(e)[:160]}")
            continue
        for p in part:
            n = out.get(p["asin"])
            problems = validate(n)
            if problems:
                rejected[p["asin"]] = "; ".join(problems)[:160]
                continue
            n = {k: n[k] for k in ("summary", "good_for", "check", "faq")}
            n["faq"] = [list(x) for x in n["faq"]]
            n["written"] = today
            notes[p["asin"]] = n
            saved.append(p["asin"])
    if saved and not dry_run:
        gs.save_json(NOTES, notes)
    res = {"saved": len(saved), "rejected": rejected, "remaining": len(todo(products, notes)) if not dry_run else None}
    gs.log(NAME, json.dumps(res, ensure_ascii=False)[:400])
    return res


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--batch", type=int, default=10)
    r.add_argument("--max", type=int, default=20)
    r.add_argument("--dry-run", action="store_true")
    sub.add_parser("status")
    a = ap.parse_args(argv)
    if a.cmd == "status":
        products = gs.load_json(gs.DATA / "products.json", [])
        notes = load()
        print(f"{len([p for p in products if p['asin'] in notes])} of {len(products)} products have a note")
        return 0
    print(json.dumps(run(a.batch, a.max, a.dry_run), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
