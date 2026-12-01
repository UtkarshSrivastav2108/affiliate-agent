#!/usr/bin/env python3
"""Read-only on-page + indexability audit of the static site in deals-site/ (stdlib only, no network).

Checks per HTML page: <title>, meta description, canonical, meta robots, H1 count, Open Graph / Twitter
tags, visible word count (thin-page signal), images without alt, affiliate links without rel=sponsored,
affiliate disclosure. Site level: duplicate titles/descriptions, sitemap vs files (missing, noindex in
sitemap, indexable pages not in sitemap), robots.txt.

Usage:
  python3 .claude/skills/seo-site-audit/scripts/site_audit.py [--site deals-site] [--base URL] [--json] [--markdown]
Exit code: 0 = no errors (warnings allowed), 1 = at least one error.
It never edits files. Thresholds are heuristics for review, not Google rules.
"""
import argparse
import json
import re
import sys
import xml.etree.ElementTree as ET
from collections import defaultdict
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlparse

BASE = "https://goingsocial-deals.netlify.app"
AFFILIATE_HOSTS = ("amazon.in", "amzn.to", "amzn.in", "flipkart.com", "fktr.in", "meesho.com", "myntra.com",
                   "myntr.it", "wishlink.com", "ekaro.in", "earnkaro.com", "linkredirect.in", "linksredirect.com")
DISCLOSURE_RE = re.compile(r"(affiliate|commission|as an amazon associate)", re.I)
SKIP_FILES = re.compile(r"^google[0-9a-f]+\.html$")
THIN_WORDS = 250
TITLE_MAX, DESC_MIN, DESC_MAX = 65, 70, 165


