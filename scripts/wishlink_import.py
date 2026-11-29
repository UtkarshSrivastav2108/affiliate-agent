#!/usr/bin/env python3
"""Wishlink creator products -> Going Social Deals (store "wishlink"), from authorized sources only.

Why files and not an API: Wishlink publishes no creator API, product feed or data export (checked 29 Nov 2026:
wishlink.com footer, Terms of Service). Its Terms (§10, §13) forbid robots, screen/database scraping and systematic
retrieval of data, so this script never fetches wishlink.com pages, never logs in and never follows share links
(following one would also register a click). The Creator SLA (§1) lets creators promote their products "on your
social media account(s), website, or other platforms", which is what this does with the owner's own share links.

Sources, in order (all owner-supplied):
  1. data/wishlink/inbox/*.csv | *.json   files the owner drops in (copied from the Wishlink app/dashboard:
     one row per product). Column names are flexible, see FIELDS. Required: a Wishlink link + a product name.
     ASIN is optional but needed to publish an Amazon product (it is read from an amazon.in URL if one is given).
  2. data/pending-seeds.json entries with store "wishlink" (the owner's earlier Wishlink picks).
  `--file X` imports one specific file instead.

Per product (registry data/wishlink/products.json, keyed by the Wishlink link):
  name, asin / merchant_product_id, merchant, network "wishlink", affiliate_url (the EXACT Wishlink link, never
  rewritten), merchant_url, image (see below), category, content_type, source_creator, imported_at, status, reasons.
Publishing: eligible products are appended to data/products.json in the site's own shape (store "wishlink", url =
the Wishlink link; build_site.affiliate_url() uses p["url"] for non-Amazon stores). Duplicates are never added:
same ASIN, merchant product ID or normalised link as an existing product -> status "duplicate" (products.json has
no alternate-link field, so the existing listing is left untouched).
Images: none are taken from Wishlink. Wishlink's Terms (§16) keep its materials Wishlink's, and an Amazon product's
photos may only come from Amazon's API (Associates rules), so the site's shared resolver (product_images.py) shows
its usual panel until an authorized photo exists. Wishlink's content-type icons (images.wishlink.com/alabaster/
creator-master/*, e.g. insta_reel.png / insta_story.png) are rejected explicitly. The owner's Wishlink dashboard
numbers are not imported and are given no meaning: this script records no clicks, sales or commissions.

Run:  python3 scripts/wishlink_import.py run [--file X] [--dry-run] [--no-publish]
      python3 scripts/wishlink_import.py status
      python3 scripts/wishlink_import.py match "Mahadev artwork with trishul"     # artwork -> relevant products
Report: reports/wishlink/<date>.md
"""
import argparse
import csv
import datetime as dt
import json
import re
import sys
import urllib.parse
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
INBOX = DATA / "wishlink" / "inbox"
REGISTRY = DATA / "wishlink" / "products.json"
PRODUCTS = DATA / "products.json"
SEEDS = DATA / "pending-seeds.json"
REPORTS = ROOT / "reports" / "wishlink"
CREATOR = "formless.realm"
NETWORK = "wishlink"

ASIN_RE = re.compile(r"^[A-Z0-9]{10}$")
AMAZON_ASIN_RE = re.compile(r"/(?:dp|gp/product|gp/aw/d)/([A-Z0-9]{10})(?:[/?#]|$)", re.I)
WISHLINK_HOSTS = ("wishlink.com", "www.wishlink.com")
ICON_RE = re.compile(r"^https?://images\.wishlink\.com/alabaster/creator-master/", re.I)
CATEGORIES = {"Shiva Paintings", "Deity Paintings", "Car Dashboard Idols", "Keychains", "Devotional", "Electronics",
              "Home & Kitchen", "Personal Care", "Car Accessories", "Gifts & Decor", "Fashion", "Beauty", "Home Decor"}

# export column -> our field (first non-empty alias wins; header match is case/space-insensitive)
FIELDS = {
    "name": ("name", "product name", "product", "title", "product title"),
    "affiliate_url": ("wishlink url", "wishlink link", "wishlink", "affiliate url", "affiliate link", "share link",
                      "share url", "link", "url"),
    "merchant_url": ("merchant url", "product url", "original url", "store url", "amazon url"),
    "asin": ("asin", "product id", "merchant product id"),
    "merchant": ("merchant", "platform", "affiliate platform", "store", "brand platform"),
    "category": ("category",),
    "content_type": ("content type", "content", "post type", "type"),
    "image_url": ("image", "image url", "product image", "photo"),
    "blurb": ("description", "blurb", "about"),
}

