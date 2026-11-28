#!/usr/bin/env python3
"""Validate data/seo/keyword-map.json and render docs/seo/keyword-map.md.

Checks: every query is backed by the saved autocomplete evidence file, every product ASIN exists in
data/products.json, every 'existing' target page exists in deals-site/, and no cluster carries invented
metrics (volume/difficulty/traffic/position fields are rejected).

Run:  python3 scripts/seo_keyword_map.py [--check]
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MAP = ROOT / "data" / "seo" / "keyword-map.json"
DOC = ROOT / "docs" / "seo" / "keyword-map.md"
FORBIDDEN = {"volume", "search_volume", "difficulty", "kd", "traffic", "position", "rank", "cpc"}


def load(path=MAP):
    return json.loads(Path(path).read_text())


def evidence_queries(km, root=ROOT):
    ev = json.loads((root / km["evidence_file"]).read_text())
    seen = set()
    for seed, sugg in ev["suggestions"].items():
        seen.add(seed.lower())
        if isinstance(sugg, list):
            seen |= {s.lower() for s in sugg}
    return seen


def validate(km, root=ROOT):
    """List of problems (empty = valid)."""
    problems = []
    seen = evidence_queries(km, root)
    asins = {p.get("asin") for p in json.loads((root / "data" / "products.json").read_text())}
    ids = set()
    for c in km["clusters"]:
        cid = c.get("id", "?")
        if cid in ids:
            problems.append(f"{cid}: duplicate cluster id")
        ids.add(cid)
        if FORBIDDEN & {k.lower() for k in c}:
            problems.append(f"{cid}: invented metric field {sorted(FORBIDDEN & set(c))}")
        for q in c.get("queries", []):
            if q.lower() not in seen:
                problems.append(f"{cid}: query without evidence: {q}")
        for a in c.get("products", []):
            if a not in asins:
                problems.append(f"{cid}: unknown product {a}")
        if str(c.get("target_status", "")).startswith("existing"):
            page = c["target"].split("#")[0].lstrip("/")
            if not (root / "deals-site" / page).exists():
                problems.append(f"{cid}: target page missing: {c['target']}")
    return problems


def render(km):
    lines = [f"# Keyword map ({km['updated']})", "",
             f"Market: {km['market']}. Source data: `data/seo/keyword-map.json` (validated by `scripts/seo_keyword_map.py`).", "",
             f"**Evidence:** {km['evidence_note']}", "",
             f"**Metrics:** {km['metrics_policy']}.", "",
             "| Priority | Cluster | Intent | Target page | Status | Products | Example queries (autocomplete) |",
             "|---|---|---|---|---|---|---|"]
    order = {"high": 0, "medium": 1, "low": 2}
    for c in sorted(km["clusters"], key=lambda c: (order.get(c["priority"], 3), c["id"])):
        q = "; ".join(c["queries"][:3]) + (f" (+{len(c['queries']) - 3})" if len(c["queries"]) > 3 else "")
        lines.append(f"| {c['priority']} | {c['id']} | {c['intent']} | `{c['target']}` | {c['target_status']} | "
                     f"{len(c['products'])} | {q} |")
    lines += ["", "## Cluster notes", ""]
    for c in km["clusters"]:
        lines += [f"### {c['id']} ({c['intent']}, {c['priority']})",
                  f"- Target: `{c['target']}` ({c['target_status']})" + (f"; also `{c['also']}`" if c.get("also") else ""),
                  f"- Queries: {', '.join(c['queries'])}",
                  f"- Products: {', '.join(c['products'])}",
                  f"- Notes: {c['notes']}",
                  "- Volume / difficulty / position: unknown until Search Console data", ""]
    lines += ["## Excluded queries (wrong intent for us)", ""]
    for x in km["excluded"]:
        lines.append(f"- {', '.join(x['queries'])}: {x['reason']}")
    return "\n".join(lines) + "\n"


def main(argv=None):
    argv = argv if argv is not None else sys.argv[1:]
    km = load()
    problems = validate(km)
    for p in problems:
        print("PROBLEM", p)
    if "--check" not in argv:
        DOC.parent.mkdir(parents=True, exist_ok=True)
        DOC.write_text(render(km))
        print(f"wrote {DOC.relative_to(ROOT)}: {len(km['clusters'])} clusters")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
