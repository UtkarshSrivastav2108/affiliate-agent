#!/usr/bin/env python3
"""Affiliate link audit across every channel's output. Exit 1 on errors (used by predeploy_gate).

Checks every Amazon/network link found in:
  website     deals-site/**/*.html (incl. p/), deals-site/feed.xml          expected tag: web (campaign pages: campaign tag)
  telegram    generated posts for today's queue (data/queues/telegram-*.json), telegram_post.message() per product
  content     data/content/<latest>/*.json bundles (per-field channel), data/regional/calendar-*.json (IG/FB)
  community   data/community/items.json drafts (Reddit tag; Quora must have NO Amazon links)
  youtube     data/videos/*.json metadata
  newsletter  data/newsletter/issues/*                                         whatsapp  data/whatsapp/*.md
Rules: amazon links must be https://www.amazon.in/dp/<ASIN 10 chars>, carry exactly one tag= equal to the
channel's expected tracking ID (gs.amazon_tag(channel); partner tags from data/telegram-growth/channels.json and
campaign tags AMAZON_TAG_<CAMPAIGN> also accepted where they apply), no duplicate query parameters, no amzn.to
shortlinks (tag can't be verified); network links only on known hosts; a document with affiliate links must carry a
disclosure. Output: reports/link-audit-<date>.md + data/revenue/link-audit-latest.json.
"""
import datetime as dt
import glob
import html
import json
import re
import sys
import urllib.parse
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gs_common as gs  # noqa: E402

NAME = "link-audit"
URL_RE = re.compile(r"https?://[^\s\"'<>)\]\\]+")  # stops at quotes/brackets and JSON escape backslashes
DISCLOSURE_RE = re.compile(r"affiliate|#ad\b|amazon associate|commission|sponsored", re.I)
ASIN_PATH = re.compile(r"^/dp/[A-Z0-9]{10}/?$")


def partner_tags():
    regs = gs.load_json(gs.DATA / "telegram-growth" / "channels.json", {})
    items = regs.values() if isinstance(regs, dict) else regs
    out = set()
    for c in items if isinstance(items, (list, type({}.values()))) else []:
        if isinstance(c, dict) and c.get("amazon_tag"):
            out.add(c["amazon_tag"])
    return out


def check_url(url, channel, extra_ok=()):
    """List of (level, message) problems for one URL."""
    url = html.unescape(url).rstrip(".,;")
    u = urllib.parse.urlparse(url)
    host = u.netloc.lower()
    probs = []
    if host in ("amzn.to", "amzn.in", "a.co"):
        return [("warn", f"shortlink can't be verified: {url}")]
    if "amazon." in host:
        if not host.endswith("amazon.in"):
            probs.append(("error", f"not amazon.in: {url}"))
        pairs = urllib.parse.parse_qsl(u.query, keep_blank_values=True)
        names = [k for k, _ in pairs]
        if len(names) != len(set(names)):
            probs.append(("error", f"duplicate query parameter: {url}"))
        tags = [v for k, v in pairs if k == "tag"]
        if not tags:
            return probs + [("error", f"untagged Amazon link: {url}")]
        if len(tags) > 1:
            probs.append(("error", f"more than one tag: {url}"))
        if u.path.startswith("/dp/") and not ASIN_PATH.match(u.path):
            probs.append(("error", f"malformed ASIN path {u.path}: {url}"))
        elif not u.path.startswith("/dp/") and u.path not in ("", "/"):
            probs.append(("warn", f"not a /dp/<ASIN> product link: {url}"))
        expected = {gs.amazon_tag(channel)} | set(extra_ok)
        if tags and tags[0] not in expected:
            level = "error" if tags[0] not in gs.all_amazon_tags() else "warn"
            probs.append((level, f"tag '{tags[0]}' is not the {channel} tracking ID ({', '.join(sorted(t for t in expected if t))}): {url}"))
        return probs
    if any(host == h or host.endswith("." + h) for h in gs.NETWORK_HOSTS):
        return []
    return []


def audit_text(text, channel, where, findings, extra_ok=(), need_disclosure=True, forbid_amazon=False):
    urls = URL_RE.findall(text)
    aff = [x for x in urls if "amazon." in x or "amzn." in x or any(h in x for h in gs.NETWORK_HOSTS)]
    for url in aff:
        if forbid_amazon and ("amazon." in url or "amzn." in url):
            findings.append(("error", where, f"Amazon link not allowed here: {url}"))
            continue
        for level, msg in check_url(url, channel, extra_ok):
            findings.append((level, where, msg))
    if aff and need_disclosure and not DISCLOSURE_RE.search(text):
        findings.append(("error", where, "affiliate links without a disclosure"))
    return len(aff)