DEITY = r"shiva|mahadev|shankar|bholenath|bhole|nataraj|ganesh|ganesha|ganpati|hanuman|bajrang|krishna|radha|kanha|" \
        r"lakshmi|laxmi|durga|ram\b|sai\b|buddha|om\b"
CATEGORY_RULES = [  # first match wins; a product with no match is held as needs_category (never guessed)
    ("Keychains", re.compile(r"key ?(chain|ring)", re.I)),
    ("Car Dashboard Idols", re.compile(r"(car|dashboard)", re.I), re.compile(r"idol|murti|statue|trishul|figurine|showpiece", re.I)),
    ("Shiva Paintings", re.compile(r"painting|canvas|frame|wall art|poster", re.I), re.compile(r"shiva|mahadev|shankar|bholenath|nataraj", re.I)),
    ("Deity Paintings", re.compile(r"painting|canvas|frame|wall art|poster", re.I), re.compile(DEITY, re.I)),
    ("Devotional", re.compile(r"pooja|puja|agarbatti|incense|dhoop|diya|deepak|rudraksha|mala|camphor|aarti|trishul|"
                              r"damru|idol|murti|statue|temple|mandir", re.I)),
]

# artwork theme -> (words that identify the theme in the artwork text, words a product title must contain)
THEMES = {
    "shiva": (r"shiva|mahadev|shankar|bholenath|bhole|nataraj|neelkanth|rudra|kailash",
              r"shiva|mahadev|shankar|bholenath|nataraj|trishul|damru|rudraksha"),
    "ganesha": (r"ganesh|ganesha|ganpati|vinayak|bappa", r"ganesh|ganesha|ganpati|vinayak"),
    "hanuman": (r"hanuman|bajrang|maruti|anjaneya", r"hanuman|bajrang|maruti|panchmukhi"),
    "krishna": (r"krishna|kanha|radha|gopal|murlidhar", r"krishna|kanha|radha|gopal|laddu"),
    "pooja": (r"pooja|puja|aarti|diya|agarbatti|incense|havan", r"pooja|puja|agarbatti|incense|dhoop|diya|camphor|aarti"),
}


def now_iso():
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat()


def load_json(path, default):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def save_json(path, obj):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _norm_header(h):
    return re.sub(r"[\s_\-]+", " ", (h or "").strip().lower().lstrip("﻿"))


def normalise_row(raw):
    """Export row (any supported header spelling) -> our field names; values stripped, the link kept verbatim."""
    by = {_norm_header(k): (v if isinstance(v, str) else ("" if v is None else str(v))) for k, v in raw.items()}
    out = {}
    for field, aliases in FIELDS.items():
        for a in aliases:
            v = by.get(a)
            if v is not None and v.strip():
                out[field] = v.strip()
                break
    return out


def read_file(path):
    path = Path(path)
    if path.suffix.lower() == ".json":
        d = load_json(path, [])
        rows = d.get("products") or d.get("items") or [] if isinstance(d, dict) else d
        return [normalise_row(r) for r in rows if isinstance(r, dict)]
    with path.open(newline="", encoding="utf-8-sig") as f:
        return [normalise_row(r) for r in csv.DictReader(f)]


def is_wishlink(url):
    try:
        u = urllib.parse.urlparse(url)
    except ValueError:
        return False
    return u.scheme == "https" and (u.hostname or "").lower() in WISHLINK_HOSTS and len(u.path.strip("/")) > 0


def link_key(url):
    """Normalised link for de-duplication only (scheme/host case, www, trailing slash). The stored URL is untouched."""
    u = urllib.parse.urlparse(url.strip())
    host = (u.hostname or "").lower().removeprefix("www.")
    return f"{host}{u.path.rstrip('/')}" + (f"?{u.query}" if u.query else "")


def asin_of(row):
    a = (row.get("asin") or "").strip().upper()
    if ASIN_RE.match(a):
        return a
    m = AMAZON_ASIN_RE.search(row.get("merchant_url") or "")
    if m and "amazon." in (urllib.parse.urlparse(row["merchant_url"]).hostname or ""):
        return m.group(1).upper()
    return ""


