#!/usr/bin/env python3
"""Research current Amazon.in / Flipkart bank & card offers (manual tool, never scheduled).

Safety: the research runs in the SAME isolated web-only Claude agent as discover_trending.py
(--tools WebSearch,WebFetch only, strict empty MCP config, no settings, temp cwd, credential-free env)
and the preflight must report exactly {WebSearch, WebFetch} or nothing runs.

Honesty: whatever the agent says, every offer is saved as status "unverified". This script then fetches
each offer's source_url ITSELF (plain HTTPS GET, no agent) and upgrades an offer to "verified" only when
  - the URL is on an official retailer/bank domain (OFFICIAL_DOMAINS), and
  - that page's text contains the bank name, the offer figure (percent or flat amount) and the
    validity end date the agent reported.
Pages that need JavaScript or block bots stay "unverified" and are never shown as active on the site.
Output: data/candidates/bank-offers-research.json (review it, then merge into data/bank-offers.json with
        --merge, which only adds/updates offers and never invents affiliate URLs).
Usage: python3 scripts/research_bank_offers.py [--no-agent] [--merge]
"""
import argparse
import datetime as dt
import html
import json
import re
import sys
import urllib.parse
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gs_common as gs  # noqa: E402
import bank_offers  # noqa: E402

NAME = "bank-offers"
OUT = gs.DATA / "candidates" / "bank-offers-research.json"
OFFICIAL_DOMAINS = (
    "amazon.in", "flipkart.com", "hdfcbank.com", "sbicard.com", "icicibank.com", "axisbank.com", "kotak.com",
    "idfcfirstbank.com", "bankofbaroda.in", "bobcard.co.in", "aubank.in", "yesbank.in", "indusind.com",
    "federalbank.co.in", "rblbank.com", "hsbc.co.in", "sc.com", "americanexpress.com", "onecard.app",
    "getonecard.app", "dbs.com", "pnbcard.in", "canarabank.com", "unionbankofindia.co.in")

PROMPT = """You are researching CURRENT bank and credit/debit-card offers for shoppers in India on Amazon.in and
Flipkart. Today is {today}. Use web search and fetch pages. Prefer OFFICIAL pages: amazon.in offer pages,
flipkart.com offer pages, and the issuing bank's own offer/T&C pages (hdfcbank.com, sbicard.com, icicibank.com,
axisbank.com, kotak.com, idfcfirstbank.com, bobcard.co.in, etc.). News/deal blogs may help you find offers,
but source_url MUST be the official page that states the terms.

Report only offers whose terms you actually read. Never guess a number or a date. If a field is not stated,
use null. Keep offer types distinct: "instant" (discount at checkout), "cashback" (credited later),
"EMI" (discount only on EMI transactions), "reward" (points/coins).

Return ONLY this, nothing else:
BEGIN_JSON
[{{"bank": "HDFC Bank", "card": "Credit cards (excluding corporate)", "retailer": "amazon" or "flipkart",
   "type": "instant|cashback|EMI|reward", "pct": 10 or null, "flat": 1000 or null, "max": 1500 or null,
   "min_txn": 5000 or null, "eligible": "what products/categories/payment modes", "valid_from": "YYYY-MM-DD" or null,
   "valid_to": "YYYY-MM-DD" or null, "exclusions": "stated exclusions" or null,
   "source_url": "https://official page you read", "quote": "short exact sentence from that page with the terms"}}]
END_JSON
At most 20 offers."""


def official(url):
    host = urllib.parse.urlparse(url or "").netloc.lower()
    return any(host == d or host.endswith("." + d) for d in OFFICIAL_DOMAINS)


def page_text(url, opener=urllib.request.urlopen):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (Macintosh) GoingSocialOfferCheck/1.0",
                                               "Accept-Language": "en-IN,en"})
    with opener(req, timeout=25) as r:
        raw = r.read(3_000_000).decode("utf-8", "replace")
    raw = re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", raw)
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", raw)))


def _date_forms(iso):
    d = dt.date.fromisoformat(iso)
    day = str(d.day)
    return {d.isoformat(), d.strftime("%d/%m/%Y"), d.strftime("%d-%m-%Y"), d.strftime("%d.%m.%Y"),
            f"{day} {d:%B} {d.year}", f"{day} {d:%b} {d.year}", f"{d:%d} {d:%B} {d.year}", f"{d:%d} {d:%b} {d.year}",
            f"{day}th {d:%B} {d.year}", f"{day}st {d:%B} {d.year}", f"{day}nd {d:%B} {d.year}", f"{day}rd {d:%B} {d.year}",
            f"{d:%B} {day}, {d.year}", f"{d:%b} {day}, {d.year}", f"{day} {d:%b}'{d:%y}", f"{day}th {d:%b}'{d:%y}"}


