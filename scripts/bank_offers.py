#!/usr/bin/env python3
"""Bank / card offers for the bank offer calculator (data/bank-offers.json).

Record fields (one per offer):
  offer_id, bank, card, retailer ("amazon"|"flipkart"|...), type ("instant"|"cashback"|"EMI"|"reward", kept distinct),
  pct (percent or null), flat (flat rupee amount or null; optional extension for "flat ₹X off"), max (cap or null),
  min_txn (minimum order or null), eligible_variants (text), validity {"from","to"} (YYYY-MM-DD),
  exclusions (text), source_url (official retailer/bank page), last_verified (ISO time or null),
  status ("verified"|"unverified"|"expired"), affiliate_url (null unless the owner supplies one).

Publishing rule: an offer is shown as active only if status == "verified", it has a source_url, last_verified and a
validity end date, and that date is not in the past. Everything else is hidden from the calculator.
Ranking is by the shopper's calculated saving for the amount they enter, never by commission.
"""
import datetime as dt
import html
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gs_common as gs  # noqa: E402

TYPES = ("instant", "cashback", "EMI", "reward")
STATUSES = ("verified", "unverified", "expired")
TYPE_LABEL = {"instant": "Instant discount", "cashback": "Cashback (credited later)",
              "EMI": "Instant discount on EMI only", "reward": "Reward points"}
TYPE_ORDER = {"instant": 0, "EMI": 1, "cashback": 2, "reward": 3}  # tie-break only: money at checkout first
START, END = "<!-- BANK_OFFERS:START -->", "<!-- BANK_OFFERS:END -->"
DISCLOSURE = ("Some links on this page may be affiliate links. We may earn a commission if you apply or purchase "
              "through them, at no additional cost to you.")


def path():
    return gs.DATA / "bank-offers.json"


def load():
    data = gs.load_json(path(), {"offers": []})
    return data.get("offers", []) if isinstance(data, dict) else data


def _date(s):
    try:
        return dt.date.fromisoformat(str(s)[:10])
    except (TypeError, ValueError):
        return None


def effective_status(o, today):
    end = _date((o.get("validity") or {}).get("to"))
    if end and end < today:
        return "expired"
    return o.get("status") if o.get("status") in STATUSES else "unverified"


def publish_reason(o, today):
    """None if the offer may be shown as active, else why not."""
    st = effective_status(o, today)
    if st != "verified":
        return st
    if o.get("type") not in TYPES:
        return "unknown type"
    if not (o.get("pct") or o.get("flat")):
        return "no percent or flat amount"
    if not str(o.get("source_url", "")).startswith("https://"):
        return "no official source"
    if not o.get("last_verified"):
        return "never verified"
    if not _date((o.get("validity") or {}).get("to")):
        return "no validity end date"
    start = _date((o.get("validity") or {}).get("from"))
    if start and start > today:
        return "not started yet"
    return None


def published(offers, today):
    return [o for o in offers if publish_reason(o, today) is None]


def savings(o, amount):
    """Saving in rupees for one order of `amount` under the offer's percent/flat, cap and minimum rules."""
    try:
        amount = float(amount)
    except (TypeError, ValueError):
        return 0.0
    if amount <= 0 or (o.get("min_txn") and amount < float(o["min_txn"])):
        return 0.0
    base = amount * float(o["pct"]) / 100 if o.get("pct") else float(o.get("flat") or 0)
    if o.get("max"):
        base = min(base, float(o["max"]))
    return round(min(base, amount), 2)


def rs(n):
    """₹ with Indian digit grouping: 123456 -> ₹1,23,456; 249.5 -> ₹249.50."""
    neg, n = n < 0, abs(float(n))
    whole, frac = int(n), round(n - int(n), 2)
    if frac >= 0.995:
        whole, frac = whole + 1, 0
    s = str(whole)
    if len(s) > 3:
        head, tail = s[:-3], s[-3:]
        head = re.sub(r"(\d)(?=(\d\d)+$)", r"\1,", head)
        s = head + "," + tail
    out = "₹" + s + (f".{int(round(frac * 100)):02d}" if frac else "")
    return ("−" if neg else "") + out


def advertised(o):
    if o.get("pct"):
        s = f"{o['pct']:g}% {TYPE_LABEL.get(o.get('type'), '').lower()}"
        if o.get("max"):
            s += f" up to {rs(o['max'])}"
    else:
        s = f"Flat {rs(o.get('flat') or 0)} {TYPE_LABEL.get(o.get('type'), '').lower()}"
    if o.get("min_txn"):
        s += f" on orders of {rs(o['min_txn'])}+"
    return s


def compare(offers, amount, today, retailer=None):
    """Eligible published offers for this amount, best saving first (user value only)."""
    rows = []
    for o in published(offers, today):
        if retailer and o.get("retailer") != retailer:
            continue
        save = savings(o, amount)
        at_checkout = o.get("type") in ("instant", "EMI")
        rows.append({"offer": o, "advertised": advertised(o), "savings": save,
                     "payable": round(float(amount) - save, 2) if at_checkout else float(amount),
                     "effective": round(float(amount) - save, 2),
                     "applies": save > 0})
    rows.sort(key=lambda r: (-r["savings"], TYPE_ORDER.get(r["offer"].get("type"), 9), r["offer"].get("bank", "")))
    return rows