def audit(root=None):
    root = Path(root or gs.ROOT)
    site = root / "deals-site"
    findings, counts = [], {}
    camp = {v for k, v in __import__("os").environ.items() if k.startswith("AMAZON_TAG_") and v}
    try:  # campaign tracking IDs from .env (AMAZON_TAG_<CAMPAIGN_ID>)
        for line in (root / ".env").read_text().splitlines():
            if line.startswith("AMAZON_TAG_") and "=" in line and line.split("=", 1)[1].strip():
                camp.add(line.split("=", 1)[1].strip())
    except OSError:
        pass
    # website
    n = 0
    for f in sorted(site.rglob("*.html")):
        rel = f.relative_to(site).as_posix()
        if rel.startswith("google") or rel.startswith("zz-"):
            continue
        text = f.read_text(encoding="utf-8", errors="ignore")
        hrefs = " ".join(re.findall(r'href="([^"]+)"', text))
        extra = camp if rel.startswith("sale-") else ()
        page_channel = "instagram" if rel == "ig.html" else "web"  # Instagram link-in-bio page uses the Instagram ID
        c = audit_text(hrefs, page_channel, rel, findings, extra, need_disclosure=False)
        if c and not DISCLOSURE_RE.search(text):
            findings.append(("error", rel, "affiliate links without a disclosure"))
        n += c
    counts["website"] = n
    feed = site / "feed.xml"
    if feed.exists():
        t = feed.read_text(encoding="utf-8", errors="ignore")
        counts["pinterest feed"] = audit_text(t, "pinterest", "feed.xml", findings, need_disclosure=False)
    # telegram: posts for the current queue + one generated message per eligible product
    try:
        import telegram_post as tp
        tag = gs.amazon_tag("telegram")
        ok, _ = gs.eligible_products(gs.load_json(gs.DATA / "products.json", []))
        n = 0
        for p in ok:
            n += audit_text(tp.message(p, tag), "telegram", f"telegram message {gs.product_key(p)}", findings, partner_tags())
        counts["telegram (generated)"] = n
    except Exception as e:  # noqa: BLE001
        findings.append(("warn", "telegram", f"could not generate messages: {e}"))
    for qf in sorted(glob.glob(str(gs.DATA / "queues" / "*.json")))[-4:]:
        counts.setdefault("telegram queue", 0)
        counts["telegram queue"] += audit_text(Path(qf).read_text(), "telegram", Path(qf).name, findings, partner_tags(),
                                               need_disclosure=False)
    # content bundles (latest day)
    days = sorted(p for p in (gs.DATA / "content").glob("20*") if p.is_dir())
    if days:
        n = 0
        for f in sorted(days[-1].glob("*.json")):
            b = gs.load_json(f, {})
            for field, val in (b.items() if isinstance(b, dict) else []):
                if not isinstance(val, str):
                    val = json.dumps(val, ensure_ascii=False)
                ch = "telegram" if "telegram" in field else "instagram" if field.startswith(("ig", "instagram")) else \
                    "facebook" if field.startswith(("fb", "facebook")) else "whatsapp" if "whatsapp" in field else \
                    "newsletter" if "newsletter" in field else "web"
                n += audit_text(val, ch, f"content/{days[-1].name}/{f.name}:{field}", findings, partner_tags(),
                                need_disclosure=False)
        counts["content bundles"] = n
    cals = sorted((gs.DATA / "regional").glob("calendar-*.json"))
    if cals:
        counts["regional calendar"] = audit_text(cals[-1].read_text(), "instagram", cals[-1].name, findings,
                                                 {gs.amazon_tag("facebook")}, need_disclosure=False)
    # community drafts
    items = gs.load_json(gs.DATA / "community" / "items.json", {})
    if isinstance(items, dict) and isinstance(items.get("items"), (list, dict)):
        items = items["items"]
    n = 0
    for it in (items.values() if isinstance(items, dict) else items or []):
        if not isinstance(it, dict):
            continue
        draft = it.get("draft") or ""
        if isinstance(draft, dict):
            draft = draft.get("text") or json.dumps(draft, ensure_ascii=False)
        if not draft:
            continue
        quora = it.get("platform") == "quora"
        n += audit_text(draft, "quora" if quora else "reddit", f"community {it.get('id', '?')}", findings,
                        forbid_amazon=quora)
    counts["community drafts"] = n
    # youtube / newsletter / whatsapp
    n = 0
    for f in sorted((gs.DATA / "videos").glob("*.json")):
        if f.name == "manifest.json":
            continue
        n += audit_text(f.read_text(errors="ignore"), "youtube", f"videos/{f.name}", findings)
    counts["youtube metadata"] = n
    n = 0
    for f in sorted((gs.DATA / "newsletter" / "issues").glob("*"))[-4:]:
        n += audit_text(f.read_text(errors="ignore"), "newsletter", f"newsletter/{f.name}", findings)
    counts["newsletter"] = n
    n = 0
    for f in sorted((gs.DATA / "whatsapp").glob("*.md"))[-3:]:
        n += audit_text(f.read_text(errors="ignore"), "whatsapp", f"whatsapp/{f.name}", findings)
    counts["whatsapp"] = n
    return findings, counts


def main(argv=None):
    findings, counts = audit()
    errors = [f for f in findings if f[0] == "error"]
    warns = [f for f in findings if f[0] == "warn"]
    today = dt.date.today()
    L = [f"# Affiliate link audit ({today})", "", f"Errors: {len(errors)} · Warnings: {len(warns)}", "",
         "| Source | Affiliate links checked |", "|---|---|"] + [f"| {k} | {v} |" for k, v in counts.items()]
    L += ["", "Expected tracking IDs: " + ", ".join(f"{ch}={gs.amazon_tag(ch)}" for ch in gs.CHANNEL_TAG_ENV), ""]
    for title, rows in (("Errors", errors), ("Warnings", warns)):
        if rows:
            L += [f"## {title}", ""] + [f"- {w}: {m}" for _, w, m in rows[:200]] + [""]
    out = gs.ROOT / "reports" / f"link-audit-{today}.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(L) + "\n")
    gs.save_json(gs.DATA / "revenue" / "link-audit-latest.json",
                 {"date": str(today), "errors": len(errors), "warnings": len(warns), "counts": counts,
                  "findings": [{"level": a, "where": b, "message": c} for a, b, c in findings[:500]]})
    print(f"link audit: {sum(counts.values())} affiliate links, {len(errors)} errors, {len(warns)} warnings -> {out.relative_to(gs.ROOT)}")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