def confirm(offer, text):
    """Reason string if the page does NOT confirm the offer, else None."""
    low = text.lower()
    bank_word = (offer.get("bank") or "").split()[0].lower()
    if not bank_word or bank_word not in low:
        return "bank name not on the page"
    figure = offer.get("pct") if offer.get("pct") else offer.get("flat")
    if not figure:
        return "no percent/flat figure reported"
    fig = str(int(figure)) if float(figure).is_integer() else str(figure)
    if not re.search(rf"(?<![\d.]){re.escape(fig)}\s*%" if offer.get("pct") else rf"(?<![\d.,]){re.escape(fig)}(?![\d])",
                     text.replace(",", "")):
        return f"offer figure {fig} not on the page"
    if not offer.get("valid_to"):
        return "no validity end date"
    try:
        forms = _date_forms(offer["valid_to"])
    except ValueError:
        return "invalid validity date"
    if not any(f.lower() in low for f in forms):
        return f"validity date {offer['valid_to']} not on the page"
    return None


def normalise(raw, today, fetch=page_text):
    out = []
    for i, o in enumerate(raw if isinstance(raw, list) else []):
        if not isinstance(o, dict) or not o.get("bank") or not o.get("source_url"):
            continue
        t = str(o.get("type", "")).strip()
        t = {"emi": "EMI", "instant": "instant", "cashback": "cashback", "reward": "reward"}.get(t.lower(), t)
        retailer = str(o.get("retailer", "")).lower()
        rec = {
            "offer_id": re.sub(r"[^a-z0-9]+", "-", f"{retailer}-{o['bank']}-{t}-{o.get('pct') or o.get('flat')}-{o.get('valid_to')}".lower()).strip("-"),
            "bank": o["bank"], "card": o.get("card"), "retailer": retailer, "type": t,
            "pct": o.get("pct"), "flat": o.get("flat"), "max": o.get("max"), "min_txn": o.get("min_txn"),
            "eligible_variants": o.get("eligible"), "validity": {"from": o.get("valid_from"), "to": o.get("valid_to")},
            "exclusions": o.get("exclusions"), "source_url": o["source_url"], "last_verified": None,
            "status": "unverified", "affiliate_url": None, "agent_quote": (o.get("quote") or "")[:300],
            "check": None}
        if t not in bank_offers.TYPES:
            rec["check"] = f"unknown offer type {t!r}"
        elif not official(o["source_url"]):
            rec["check"] = "source is not an official retailer/bank page"
        else:
            try:
                why = confirm(o, fetch(o["source_url"]))
            except Exception as e:  # JS-only pages, bot walls, timeouts
                why = f"could not read the page ({type(e).__name__})"
            if why is None and o.get("valid_to") and o["valid_to"] < today.isoformat():
                why = "offer already expired"
                rec["status"] = "expired"
            if why is None:
                rec["status"], rec["last_verified"] = "verified", dt.datetime.now().isoformat(timespec="minutes")
            rec["check"] = why or "page states bank, figure and end date"
        out.append(rec)
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-agent", action="store_true", help="re-check the saved research file only")
    ap.add_argument("--merge", action="store_true", help="merge research into data/bank-offers.json")
    a = ap.parse_args(argv)
    today = dt.date.today()
    if a.no_agent:
        prev = gs.load_json(OUT, {"offers": []})["offers"]
        raw = [{"bank": o["bank"], "card": o["card"], "retailer": o["retailer"], "type": o["type"], "pct": o["pct"],
                "flat": o.get("flat"), "max": o["max"], "min_txn": o["min_txn"], "eligible": o["eligible_variants"],
                "valid_from": o["validity"]["from"], "valid_to": o["validity"]["to"], "exclusions": o["exclusions"],
                "source_url": o["source_url"], "quote": o.get("agent_quote")} for o in prev]
    else:
        import discover_trending as dtg
        text = dtg.run_agent(PROMPT.format(today=today), timeout=1500)  # raises if the preflight fails
        m = re.search(r"BEGIN_JSON\s*(\[.*?\])\s*END_JSON", text, re.S)
        if not m:
            gs.log(NAME, "agent returned no JSON")
            return 1
        raw = json.loads(m.group(1))
    offers = normalise(raw, today)
    gs.save_json(OUT, {"researched_at": dt.datetime.now().isoformat(timespec="minutes"), "offers": offers})
    v = sum(o["status"] == "verified" for o in offers)
    gs.log(NAME, f"{len(offers)} offers found, {v} confirmed on an official page; saved {OUT.relative_to(gs.ROOT)}")
    for o in offers:
        print(f"  [{o['status']:10}] {o['retailer']:8} {o['bank']:22} {o['type']:8} -> {o['check']}  {o['source_url']}")
    if a.merge:
        bank_offers.merge(offers)
    return 0


if __name__ == "__main__":
    sys.exit(main())
