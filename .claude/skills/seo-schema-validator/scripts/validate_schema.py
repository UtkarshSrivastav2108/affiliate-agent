#!/usr/bin/env python3
"""Read-only JSON-LD validator for deals-site/ (stdlib only, no network).

Going Social Deals is an affiliate site, not a merchant: structured data must never claim offers,
prices, availability, ratings or reviews (we have no authorized source for them, and we do not sell).
Checks every <script type="application/ld+json"> block:
  - parses as JSON (object, list or @graph)
  - FORBIDDEN keys anywhere: offers, aggregateRating, review, price, priceCurrency, availability,
    lowPrice, highPrice -> error
  - Organization/WebSite: name + url; WebSite SearchAction target has {search_term_string} + query-input
  - BreadcrumbList: itemListElement positions 1..n, each with name, items with absolute https URLs
  - Article/BlogPosting: headline, author or publisher, ISO dates
  - Product: name + image; warns that without offers/review/rating it is plain markup (no product rich
    result) and that the name must appear on the page
  - FAQPage: every question text must be visible on the page (no hidden FAQ markup)
Usage:
  python3 .claude/skills/seo-schema-validator/scripts/validate_schema.py [--site deals-site] [--json]
Exit 0 = no errors. Not a replacement for Google's Rich Results Test; run that on deployed URLs too.
"""
import argparse
import json
import re
import sys
from html.parser import HTMLParser
from pathlib import Path

FORBIDDEN = {"offers", "aggregaterating", "review", "price", "pricecurrency", "availability", "lowprice", "highprice"}
ISO = re.compile(r"^\d{4}-\d{2}-\d{2}([T ][\d:.]+([+-]\d{2}:?\d{2}|Z)?)?$")
SKIP_FILES = re.compile(r"^google[0-9a-f]+\.html$")


class LD(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.blocks, self.text = [], []
        self._ld = None
        self._skip = 0

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "script" and (a.get("type") or "").lower() == "application/ld+json":
            self._ld = []
        elif tag in ("script", "style"):
            self._skip += 1

    def handle_endtag(self, tag):
        if tag == "script" and self._ld is not None:
            self.blocks.append("".join(self._ld))
            self._ld = None
        elif tag in ("script", "style") and self._skip:
            self._skip -= 1

    def handle_data(self, data):
        if self._ld is not None:
            self._ld.append(data)
        elif not self._skip:
            self.text.append(data)


def nodes(obj):
    if isinstance(obj, list):
        for x in obj:
            yield from nodes(x)
    elif isinstance(obj, dict):
        if "@graph" in obj:
            yield from nodes(obj["@graph"])
        if "@type" in obj:
            yield obj


def walk_keys(obj, path=""):
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield k, f"{path}.{k}" if path else k
            yield from walk_keys(v, f"{path}.{k}" if path else k)
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield from walk_keys(v, f"{path}[{i}]")


def types(n):
    t = n.get("@type")
    return {x.lower() for x in (t if isinstance(t, list) else [t]) if isinstance(x, str)}


def norm(s):
    return re.sub(r"\s+", " ", str(s)).strip().lower()


def check_page(rel, html):
    p = LD()
    p.feed(html)
    text = norm(" ".join(p.text))
    out = []
    add = lambda sev, msg: out.append({"severity": sev, "page": rel, "detail": msg})
    counts = {}
    for raw in p.blocks:
        try:
            data = json.loads(raw)
        except json.JSONDecodeError as e:
            add("error", f"JSON-LD does not parse: {e}")
            continue
        for k, path in walk_keys(data):
            if k.lower() in FORBIDDEN:
                add("error", f"forbidden key '{path}' (affiliate site: no offers/prices/ratings/reviews)")
        for n in nodes(data):
            ts = types(n)
            for t in ts:
                counts[t] = counts.get(t, 0) + 1
            if ts & {"organization", "website"}:
                for k in ("name", "url"):
                    if not n.get(k):
                        add("error", f"{'/'.join(sorted(ts))} missing {k}")
            if "website" in ts and n.get("potentialAction"):
                acts = n["potentialAction"] if isinstance(n["potentialAction"], list) else [n["potentialAction"]]
                for act in acts:
                    tgt = act.get("target")
                    tgt = tgt.get("urlTemplate", "") if isinstance(tgt, dict) else str(tgt or "")
                    if "{search_term_string}" not in tgt or "search_term_string" not in str(act.get("query-input", "")):
                        add("error", "SearchAction needs target with {search_term_string} and matching query-input")
            if "breadcrumblist" in ts:
                items = n.get("itemListElement") or []
                if not items:
                    add("error", "BreadcrumbList without itemListElement")
                for i, it in enumerate(items, 1):
                    if it.get("position") != i:
                        add("error", f"BreadcrumbList position {it.get('position')} at index {i}")
                    if not it.get("name") and not (isinstance(it.get("item"), dict) and it["item"].get("name")):
                        add("error", f"BreadcrumbList item {i} missing name")
                    item = it.get("item")
                    url = item.get("@id") if isinstance(item, dict) else item
                    if url and not str(url).startswith("https://"):
                        add("error", f"BreadcrumbList item {i} URL not absolute https: {url}")
                    if not url and i < len(items):
                        add("error", f"BreadcrumbList item {i} (not last) missing item URL")
            if ts & {"article", "blogposting", "newsarticle"}:
                if not n.get("headline"):
                    add("error", "Article missing headline")
                if not (n.get("author") or n.get("publisher")):
                    add("warning", "Article without author or publisher")
                for k in ("datePublished", "dateModified"):
                    if n.get(k) and not ISO.match(str(n[k])):
                        add("error", f"Article {k} not ISO 8601: {n[k]}")
            if "product" in ts:
                if not n.get("name"):
                    add("error", "Product missing name")
                elif norm(n["name"])[:40] not in text:
                    add("error", "Product name not visible on the page")
                if not n.get("image"):
                    add("warning", "Product without image")
                add("info", "Product has no offers/review/rating by design: valid markup, no product rich result")
            if "faqpage" in ts:
                for q in n.get("mainEntity") or []:
                    name = norm(q.get("name", ""))
                    if name and name[:60] not in text:
                        add("error", f"FAQ question not visible on page: {q.get('name', '')[:70]}")
    return out, counts


def validate(site):
    site = Path(site)
    findings, totals, pages_with = [], {}, 0
    for f in sorted(site.rglob("*.html")):
        if SKIP_FILES.match(f.name):
            continue
        rel = f.relative_to(site).as_posix()
        out, counts = check_page(rel, f.read_text(encoding="utf-8", errors="replace"))
        findings += out
        if counts:
            pages_with += 1
        for t, c in counts.items():
            totals[t] = totals.get(t, 0) + c
    summary = {s: sum(1 for x in findings if x["severity"] == s) for s in ("error", "warning", "info")}
    summary.update(pages_with_jsonld=pages_with, types=totals)
    return {"summary": summary, "findings": findings}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--site", default="deals-site")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    res = validate(a.site)
    if a.json:
        print(json.dumps(res, indent=1, ensure_ascii=False))
    else:
        s = res["summary"]
        print(f"pages with JSON-LD {s['pages_with_jsonld']} · types {s['types']} · errors {s['error']} · "
              f"warnings {s['warning']} · info {s['info']}")
        for x in res["findings"]:
            if x["severity"] != "info":
                print(f"{x['severity']:7} {x['page']}: {x['detail']}")
    return 1 if res["summary"]["error"] else 0


if __name__ == "__main__":
    sys.exit(main())