def merchant_of(row):
    m = (row.get("merchant") or "").strip().lower()
    host = (urllib.parse.urlparse(row.get("merchant_url") or "").hostname or "").lower()
    if "amazon" in m or "amazon." in host:
        return "amazon"
    if "flipkart" in m or "flipkart." in host:
        return "flipkart"
    if "myntra" in m or "myntra." in host:
        return "myntra"
    if "meesho" in m or "meesho." in host:
        return "meesho"
    return m or host or "unknown"


def category_of(name, given=""):
    if given in CATEGORIES:
        return given
    for rule in CATEGORY_RULES:
        cat, *pats = rule
        if all(p.search(name) for p in pats):
            return cat
    return ""


def image_decision(url):
    """(image_url to use, status). Nothing from Wishlink is used as a product photo (see module docstring)."""
    if not url:
        return None, "none supplied; shared resolver panel until an authorized photo exists"
    if ICON_RE.match(url):
        return None, "rejected: Wishlink content-type icon, not a product photo"
    return None, "not used: no reuse permission for Wishlink/merchant images (Amazon photos only via Amazon's API)"


def build_record(row, source, imported_at):
    name = re.sub(r"\s+", " ", row.get("name") or "").strip()
    url = (row.get("affiliate_url") or "").strip()
    asin = asin_of(row)
    merchant = merchant_of(row)
    image_url, image_status = image_decision(row.get("image_url") or "")
    rec = {"key": link_key(url) if url else "", "name": name, "asin": asin or None,
           "merchant_product_id": asin or (row.get("asin") or "").strip() or None,
           "merchant": merchant, "network": NETWORK, "affiliate_url": url, "merchant_url": row.get("merchant_url") or None,
           "image_url": image_url, "image_status": image_status, "image_url_reported": row.get("image_url") or None,
           "category": category_of(name, row.get("category", "")), "content_type": row.get("content_type") or None,
           "blurb": (row.get("blurb") or "").strip() or None, "source_creator": CREATOR, "source": source,
           "imported_at": imported_at, "status": "valid", "reasons": []}
    if not name:
        rec["reasons"].append("missing product name")
    if not url:
        rec["reasons"].append("missing Wishlink link")
    elif not is_wishlink(url):
        rec["reasons"].append("link is not an https wishlink.com link (only the owner's Wishlink links are accepted)")
    if not rec["category"]:
        rec["reasons"].append("needs_category: no devotional/other category matched the name")
    if merchant == "amazon" and not asin:
        rec["reasons"].append("needs_asin: add the ASIN or the amazon.in product URL to the export row")
    if rec["reasons"]:
        rec["status"] = "invalid"
    return rec


def site_product(rec, today):
    """data/products.json entry in the site's existing shape (store 'wishlink' + url)."""
    p = {"asin": rec["asin"], "title": rec["name"], "category": rec["category"],
         "blurb": rec["blurb"] or f"{rec['name']}, picked by Formless Realm.", "store": "wishlink",
         "url": rec["affiliate_url"], "network": NETWORK, "merchant": rec["merchant"], "source": f"wishlink:{CREATOR}",
         "content_type": rec["content_type"], "added": today, "_verified_by": "owner (Wishlink pick)"}
    return {k: v for k, v in p.items() if v not in (None, "")}


def existing_keys(products):
    asins, ids, links = set(), set(), set()
    for p in products:
        if p.get("asin"):
            asins.add(str(p["asin"]).upper())
        if p.get("merchant_product_id"):
            ids.add(str(p["merchant_product_id"]))
        if p.get("url"):
            links.add(link_key(p["url"]))
    return asins, ids, links


def sources(file=None, inbox=INBOX, seeds=SEEDS):
    """[(source label, normalised rows)] from the explicit file, else the inbox files + the owner's Wishlink seeds."""
    if file:
        return [(Path(file).name, read_file(file))]
    out = []
    for f in sorted(list(Path(inbox).glob("*.csv")) + list(Path(inbox).glob("*.json"))):
        out.append((f"inbox/{f.name}", read_file(f)))
    seed_rows = [normalise_row({"name": s.get("title"), "url": s.get("url"), "asin": s.get("asin"), "merchant": "amazon",
                                "category": s.get("category"), "description": s.get("blurb")})
                 for s in load_json(seeds, []) if isinstance(s, dict) and s.get("store") == "wishlink"]
    if seed_rows:
        out.append(("pending-seeds.json", seed_rows))
    return out


