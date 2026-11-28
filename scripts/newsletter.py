#!/usr/bin/env python3
"""Deals newsletter: build a daily/weekly issue from verified products and hand it to the email provider.

Provider: Brevo (free plan: 300 sends/day, API campaign creation, double opt-in forms; see
docs/growth/newsletter-push.md). Signup, consent records and unsubscribes live at the provider:
subscribers join through the provider-hosted double-opt-in form (docs/growth/snippets/), so nobody is
added without confirming, and every campaign carries the provider's unsubscribe link.

What this script does (all local unless switched on):
  1. due?    daily, or weekly on the configured weekday (data/newsletter/config.json)
  2. build   up to N verified products (today's pool first), not featured in the last `dedupe_days`,
             with a product link + UTM (utm_source=newsletter&utm_medium=email&utm_campaign=<date>
             &utm_content=<key>), affiliate disclosure, contact line, unsubscribe placeholder.
             No prices/ratings unless the price comes from an authorized source.
  3. draft   creates the campaign as a DRAFT at the provider     (ENABLE_NEWSLETTER=1 + credentials)
  4. send    sends it now                                         (additionally NEWSLETTER_SEND=1)
  5. report  opens/clicks/unsubscribes per issue -> data/newsletter/report-<date>.md

Env: ENABLE_NEWSLETTER, NEWSLETTER_SEND (both default 0), BREVO_API_KEY, NEWSLETTER_LIST_ID,
NEWSLETTER_SENDER_EMAIL (a sender verified in Brevo), NEWSLETTER_SENDER_NAME, NEWSLETTER_CONTACT_LINE.
Usage: python3 scripts/newsletter.py [--dry-run] [--force] [--report]
"""
import argparse
import datetime as dt
import html
import json
import sys
import urllib.parse
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gs_common as gs  # noqa: E402

NAME = "newsletter"
DIR = gs.DATA / "newsletter"
CONFIG = DIR / "config.json"
HISTORY = DIR / "history.json"
DEFAULT_CONFIG = {
    "schedule": "weekly",          # daily | weekly
    "weekday": 6,                  # weekly issues: 0=Mon ... 6=Sun
    "items_per_issue": 6,
    "max_per_category": 2,
    "dedupe_days": 28,             # a product is not featured again within this many days
    "category_lists": {},          # optional: {"Home & Kitchen": <Brevo list id>} for category issues
    "category_issues": False,      # also send a category-focused issue to each category list (>=2 items)
}
DISCLOSURE = ("Disclosure: Going Social Deals is reader-supported. Links in this email are affiliate links; "
              "as an Amazon Associate we earn from qualifying purchases, at no extra cost to you.")
NO_PRICE_NOTE = "Prices change often, so we link to the store for today's price."
AUTHORIZED_PRICE = ("pa-api", "network-feed")


def config():
    cfg = dict(DEFAULT_CONFIG)
    cfg.update(gs.load_json(CONFIG, {}))
    return cfg


def landing(p, site=None):
    """Our product page if it exists (/p/<ASIN>.html), else the picks anchor."""
    site = site or (gs.ROOT / "deals-site")
    k = gs.product_key(p)
    if p.get("asin") and (Path(site) / "p" / f"{p['asin']}.html").exists():
        return f"{gs.SITE_URL}/p/{p['asin']}.html"
    return f"{gs.SITE_URL}/picks.html#{urllib.parse.quote(str(k))}"


def with_utm(url, campaign, content, source="newsletter", medium="email"):
    base, _, frag = url.partition("#")
    sep = "&" if "?" in base else "?"
    q = urllib.parse.urlencode({"utm_source": source, "utm_medium": medium, "utm_campaign": campaign,
                                "utm_content": content})
    return f"{base}{sep}{q}" + (f"#{frag}" if frag else "")


def verified_price(p):
    """(price, checked_at) only from an authorized source; Amazon prices only via PA-API."""
    price, src = p.get("price_inr"), p.get("price_source")
    if not isinstance(price, (int, float)) or price <= 0:
        return None
    if src in AUTHORIZED_PRICE or (src == "earnkaro" and p.get("store", "amazon") != "amazon"):
        return price, p.get("price_verified_at") or p.get("price_checked_at") or ""
    return None