def _public(o):
    keep = ("offer_id", "bank", "card", "retailer", "type", "pct", "flat", "max", "min_txn", "eligible_variants",
            "validity", "exclusions", "source_url", "last_verified", "affiliate_url")
    return {k: o.get(k) for k in keep}


def render_block(offers, today):
    """HTML injected into bank-offer-calculator.html: the verified offers (or an honest empty state) plus JSON
    for the in-page comparison. Unverified and expired offers are never included."""
    e = html.escape
    live = sorted(published(offers, today), key=lambda o: (o.get("retailer", ""), o.get("bank", "")))
    payload = json.dumps([_public(o) for o in live], ensure_ascii=False).replace("</", "<\\/")
    if live:
        items = []
        for o in live:
            to = _date(o["validity"]["to"])
            link = ""
            if o.get("affiliate_url"):
                link = (f' <a href="{e(o["affiliate_url"])}" target="_blank" rel="sponsored nofollow noopener" '
                        f'data-offer="{e(o["offer_id"])}" data-bank="{e(o["bank"])}">Apply for this card</a>')
            items.append(
                f'<li><b>{e(o["bank"])}</b> {e(o.get("card") or "")} · {e(o["retailer"].title())}: {e(advertised(o))}. '
                f'Valid till {to:%d %b %Y}.{" " + e(o["exclusions"]) if o.get("exclusions") else ""} '
                f'<a href="{e(o["source_url"])}" target="_blank" rel="noopener nofollow">Official terms</a>{link}</li>')
        listing = (f'<p class="meta">{len(live)} offer{"s" if len(live) != 1 else ""} confirmed on the official '
                   f'retailer or bank page. Terms can change; check them on the store before paying.</p>'
                   f'<ul class="offer-list">{"".join(items)}</ul>')
    else:
        listing = ('<p class="callout" style="margin-top:0">No card offer is verified on an official page right now, '
                   'so we are not listing any. Enter the offer you see on the product page in the calculator above.</p>')
    return (f'{START}\n<section class="offers" aria-labelledby="offers-h">\n'
            f'  <h2 id="offers-h">Compare current card offers</h2>\n'
            f'  <div class="panel" id="offer-compare"{"" if live else " hidden"}>\n'
            f'    <div class="field"><label for="cmp-amount">Order amount</label>\n'
            f'      <div class="input"><span aria-hidden="true">₹</span><input id="cmp-amount" type="number" inputmode="decimal" min="0" step="any" placeholder="e.g. 5000"></div></div>\n'
            f'    <div class="field"><label for="cmp-store">Store</label>\n'
            f'      <select id="cmp-store" class="select"><option value="">All stores</option><option value="amazon">Amazon</option><option value="flipkart">Flipkart</option></select></div>\n'
            f'    <div class="table-wrap"><table class="qa-table cmp-table"><caption>Best saving first. Ranked only by what you save, never by commission.</caption>\n'
            f'      <thead><tr><th scope="col">Offer</th><th scope="col">Advertised</th><th scope="col">You save</th><th scope="col">You pay</th></tr></thead>\n'
            f'      <tbody id="cmp-rows"><tr><td colspan="4">Enter an amount to compare.</td></tr></tbody></table></div>\n'
            f'  </div>\n  {listing}\n'
            f'  <p class="note">{e(DISCLOSURE)}</p>\n'
            f'  <script type="application/json" id="bank-offers-data">{payload}</script>\n'
            f'</section>\n{END}')


def inject(site, today=None, offers=None):
    """Replace the BANK_OFFERS block in the calculator page. Returns the number of offers shown, or None."""
    today = today or dt.date.today()
    page = Path(site) / "bank-offer-calculator.html"
    if not page.exists():
        return None
    text = page.read_text(encoding="utf-8")
    if START not in text or END not in text:
        return None
    offers = load() if offers is None else offers
    block = render_block(offers, today)
    text = re.sub(re.escape(START) + r".*?" + re.escape(END), lambda m: block, text, flags=re.S)
    page.write_text(text, encoding="utf-8")
    return len(published(offers, today))


def merge(research):
    """Add/refresh researched offers in data/bank-offers.json by offer_id. Keeps an owner-supplied affiliate_url;
    never creates one."""
    data = gs.load_json(path(), {"offers": []})
    by_id = {o["offer_id"]: o for o in data.get("offers", [])}
    for r in research:
        old = by_id.get(r["offer_id"], {})
        rec = {k: v for k, v in r.items() if k not in ("agent_quote", "check")}
        rec["affiliate_url"] = old.get("affiliate_url")
        rec["note"] = r.get("check")
        by_id[r["offer_id"]] = rec
    data["offers"] = list(by_id.values())
    data["updated"] = dt.datetime.now().isoformat(timespec="minutes")
    gs.save_json(path(), data)
    return len(research)


if __name__ == "__main__":
    t = dt.date.today()
    offs = load()
    for o in offs:
        print(f"{effective_status(o, t):10} {publish_reason(o, t) or 'SHOWN':22} {o.get('retailer')} {o.get('bank')} "
              f"{o.get('type')} {o.get('source_url')}")
    print(f"{len(published(offs, t))} of {len(offs)} offers shown as active")