def run(file=None, dry_run=False, publish=True, registry_path=REGISTRY, products_path=PRODUCTS, inbox=INBOX,
        seeds=SEEDS, reports=REPORTS, today=None):
    today = today or dt.date.today().isoformat()
    stamp = now_iso()
    registry = load_json(registry_path, {})
    products = load_json(products_path, [])
    asins, ids, links = existing_keys(products)
    summary = {"read": 0, "new": 0, "published": 0, "ready": 0, "duplicate": 0, "invalid": 0, "unchanged": 0, "rows": []}
    for label, rows in sources(file, inbox, seeds):
        for row in rows:
            summary["read"] += 1
            rec = build_record(row, label, stamp)
            prev = registry.get(rec["key"]) if rec["key"] else None
            if prev and prev.get("status") in ("published", "duplicate") and prev.get("affiliate_url") == rec["affiliate_url"]:
                summary["unchanged"] += 1
                summary["rows"].append((rec["name"], prev["status"], "already processed"))
                continue
            if prev:
                rec["imported_at"] = prev.get("imported_at", stamp)
            else:
                summary["new"] += 1
            if rec["status"] == "valid":
                dup = ((rec["asin"] and rec["asin"] in asins) or (rec["merchant_product_id"] and rec["merchant_product_id"] in ids)
                       or rec["key"] in links)
                if dup:
                    rec["status"] = "duplicate"
                    rec["reasons"].append("already listed (same ASIN, merchant product ID or link); existing listing kept")
                elif publish:
                    products.append(site_product(rec, today))
                    asins.add(rec["asin"] or "")
                    links.add(rec["key"])
                    rec["status"] = "published"
                    rec["published_at"] = stamp
                else:
                    rec["status"] = "ready"
            summary[rec["status"]] += 1
            summary["rows"].append((rec["name"] or "(no name)", rec["status"], "; ".join(rec["reasons"]) or rec["image_status"]))
            if rec["key"]:
                registry[rec["key"]] = rec
    if not dry_run:
        save_json(registry_path, registry)
        if summary["published"]:
            save_json(products_path, products)
        write_report(summary, today, reports)
    return summary


def write_report(summary, today, reports=REPORTS):
    lines = [f"# Wishlink import {today}", "",
             f"Read {summary['read']} · new {summary['new']} · published {summary['published']} · duplicate {summary['duplicate']}"
             f" · ready (not published) {summary['ready']} · invalid {summary['invalid']} · unchanged {summary['unchanged']}", "",
             "Source: owner-supplied Wishlink links only (no Wishlink API/feed exists; no scraping).",
             "No clicks, sales or commissions are imported or inferred.", "",
             "| Product | Status | Notes |", "|---|---|---|"]
    lines += [f"| {n.replace('|', '/')} | {s} | {r.replace('|', '/')} |" for n, s, r in summary["rows"]]
    Path(reports).mkdir(parents=True, exist_ok=True)
    path = Path(reports) / f"{today}.md"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def match_products(artwork_text, products):
    """Products genuinely related to an artwork description (theme words in both). [] when nothing really matches."""
    text = artwork_text or ""
    out = []
    for theme, (art_pat, prod_pat) in THEMES.items():
        if not re.search(art_pat, text, re.I):
            continue
        for p in products:
            title = f"{p.get('title') or p.get('name') or ''}"
            if re.search(prod_pat, title, re.I) and p not in out:
                out.append(p)
    return out


def status(registry_path=REGISTRY):
    reg = load_json(registry_path, {})
    counts = {}
    for r in reg.values():
        counts[r.get("status")] = counts.get(r.get("status"), 0) + 1
    return counts


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--file")
    r.add_argument("--dry-run", action="store_true")
    r.add_argument("--no-publish", action="store_true")
    sub.add_parser("status")
    m = sub.add_parser("match")
    m.add_argument("text")
    a = ap.parse_args(argv)
    if a.cmd == "run":
        s = run(a.file, a.dry_run, not a.no_publish)
        for n, st, why in s["rows"]:
            print(f"  {st:10} {n[:70]} — {why}")
        print(f"[wishlink] read {s['read']}, new {s['new']}, published {s['published']}, duplicate {s['duplicate']}, "
              f"invalid {s['invalid']}, unchanged {s['unchanged']}{' (dry run)' if a.dry_run else ''}")
    elif a.cmd == "status":
        print(json.dumps(status(), ensure_ascii=False))
    else:
        for p in match_products(a.text, load_json(PRODUCTS, [])):
            print(p.get("asin"), p.get("store"), p.get("title"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