def recent_keys(history, day, days):
    cutoff = day - dt.timedelta(days=days)
    keys = set()
    for date, issue in history.items():
        try:
            if dt.date.fromisoformat(date[:10]) >= cutoff:
                keys |= set(issue.get("items", []))
        except ValueError:
            continue
    return keys


def pool_order(day):
    pool = gs.load_json(gs.DATA / "pool" / f"{day}.json", {})
    return [i.get("key") for i in pool.get("items", [])]


def pick(products, day, history, cfg):
    ok, _ = gs.eligible_products(products)
    seen = recent_keys(history, day, cfg["dedupe_days"])
    order = {k: i for i, k in enumerate(pool_order(day))}
    ok.sort(key=lambda p: (order.get(gs.product_key(p), 10 ** 6), -(p.get("_stars") or 0)))
    out, per_cat = [], {}
    for p in ok:
        k = gs.product_key(p)
        if k in seen or per_cat.get(p["category"], 0) >= cfg["max_per_category"]:
            continue
        out.append(p)
        per_cat[p["category"]] = per_cat.get(p["category"], 0) + 1
        if len(out) >= cfg["items_per_issue"]:
            break
    return out


def contact_line():
    return gs.env("NEWSLETTER_CONTACT_LINE",
                  "Going Social Deals · goingsocial-deals.netlify.app · Telegram: t.me/goingsocial")


def build_issue(products, day, history=None, cfg=None, site=None, title=None):
    cfg = cfg or config()
    items = pick(products, day, history or {}, cfg)
    campaign = f"{day:%Y-%m-%d}"
    rows = []
    for p in items:
        k = str(gs.product_key(p))
        row = {"key": k, "title": p["title"], "category": p["category"], "blurb": p.get("blurb", ""),
               "link": with_utm(landing(p, site), campaign, k)}
        vp = verified_price(p)
        if vp:
            row["price"] = f"₹{vp[0]:,}" + (f" (checked {vp[1][:16].replace('T', ' ')})" if vp[1] else "")
        rows.append(row)
    subject = title or (f"{len(rows)} handpicked finds this week" if cfg["schedule"] == "weekly"
                        else f"Today's {len(rows)} handpicked finds")
    issue = {"date": campaign, "subject": subject,
             "preheader": "Useful, well-rated products we picked, with links to today's price.",
             "items": rows, "disclosure": DISCLOSURE, "contact": contact_line()}
    issue["html"], issue["text"] = render_html(issue), render_text(issue)
    return issue


def render_html(issue):
    e = html.escape
    cards = "".join(
        f'<tr><td style="padding:14px 0;border-bottom:1px solid #eee">'
        f'<div style="font-size:12px;color:#777">{e(r["category"])}</div>'
        f'<div style="font-size:16px;font-weight:700;margin:4px 0">{e(r["title"])}</div>'
        f'<div style="font-size:14px;color:#444">{e(r["blurb"])}</div>'
        + (f'<div style="font-size:14px;margin-top:4px">{e(r["price"])}</div>' if r.get("price") else "")
        + f'<a href="{e(r["link"])}" style="display:inline-block;margin-top:8px;color:#c20073;font-weight:700">'
          f'See details and today\'s price</a></td></tr>' for r in issue["items"])
    note = "" if all(r.get("price") for r in issue["items"]) else f'<p style="font-size:13px;color:#777">{e(NO_PRICE_NOTE)}</p>'
    return (f'<!doctype html><html><body style="margin:0;background:#f6f4f8;font-family:Arial,Helvetica,sans-serif">'
            f'<span style="display:none">{e(issue["preheader"])}</span>'
            f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0"><tr><td align="center">'
            f'<table role="presentation" width="600" style="max-width:600px;background:#fff;padding:24px">'
            f'<tr><td><h1 style="font-size:22px;margin:0 0 8px">{e(issue["subject"])}</h1>{note}</td></tr>'
            f'{cards}'
            f'<tr><td style="padding-top:18px;font-size:12px;color:#777">{e(issue["disclosure"])}<br><br>'
            f'You are receiving this because you subscribed at goingsocial-deals.netlify.app and confirmed your email.<br>'
            f'{e(issue["contact"])}<br><a href="{{{{ unsubscribe }}}}">Unsubscribe</a></td></tr>'
            f'</table></td></tr></table></body></html>')


