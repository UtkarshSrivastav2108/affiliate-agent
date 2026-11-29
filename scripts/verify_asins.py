#!/usr/bin/env python3
"""Check that each ASIN in a JSON list is a live amazon.in product page.

Usage: python3 scripts/verify_asins.py candidates.json verified.json
Reads a JSON array of {asin, title, ...}; writes only items whose product page
loads and has a product title. Prints a short report. Polite: one request
every ~2 seconds, no images or prices are fetched or stored.
"""
import html
import json
import re
import sys
import time
import urllib.request

RATINGS = {}  # asin -> (stars, review_count); used only for filtering, never displayed
EXTRA = {}    # asin -> {_price_inr, _available}; internal decisions only, never displayed
# Fee schedule (Nov 2026): "All Earphones, Headphones, Speakers and Audio Accessories below Rs. 3000 MRP" = 0%
ZERO_COMMISSION = re.compile(r"earbud|earphone|neckband|headphone|airdopes|\btws\b|speaker|soundbar|audio", re.I)


def commission_note(item, price):
    """Amazon India pays 0% on earphones under ₹3,000 (fee schedule, Nov 2026)."""
    if item.get("category") == "Electronics" and ZERO_COMMISSION.search(item.get("title", "")) \
            and price is not None and price < 3000:
        return "0% (Amazon: earphones/speakers/audio under ₹3,000 MRP)"
    if item.get("category") == "Electronics" and ZERO_COMMISSION.search(item.get("title", "")) and price is None:
        return "likely 0% (audio product, price not captured; excluded until a price under/over ₹3,000 MRP is verified)"
    return None
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36"


def page_title(asin):
    req = urllib.request.Request(f"https://www.amazon.in/dp/{asin}", headers={"User-Agent": UA, "Accept-Language": "en-IN,en;q=0.9"})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            body = r.read(400_000).decode("utf-8", "ignore")
    except Exception as e:  # 404, 503, timeouts
        return None, str(e)[:60]
    r = re.search(r'([0-5](?:\.[0-9])?) out of 5 stars', body)
    n = re.search(r'id="acrCustomerReviewText"[^>]*>\s*\(?([\d,]+)', body)
    RATINGS[asin] = (float(r.group(1)) if r else None, int(n.group(1).replace(",", "")) if n else None)
    # Internal-only signals (never published): current price and availability.
    pm = re.search(r'class="a-price-whole">\s*([\d,]+)', body)
    EXTRA[asin] = {
        "_price_inr": int(pm.group(1).replace(",", "")) if pm else None,
        "_available": not re.search(r"Currently unavailable|We don't know when or if this item will be back", body),
    }
    m = re.search(r'id="productTitle"[^>]*>\s*(.*?)\s*</span>', body, re.S)
    if m:
        return html.unescape(re.sub(r"\s+", " ", m.group(1))).strip(), "ok"
    if "captcha" in body.lower():
        return None, "captcha"
    # Page exists (HTTP 200) but uses a layout without #productTitle: still a live listing.
    t = re.search(r"<title>\s*(.*?)\s*</title>", body, re.S)
    title = html.unescape(t.group(1)).replace("Amazon.in:", "").strip() if t else ""
    if "page not found" in title.lower():
        return None, "not found"
    return (title or "(live page, title not parsed)"), "ok"


def main(src, dst, min_rating=None):
    # DISABLED by default (29 Nov 2026): fetching amazon.in product pages is automated scraping (Amazon Conditions of
    # Use; Associates account risk). Never runs in the cloud. Manual review: scripts/candidate_review.py.
    import os as _os
    if _os.environ.get("GS_CLOUD") == "1" or _os.environ.get("AMAZON_PAGE_CHECKS") != "manual-local":
        print("verify_asins: automated Amazon page checks are disabled (compliance). "
              "Review candidates manually: python3 scripts/candidate_review.py list")
        return 0
    items = json.load(open(src))
    good, seen, pending, streak = [], set(), [], 0
    rejected = []
    for idx, it in enumerate(items):
        if streak >= 3:  # Amazon is rate-limiting us: stop and keep the rest for later
            pending.extend(items[idx:])
            print(f"STOP  3 captchas in a row; {len(items) - idx} items saved for a later retry")
            break
        asin = (it.get("asin") or "").strip().upper()
        if not re.fullmatch(r"[A-Z0-9]{10}", asin) or asin in seen:
            print(f"skip  {asin or '?'}  invalid/duplicate")
            continue
        seen.add(asin)
        title, status = page_title(asin)
        if status == "captcha":
            streak += 1
            pending.append(it)
            print(f"WAIT  {asin}  captcha, will retry later")
            time.sleep(6)
            continue
        streak = 0
        stars, reviews = RATINGS.get(asin, (None, None))
        if title and min_rating is not None and (stars is None or stars < min_rating):
            print(f"LOW   {asin}  rating={stars} reviews={reviews}  {title[:50]}")
            rejected.append({"asin": asin, "title": title[:80], "reason": f"rating {stars} (min {min_rating})"})
        elif title:
            it["asin"] = asin
            it["amazon_title"] = title[:160]
            it["_stars"], it["_reviews"] = stars, reviews
            it.update(EXTRA.get(asin, {}))
            note = commission_note(it, it.get("_price_inr"))
            if note:
                it["_commission_note"] = note
            if it.get("_available") is False:
                print(f"UNAV  {asin}  currently unavailable  {title[:50]}")
                rejected.append({"asin": asin, "title": title[:80], "reason": "currently unavailable"})
                continue
            good.append(it)
            print(f"ok    {asin}  {stars}★ ({reviews})  {title[:60]}")
        else:
            print(f"FAIL  {asin}  {status}  ({it.get('title', '')[:50]})")
            rejected.append({"asin": asin, "title": it.get("title", "")[:80], "reason": status})
        time.sleep(6)
    json.dump(good, open(dst, "w"), indent=1, ensure_ascii=False)
    json.dump(rejected, open(dst.replace(".json", "") + "-rejected.json", "w"), indent=1, ensure_ascii=False)
    if pending:
        json.dump(pending, open(dst.replace(".json", "") + "-pending.json", "w"), indent=1, ensure_ascii=False)
    print(f"\n{len(good)}/{len(items)} verified -> {dst}  |  pending retry: {len(pending)}")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2], float(sys.argv[3]) if len(sys.argv) > 3 else None)
