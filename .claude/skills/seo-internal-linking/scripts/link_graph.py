#!/usr/bin/env python3
"""Read-only internal-link graph of the static site in deals-site/ (stdlib only, no network).

Reports: inbound link count per page, click depth from the homepage (BFS over <a href>), orphan pages
(indexable, zero inbound links from other pages), deep pages (depth > 3), broken internal links,
indexable pages unreachable from the homepage, and the anchor texts pointing at each page.
Pretty URLs (/picks -> picks.html) and directory URLs (/ -> index.html) are resolved like Netlify does.

Usage:
  python3 .claude/skills/seo-internal-linking/scripts/link_graph.py [--site deals-site] [--json]
Exit code: 0 = no orphans/broken links, 1 otherwise. Never edits files.
"""
import argparse
import json
import re
import sys
from collections import defaultdict, deque
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlparse

BASE_HOST = "goingsocial-deals.netlify.app"
SKIP_FILES = re.compile(r"^google[0-9a-f]+\.html$")


class Links(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.links, self.noindex = [], False
        self._a = None

    def handle_starttag(self, tag, attrs):
        a = {k.lower(): (v or "") for k, v in attrs}
        if tag == "meta" and a.get("name", "").lower() == "robots" and "noindex" in a.get("content", "").lower():
            self.noindex = True
        if tag == "a" and a.get("href"):
            self._a = [a["href"], ""]
            self.links.append(self._a)

    def handle_endtag(self, tag):
        if tag == "a":
            self._a = None

    def handle_data(self, data):
        if self._a is not None:
            self._a[1] += data


def resolve(site, page_rel, href):
    """Internal href -> page path relative to site, None for external/non-page, '' for broken."""
    u = urlparse(href)
    if u.scheme in ("mailto", "tel", "javascript", "data") or (u.netloc and u.netloc != BASE_HOST):
        return None
    if not u.path and (u.fragment or u.query):
        return None  # same-page anchor
    path = u.path
    if not path.startswith("/"):
        path = "/" + (Path(page_rel).parent / path).as_posix()
    parts = []
    for seg in path.split("/"):
        if seg == "..":
            parts and parts.pop()
        elif seg not in ("", "."):
            parts.append(seg)
    rel = "/".join(parts)
    if path.endswith("/") or rel == "":
        rel = (rel + "/index.html").lstrip("/")
    f = site / rel
    if f.suffix and f.suffix != ".html":
        return None if f.exists() else ""  # assets: only report if missing? treat as non-page
    if f.suffix == "":
        f = f / "index.html" if f.is_dir() else f.with_suffix(".html")
    return f.relative_to(site).as_posix() if f.exists() else ""


def redirect_sources(site):
    """Exact source paths of the site's Netlify _redirects file (comments and splat rules ignored)."""
    f = Path(site) / "_redirects"
    out = set()
    if f.exists():
        for line in f.read_text(encoding="utf-8", errors="replace").splitlines():
            parts = line.split()
            if len(parts) >= 2 and parts[0].startswith("/") and "*" not in parts[0] and ":" not in parts[0]:
                out.add(parts[0])
    return out


def graph(site):
    site = Path(site)
    pages, noindex = {}, set()
    for f in sorted(site.rglob("*.html")):
        if SKIP_FILES.match(f.name):
            continue
        rel = f.relative_to(site).as_posix()
        p = Links()
        p.feed(f.read_text(encoding="utf-8", errors="replace"))
        pages[rel] = p.links
        if p.noindex:
            noindex.add(rel)
    redirected = redirect_sources(site)
    inbound, anchors, out_edges, broken = defaultdict(set), defaultdict(lambda: defaultdict(int)), defaultdict(set), []
    for rel, links in pages.items():
        for href, text in links:
            tgt = resolve(site, rel, href)
            if tgt is None:
                continue
            if tgt == "" and urlparse(href).path in redirected:
                continue  # Netlify _redirects rule (e.g. /go/<deal> -> store): not a page, not broken
            if tgt == "":
                broken.append({"page": rel, "href": href})
                continue
            if tgt != rel:
                inbound[tgt].add(rel)
                out_edges[rel].add(tgt)
                t = re.sub(r"\s+", " ", text).strip()[:60]
                if t:
                    anchors[tgt][t] += 1
    depth = {"index.html": 0} if "index.html" in pages else {}
    q = deque(depth)
    while q:
        cur = q.popleft()
        for nxt in out_edges[cur]:
            if nxt not in depth:
                depth[nxt] = depth[cur] + 1
                q.append(nxt)
    indexable = [r for r in pages if r not in noindex]
    rows = []
    for rel in sorted(pages):
        rows.append({"page": rel, "indexable": rel not in noindex, "inbound": len(inbound[rel]),
                     "depth": depth.get(rel), "top_anchors": sorted(anchors[rel].items(), key=lambda x: -x[1])[:5]})
    res = {
        "pages": rows,
        "orphans": [r for r in indexable if r != "index.html" and not inbound[r]],
        "unreachable_from_home": [r for r in indexable if r not in depth],
        "deep_pages": [r for r in indexable if (depth.get(r) or 0) > 3],
        "broken_internal_links": broken,
    }
    res["summary"] = {"pages": len(pages), "indexable": len(indexable), "orphans": len(res["orphans"]),
                      "unreachable": len(res["unreachable_from_home"]), "deep": len(res["deep_pages"]),
                      "broken": len(broken)}
    return res


def to_text(res):
    s = res["summary"]
    out = [f"Pages {s['pages']} · indexable {s['indexable']} · orphans {s['orphans']} · unreachable {s['unreachable']} · "
           f"deep(>3) {s['deep']} · broken links {s['broken']}", "", "| Page | Indexable | Inbound | Depth | Top anchors |",
           "|---|---|---|---|---|"]
    for r in sorted(res["pages"], key=lambda r: (r["inbound"], r["page"])):
        anc = "; ".join(f"{t} ({n})" for t, n in r["top_anchors"]).replace("|", "/")
        out.append(f"| {r['page']} | {'yes' if r['indexable'] else 'no'} | {r['inbound']} | {r['depth']} | {anc} |")
    for k in ("orphans", "unreachable_from_home", "deep_pages"):
        if res[k]:
            out += ["", f"{k}: " + ", ".join(res[k])]
    if res["broken_internal_links"]:
        out += ["", "broken: " + ", ".join(f"{b['page']} -> {b['href']}" for b in res["broken_internal_links"][:30])]
    return "\n".join(out)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--site", default="deals-site")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    res = graph(a.site)
    print(json.dumps(res, indent=1, ensure_ascii=False) if a.json else to_text(res))
    return 1 if res["orphans"] or res["broken_internal_links"] else 0


if __name__ == "__main__":
    sys.exit(main())