def render_text(issue):
    lines = [issue["subject"], ""]
    for r in issue["items"]:
        lines += [f"{r['title']} ({r['category']})", r["blurb"]] + ([r["price"]] if r.get("price") else []) + [r["link"], ""]
    lines += [NO_PRICE_NOTE, "", issue["disclosure"], issue["contact"], "Unsubscribe: {{ unsubscribe }}"]
    return "\n".join(lines)


def due(day, cfg, history, force=False):
    if force:
        return True
    if str(day) in history:
        return False
    if cfg["schedule"] == "daily":
        return True
    if day.weekday() != int(cfg["weekday"]):
        return False
    last = max((dt.date.fromisoformat(d[:10]) for d in history), default=None)
    return last is None or (day - last).days >= 6


# ------------------------------------------------------------------ provider: Brevo (API v3)

class Brevo:
    BASE = "https://api.brevo.com/v3"

    def __init__(self, api_key, opener=None, sleep=None):
        self.key, self.opener, self.sleep = api_key, opener, sleep

    def _req(self, method, path, body=None):
        kw = {"opener": self.opener}
        if self.sleep:
            kw["sleep"] = self.sleep
        return gs.http_json(method, self.BASE + path, body=body,
                            headers={"api-key": self.key, "accept": "application/json",
                                     "Content-Type": "application/json"}, **kw)

    def create_draft(self, name, subject, html_content, list_ids, sender_email, sender_name, preheader=""):
        body = {"name": name, "subject": subject, "htmlContent": html_content,
                "sender": {"name": sender_name, "email": sender_email},
                "recipients": {"listIds": [int(x) for x in list_ids]}}
        if preheader:
            body["previewText"] = preheader
        return self._req("POST", "/emailCampaigns", body).get("id")

    def send_now(self, campaign_id):
        self._req("POST", f"/emailCampaigns/{campaign_id}/sendNow")
        return True

    def stats(self, campaign_id):
        c = self._req("GET", f"/emailCampaigns/{campaign_id}")
        g = (c.get("statistics") or {}).get("globalStats") or {}
        return {"status": c.get("status"), "delivered": g.get("delivered"), "opens": g.get("uniqueViews", g.get("viewed")),
                "clicks": g.get("uniqueClicks"), "unsubscribes": g.get("unsubscriptions"),
                "bounces": (g.get("hardBounces") or 0) + (g.get("softBounces") or 0) if g else None}


def provider(opener=None, sleep=None):
    status, missing = gs.integration_status("BREVO_API_KEY", "NEWSLETTER_LIST_ID", "NEWSLETTER_SENDER_EMAIL")
    if status != gs.CONFIGURED:
        return None, missing
    return Brevo(gs.env("BREVO_API_KEY"), opener, sleep), []


# ------------------------------------------------------------------ run

def save_issue(issue):
    d = DIR / "issues"
    d.mkdir(parents=True, exist_ok=True)
    gs.save_json(d / f"{issue['date']}.json", {k: v for k, v in issue.items() if k != "html"})
    (d / f"{issue['date']}.html").write_text(issue["html"])


def report(prov=None, day=None):
    day = day or dt.date.today()
    history = gs.load_json(HISTORY, {})
    lines = [f"# Newsletter report {day}", ""]
    if prov is None:
        prov, missing = provider()
        if prov is None:
            lines.append(f"Provider {gs.NOT_CONFIGURED} (missing {', '.join(missing)}): stats unavailable.")
    rows = 0
    for date, issue in sorted(history.items(), reverse=True)[:12]:
        cid = issue.get("campaign_id")
        if not cid or prov is None:
            lines.append(f"- {date}: {issue.get('status')} ({len(issue.get('items', []))} items), stats unavailable")
            continue
        try:
            s = prov.stats(cid)
            issue["stats"] = {**s, "fetched_at": dt.datetime.now().isoformat(timespec="minutes")}
            lines.append(f"- {date}: {s.get('status')} | delivered {s.get('delivered')} | opens {s.get('opens')} | "
                         f"clicks {s.get('clicks')} | unsubscribes {s.get('unsubscribes')}")
            rows += 1
        except gs.HttpError as e:
            lines.append(f"- {date}: stats error {e.status}")
    lines += ["", "Opens are approximate (image blocking, privacy proxies). Clicks to the store are in Umami "
              "(utm_source=newsletter); commissions only from the Associates report."]
    gs.save_json(HISTORY, history)
    out = DIR / f"report-{day}.md"
    out.write_text("\n".join(lines) + "\n")
    gs.log(NAME, f"report written ({rows} issues with provider stats)")
    return out