class Page(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.title, self.meta, self.links, self.imgs, self.anchors = "", {}, [], [], []
        self.h1 = 0
        self.text = []
        self._in = []

    def handle_starttag(self, tag, attrs):
        a = {k.lower(): (v or "") for k, v in attrs}
        self._in.append(tag)
        if tag == "meta":
            k = (a.get("name") or a.get("property") or "").lower()
            if k:
                self.meta[k] = a.get("content", "")
        elif tag == "link" and "canonical" in a.get("rel", "").lower().split():
            self.links.append(a.get("href", ""))
        elif tag == "img":
            self.imgs.append(a)
        elif tag == "a":
            self.anchors.append(a)
        elif tag == "h1":
            self.h1 += 1

    def handle_endtag(self, tag):
        while self._in:
            if self._in.pop() == tag:
                break

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if self._in and self._in[-1] == tag:
            self._in.pop()

    def handle_data(self, data):
        if not self._in:
            self.text.append(data)
            return
        if "title" in self._in:
            self.title += data
        if not any(t in ("script", "style", "noscript", "template", "title") for t in self._in):
            self.text.append(data)


def parse(path):
    p = Page()
    p.feed(path.read_text(encoding="utf-8", errors="replace"))
    return p


def url_to_file(site, url, base=BASE):
    u = urlparse(url)
    if u.netloc and u.netloc != urlparse(base).netloc:
        return None
    path = u.path or "/"
    f = site / path.lstrip("/")
    if path.endswith("/"):
        f = f / "index.html"
    if f.suffix == "" and not f.is_dir():
        f = f.with_suffix(".html")
    return f


def is_affiliate(href):
    host = urlparse(href).netloc.lower()
    return any(host == h or host.endswith("." + h) for h in AFFILIATE_HOSTS)


def audit(site, base=BASE):
    site = Path(site)
    findings = []
    add = lambda sev, page, check, detail: findings.append({"severity": sev, "page": page, "check": check, "detail": detail})
    pages = {}
    for f in sorted(site.rglob("*.html")):
        if SKIP_FILES.match(f.name):
            continue
        pages[f.relative_to(site).as_posix()] = parse(f)

    titles, descs = defaultdict(list), defaultdict(list)
    indexable = set()
    for rel, p in pages.items():
        robots = p.meta.get("robots", "").lower()
        noindex = "noindex" in robots
        if not noindex:
            indexable.add(rel)
        t = re.sub(r"\s+", " ", p.title).strip()
        d = p.meta.get("description", "").strip()
        if not t:
            add("error", rel, "title", "missing <title>")
        else:
            titles[t].append(rel)
            if len(t) > TITLE_MAX:
                add("warning", rel, "title", f"{len(t)} chars (may be truncated in results)")
        if not d:
            add("error" if not noindex else "warning", rel, "meta-description", "missing")
        else:
            descs[d].append(rel)
            if not DESC_MIN <= len(d) <= DESC_MAX:
                add("warning", rel, "meta-description", f"{len(d)} chars (aim {DESC_MIN}-{DESC_MAX})")
        if not p.links:
            add("warning" if noindex else "error", rel, "canonical", "missing")
        else:
            c = p.links[0]
            if not c.startswith("https://"):
                add("error", rel, "canonical", f"not absolute https: {c}")
            elif urlparse(c).netloc != urlparse(base).netloc:
                add("error", rel, "canonical", f"points to another host: {c}")
            else:
                target = url_to_file(site, c, base)
                if target is None or not target.exists():
                    add("error", rel, "canonical", f"target file missing: {c}")
                elif target.relative_to(site).as_posix() != rel:
                    add("info", rel, "canonical", f"canonicalised to {c}")
        if not noindex and p.h1 != 1:
            add("warning", rel, "h1", f"{p.h1} <h1> elements (expect 1)")
        for k in ("og:title", "og:description", "og:image"):
            if not noindex and not p.meta.get(k):
                add("warning", rel, "open-graph", f"missing {k}")
        words = len(re.findall(r"[A-Za-zऀ-ॿ]{2,}", " ".join(p.text)))
        if not noindex and words < THIN_WORDS:
            add("warning", rel, "thin-content", f"~{words} visible words; review whether the page has unique value")
        no_alt = [i.get("src", "") for i in p.imgs if "alt" not in i]
        if no_alt:
            add("warning", rel, "img-alt", f"{len(no_alt)} <img> without alt attribute (alt=\"\" is fine for decorative)")
        aff = [a for a in p.anchors if is_affiliate(a.get("href", ""))]
        bad_rel = [a.get("href") for a in aff if "sponsored" not in a.get("rel", "").lower()]
        if bad_rel:
            add("error", rel, "rel-sponsored", f"{len(bad_rel)} affiliate links without rel=sponsored, e.g. {bad_rel[0][:80]}")
        if aff and not DISCLOSURE_RE.search(" ".join(p.text)):
            add("error", rel, "disclosure", "affiliate links but no visible affiliate disclosure")

    for t, rels in titles.items():
        if len(rels) > 1:
            add("error", ", ".join(rels), "duplicate-title", t[:90])
    for d, rels in descs.items():
        if len(rels) > 1:
            add("warning", ", ".join(rels), "duplicate-description", d[:90])

    sm = site / "sitemap.xml"
    in_sitemap = set()
    if not sm.exists():
        add("error", "sitemap.xml", "sitemap", "missing")
    else:
        try:
            # page URLs only: <image:loc> entries (guide photos in the image sitemap) are not pages
            locs = [e.text.strip() for e in ET.parse(sm).getroot().iter()
                    if e.tag in ("loc", "{http://www.sitemaps.org/schemas/sitemap/0.9}loc") and e.text]
        except ET.ParseError as e:
            locs = []
            add("error", "sitemap.xml", "sitemap", f"invalid XML: {e}")
        for loc in locs:
            f = url_to_file(site, loc, base)
            if f is None:
                add("error", "sitemap.xml", "sitemap", f"foreign URL: {loc}")
                continue
            if not f.exists():
                add("error", "sitemap.xml", "sitemap", f"URL has no file: {loc}")
                continue
            rel = f.relative_to(site).as_posix()
            in_sitemap.add(rel)
            if rel not in indexable:
                add("error", "sitemap.xml", "sitemap", f"noindex page listed: {loc}")
        for rel in sorted(indexable - in_sitemap):
            add("warning", rel, "sitemap", "indexable page not in sitemap.xml")

    rb = site / "robots.txt"
    if not rb.exists():
        add("warning", "robots.txt", "robots", "missing")
    else:
        txt = rb.read_text()
        if re.search(r"(?im)^disallow:\s*/\s*$", txt):
            add("error", "robots.txt", "robots", "Disallow: / blocks the whole site")
        if "sitemap:" not in txt.lower():
            add("warning", "robots.txt", "robots", "no Sitemap: line")

    summary = {s: sum(1 for f in findings if f["severity"] == s) for s in ("error", "warning", "info")}
    summary.update(pages=len(pages), indexable=len(indexable), in_sitemap=len(in_sitemap))
    return {"summary": summary, "findings": findings}


def to_markdown(res):
    s = res["summary"]
    out = [f"Pages {s['pages']} · indexable {s['indexable']} · in sitemap {s['in_sitemap']} · "
           f"errors {s['error']} · warnings {s['warning']} · info {s['info']}", "",
           "| Severity | Page | Check | Detail |", "|---|---|---|---|"]
    order = {"error": 0, "warning": 1, "info": 2}
    for f in sorted(res["findings"], key=lambda f: (order[f["severity"]], f["check"], f["page"])):
        out.append(f"| {f['severity']} | {f['page']} | {f['check']} | {f['detail'].replace('|', '/')} |")
    return "\n".join(out)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--site", default="deals-site")
    ap.add_argument("--base", default=BASE)
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--markdown", action="store_true")
    a = ap.parse_args(argv)
    res = audit(a.site, a.base)
    print(json.dumps(res, indent=1, ensure_ascii=False) if a.json else to_markdown(res))
    return 1 if res["summary"]["error"] else 0


if __name__ == "__main__":
    sys.exit(main())