def main(argv=None, today=None, opener=None, sleep=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--force", action="store_true", help="build even if not due today")
    ap.add_argument("--report", action="store_true")
    a = ap.parse_args(argv)
    day = today or dt.date.today()
    if a.report:
        prov, _ = provider(opener, sleep)
        report(prov, day)
        return 0
    enabled = gs.production_enabled("ENABLE_NEWSLETTER")
    if not enabled and not a.dry_run:
        gs.log(NAME, "skipped (ENABLE_NEWSLETTER is off)")
        return 0
    cfg, history = config(), gs.load_json(HISTORY, {})
    if not due(day, cfg, history, a.force):
        gs.log(NAME, f"not due today ({cfg['schedule']})")
        return 0
    products = gs.load_json(gs.DATA / "products.json", [])
    issue = build_issue(products, day, history, cfg)
    if len(issue["items"]) < 3:
        gs.log(NAME, f"only {len(issue['items'])} fresh verified products; issue skipped (no thin issues)")
        return 0
    save_issue(issue)
    if a.dry_run:
        gs.log(NAME, f"DRY RUN: issue {issue['date']} with {len(issue['items'])} items saved locally")
        return 0
    prov, missing = provider(opener, sleep)
    record = {"status": "built", "items": [r["key"] for r in issue["items"]], "subject": issue["subject"],
              "at": dt.datetime.now().isoformat(timespec="minutes")}
    if prov is None:
        record["status"] = "built (provider NOT_CONFIGURED: " + ", ".join(missing) + ")"
        history[issue["date"]] = record
        gs.save_json(HISTORY, history)
        gs.log(NAME, record["status"])
        return 0
    try:
        cid = prov.create_draft(f"GSD {issue['date']}", issue["subject"], issue["html"], [gs.env("NEWSLETTER_LIST_ID")],
                                gs.env("NEWSLETTER_SENDER_EMAIL"), gs.env("NEWSLETTER_SENDER_NAME", "Going Social Deals"),
                                issue["preheader"])
        record.update(status="draft", campaign_id=cid)
        if gs.production_enabled("NEWSLETTER_SEND"):
            prov.send_now(cid)
            record["status"] = "sent"
        extra = []
        if cfg.get("category_issues"):
            for cat, list_id in cfg.get("category_lists", {}).items():
                sub = [p for p in products if p.get("category") == cat]
                ci = build_issue(sub, day, history, {**cfg, "max_per_category": cfg["items_per_issue"]},
                                 title=f"New in {cat}: handpicked finds")
                if len(ci["items"]) < 2:
                    continue
                ccid = prov.create_draft(f"GSD {issue['date']} {cat}", ci["subject"], ci["html"], [list_id],
                                         gs.env("NEWSLETTER_SENDER_EMAIL"),
                                         gs.env("NEWSLETTER_SENDER_NAME", "Going Social Deals"), ci["preheader"])
                if gs.production_enabled("NEWSLETTER_SEND"):
                    prov.send_now(ccid)
                extra.append({"category": cat, "campaign_id": ccid, "items": [r["key"] for r in ci["items"]]})
        if extra:
            record["category_issues"] = extra
    except gs.HttpError as e:
        record.update(status="failed", error=f"HTTP {e.status}: {e.body[:200]}")
    history[issue["date"]] = record
    gs.save_json(HISTORY, history)
    gs.log(NAME, f"issue {issue['date']}: {record['status']}")
    return 0 if record["status"] != "failed" else 1


if __name__ == "__main__":
    sys.exit(main())
