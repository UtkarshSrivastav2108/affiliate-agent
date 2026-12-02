#!/usr/bin/env python3
"""Daily guide writer: two new buying guides per day (one English, one Hindi), for a keyword cluster we have
not covered yet (data/seo/keyword-map.json = Google autocomplete evidence). Fully automatic, no approval step:
a guide is published only if it passes every check below; otherwise nothing is published and the reason is logged.

  python3 scripts/guide_writer.py run [--dry-run]    # morning run (cloud): one English + one Hindi guide per day
  python3 scripts/guide_writer.py next                # which topic/language would be written next

Writer: the Claude CLI with no tools at all (it only writes from the facts we give it: our catalogue titles/blurbs).
Checks (validate()): every field present; slug new and URL-safe; title <= 39 chars (fits 60 with the site name);
description 70-155; 3-7 picks, every ASIN in today's catalogue, no duplicates; >= 3 "how to choose" points;
3-6 FAQs; no prices, ratings, reviews, discounts, "commission", medical or guarantee claims; Hindi guides must be
mostly Devanagari. Accepted guides go to data/seo/guides-auto.json (read by scripts/guide_data.py -> build_site).
Log: data/seo/guide-writer-log.json.
"""
import argparse
import datetime as dt
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gs_common as gs  # noqa: E402
import guide_data  # noqa: E402

NAME = "guide-writer"
AUTO = guide_data.AUTO_FILE
LOG = gs.DATA / "seo" / "guide-writer-log.json"
KEYWORDS = gs.DATA / "seo" / "keyword-map.json"
SKIP_CLUSTERS = {"bluetooth-speaker"}            # audio: Amazon pays 0% under Rs 3,000; we do not promote it
HINDI_MIN = 0.45  # Hindi guides may keep everyday English words (Christmas, LED, canvas) as people search them
LEAD_DAYS = 55
DEVOTIONAL_TOPIC = re.compile(r"shiv|mahadev|murti|puja|mandir|ganesh|hanuman|agarbatti|rudraksha|trishul|radha|car-dashboard")   # festival guides are written first while the festival is 0-55 days away (time to get indexed)


def festival_days(cluster, today):
    """Days until the cluster's festival (data/festivals.json), None if the cluster has no festival or no known date."""
    fid = cluster.get("festival")
    if not fid:
        return None
    import campaigns
    for y in (today.year, today.year + 1):
        ev = campaigns.find_event(fid, y)
        if ev and ev["date"] >= today:
            return (ev["date"] - today).days
    return None
PRIORITY = {"high": 0, "medium": 1, "low": 2}
BANNED = re.compile(r"₹|\brs\.?\s?\d|\binr\b|\bprice[sd]? (is|are|of)\b|\b\d+%\s*off\b|discount|commission|"
                    r"\b\d(\.\d)?\s*(stars?|/\s*5)\b|\bratings\b|star rating|\brated \d|\bwell[- ]rated\b|\breviews\b|"
                    r"\b(customer|buyer|user|verified) reviews?\b|guarantee|\bcure[sd]?\b|\bdisease|"
                    r"cheapest|lowest price|best price|कीमत \d|रुपये में|रेटिंग|कमीशन|गारंटी", re.I)
NEGATED = re.compile(r"\b(not|no|never) (a |any )?guarantee[sd]?\b|गारंटी नहीं|कोई गारंटी", re.I)  # disclaimers are fine
SLUG_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+){1,8}$")
ASIN_RE = re.compile(r"^[A-Z0-9]{10}$")
CATEGORY_PAGE = {"Shiva Paintings": "devotional.html", "Devotional": "devotional.html", "Deity Paintings": "devotional.html",
                 "Keychains": "devotional.html", "Home Decor": "home-decor.html", "Gifts & Decor": "home-decor.html",
                 "Home & Kitchen": "home-kitchen.html", "Electronics": "electronics.html", "Personal Care": "grooming.html",
                 "Beauty": "grooming.html", "Car Dashboard Idols": "car.html", "Car Accessories": "car.html", "Fashion": "fashion.html"}
FIELDS = ("slug", "h1", "title", "crumb", "desc", "intro", "col", "caption", "picks", "choose", "faq", "note", "link_label")


def load_log():
    return gs.load_json(LOG, [])


def covered():
    have = {(g.get("cluster"), g.get("lang", "en")) for g in guide_data.GUIDES if g.get("cluster")}
    return have | set(guide_data.HANDWRITTEN_COVERAGE)


def next_topic(today=None, log=None, lang=None):
    """(cluster dict, lang) for the next guide (only `lang` when given), or (None, None) when everything is covered."""
    log = log if log is not None else load_log()
    clusters = [c for c in gs.load_json(KEYWORDS, {}).get("clusters", []) if c["id"] not in SKIP_CLUSTERS]
    day0 = today or dt.date.today()
    festival_ids = {c["id"] for c in clusters if c.get("festival")}
    failed_recent = {(x["cluster"], x["lang"]) for x in log[-40:] if x.get("status") != "published"
                     and x.get("date", "") >= str(day0 - dt.timedelta(days=1 if x["cluster"] in festival_ids else 7))}
    last = next((g.get("lang", "en") for g in reversed(gs.load_json(AUTO, []))), "hi")
    order = ["hi", "en"] if last == "en" else ["en", "hi"]
    if lang:
        order = [lang]
    have = covered()
    day = today or dt.date.today()
    try:  # what worked yesterday (scripts/performance_learner.py): heavier categories are written first among equals
        import performance_learner as pl
        weights = pl.load().get("category_weight") or {}
    except Exception:  # noqa: BLE001
        pl, weights = None, {}

    def learned(c):
        if not pl:
            return 0.0
        page = pl.topic_category(" ".join([c["id"], *(c.get("seeds") or []), *(c.get("keywords") or [])][:20]))
        return float(weights.get(page, 0) or 0)

    def rank(c):
        days = festival_days(c, day)
        devotional = 0 if DEVOTIONAL_TOPIC.search(c["id"]) else 1   # our strongest niche first among equals
        return (0, days, 0, 0) if days is not None else (1, PRIORITY.get(c.get("priority"), 3), -learned(c), devotional)
    def in_window(c):  # festival clusters only while the festival is 0-LEAD_DAYS away; others always
        if not c.get("festival"):
            return True
        days = festival_days(c, day)
        return days is not None and days <= LEAD_DAYS
    for lang in order:
        todo = [c for c in clusters if (c["id"], lang) not in have and (c["id"], lang) not in failed_recent and in_window(c)]
        todo.sort(key=rank)
        if todo:
            return todo[0], lang
    return None, None


def catalogue():
    return gs.load_json(gs.DATA / "products.json", [])


def example():
    g = next(x for x in guide_data.GUIDES if x["slug"] == "how-to-choose-mixer-grinder")
    return {k: g[k] for k in FIELDS if k in g} | {"steps_h": g["steps_h"], "steps": g["steps"]}


def prompt(cluster, lang, products, today):
    days = festival_days(cluster, dt.date.fromisoformat(str(today))) if cluster.get("festival") else None
    festival_note = (f" The occasion ({cluster['festival']}) is coming up: advise ordering a week or two before it so items "
                     "arrive in time. Never state how many days are left or promise delivery dates (the page stays up for "
                     "years)." if days is not None else "")
    cat = "\n".join(f'{p["asin"]} | {p.get("category", "")} | {p["title"]} | {p.get("blurb", "")}' for p in products)
    lang_rule = ("Write every visible text field in simple, natural HINDI (Devanagari script), the way a person in a Tier 2 "
                 "Indian town talks. Brand names and units may stay in English. The slug is romanised Hindi of the H1, "
                 "e.g. 'tiffin-box-kaise-chune'. title, crumb and link_label are in Hindi too, and the slug must differ from any English guide. Keep English words to brand/product names and words people really search in English; the intro, description and every FAQ "
                 "answer must be mostly Devanagari." if lang == "hi" else
                 "Write in plain Indian English for a first-time online shopper. Short sentences.")
    return f"""You write one buying guide for an Indian shopping site that links to Amazon India.

Topic (Google autocomplete searches people really make): {json.dumps(cluster["queries"], ensure_ascii=False)}
Search intent: {cluster.get("intent", "")}
{lang_rule}

Our catalogue today (ASIN | category | title | blurb). Pick 3 to 7 products that truly fit the topic. If fewer than
3 fit, answer exactly NO_FIT and nothing else.
{cat}

Hard rules:
- Facts about a product may come ONLY from its title/blurb above; say "as listed" (Hindi: "listing के अनुसार").
- Never mention prices, discounts, ratings, stars, reviews, sales figures, stock, delivery, commission or guarantees.
  No medical or health claims. Vastu or religious customs are described as traditions, never as rules or results.
- General buying advice (sizes, materials, safety, care) must be common, verifiable knowledge.
- Answer first: the intro's first sentence directly answers the main search question; each FAQ answer starts with the
  direct answer, then one or two sentences of detail (AI answer engines quote such self-contained passages).
- title: at most 39 characters, no year. desc: 70 to 155 characters. 3-6 FAQs that match the searches above.
- Answer with ONE JSON object only (no markdown fence), with exactly these keys, in the same shape as this example:
{json.dumps(example(), ensure_ascii=False)}
"steps_h"/"steps" are optional. "picks" items are [ASIN, short name, best for, why]; "choose" items are [bold lead, text].
Today is {today}.{festival_note}"""


TOOLS_OFF = ["--model", "sonnet", "--permission-mode", "dontAsk", "--tools", "",
             "--disallowedTools", "Read,Write,Edit,Bash,Glob,Grep,NotebookEdit,Agent,Task,WebSearch,WebFetch",
             "--strict-mcp-config", "--mcp-config", '{"mcpServers":{}}']


def ask_claude(text, timeout=600):
    import discover_trending as dtr  # reuses the CLI path and the credential-free environment
    with tempfile.TemporaryDirectory() as td:
        r = subprocess.run([dtr.CLAUDE, "-p", text, *TOOLS_OFF], cwd=td, capture_output=True, text=True,
                           timeout=timeout, env=dtr._safe_env())
    if r.returncode:
        raise RuntimeError(dtr.auth_problem(r.stdout + r.stderr) or f"claude exit {r.returncode}")
    return r.stdout


def parse(out):
    out = out.strip()
    if out.startswith("NO_FIT"):
        return None
    m = re.search(r"\{.*\}", out, re.S)
    if not m:
        raise ValueError("no JSON object in the answer")
    return json.loads(m.group(0))


def devanagari_share(text):
    letters = [c for c in text if c.isalpha()]
    return sum("ऀ" <= c <= "ॿ" for c in letters) / max(1, len(letters))


def validate(g, lang, products, existing_slugs, site_name="Going Social Deals"):
    """List of problems (empty = publishable)."""
    errs = [f"missing {k}" for k in FIELDS if not g.get(k)]
    if errs:
        return errs
    asins = {p["asin"] for p in products}
    if not SLUG_RE.match(g["slug"]) or g["slug"] in existing_slugs:
        errs.append("slug invalid or already used")
    if len(f'{g["title"]} | {site_name}') > 60:
        errs.append("title too long")
    if re.search(r"\b20\d\d\b", g["title"] + g["h1"]):
        errs.append("no year in title or H1 (it goes stale)")
    if not 70 <= len(g["desc"]) <= 155:
        errs.append("description length")
    picks = g["picks"]
    if not (isinstance(picks, list) and 3 <= len(picks) <= 7) or any(not (isinstance(x, list) and len(x) == 4) for x in picks):
        errs.append("picks must be 3-7 items of [asin, name, best_for, why]")
    else:
        ids = [x[0] for x in picks]
        if len(set(ids)) != len(ids) or any(not ASIN_RE.match(str(a)) or a not in asins for a in ids):
            errs.append("pick not in today's catalogue or duplicated")
    if not (isinstance(g["choose"], list) and len(g["choose"]) >= 3 and all(isinstance(x, list) and len(x) == 2 for x in g["choose"])):
        errs.append("need >= 3 choose points")
    if not (isinstance(g["faq"], list) and 3 <= len(g["faq"]) <= 6 and all(isinstance(x, list) and len(x) == 2 for x in g["faq"])):
        errs.append("need 3-6 FAQs")
    if g.get("steps") and not (isinstance(g["steps"], list) and g.get("steps_h")):
        errs.append("steps without steps_h")
    text = json.dumps({k: v for k, v in g.items() if k != "slug"}, ensure_ascii=False)
    text = NEGATED.sub(" ", text)
    hit = BANNED.search(text)
    if hit:
        errs.append(f"banned wording: {hit.group(0)!r}")
    if lang == "hi" and devanagari_share(" ".join([g["h1"], g["intro"], g["desc"]] + [a for _, a in g["faq"]])) < HINDI_MIN:
        errs.append("not mostly Hindi")
    return errs


def run(dry_run=False, today=None, ask=None, langs=("en", "hi"), per_day=1):
    """Up to per_day guides per language per day (morning run 1, evening run --per-day 2 => four a day since
    3 Dec 2026, owner: "seo kro aur jda"). Returns the last entry (or a status)."""
    today = today or dt.date.today()
    out = {"status": "done today"}
    for lang in langs:
        if sum(x.get("date") == str(today) and x.get("status") == "published" and x.get("lang") == lang
               for x in load_log()) >= per_day:
            continue
        out = write_one(lang, dry_run, today, ask)
    return out


def write_one(lang, dry_run=False, today=None, ask=None):
    today = today or dt.date.today()
    log = load_log()
    cluster, lang = next_topic(today, log, lang)
    if not cluster:
        return {"status": "all clusters covered"}
    products = catalogue()
    entry = {"date": str(today), "cluster": cluster["id"], "lang": lang}
    text, g, problems = prompt(cluster, lang, products, today), None, []
    for attempt in range(2):  # a rejected draft gets one rewrite with the exact problems
        try:
            g = parse((ask or ask_claude)(text))
        except Exception as e:  # noqa: BLE001
            entry.update(status="writer error", reason=str(e)[:160])
            g = None
            break
        if g is None:
            entry.update(status="no fit", reason="fewer than 3 catalogue products fit")
            break
        g["picks"] = [list(x) for x in g.get("picks", [])]
        g["choose"] = [list(x) for x in g.get("choose", [])]
        g["faq"] = [list(x) for x in g.get("faq", [])]
        problems = validate(g, lang, products, {x["slug"] for x in guide_data.GUIDES})
        if not problems:
            break
        text = (prompt(cluster, lang, products, today) + "\n\nYour previous answer was rejected for: " + "; ".join(problems)
                + ". Fix exactly these problems and answer with the full JSON object again.")
    if g is not None:
        if problems:
            entry.update(status="rejected", reason="; ".join(problems)[:300])
        else:
            cats = [next((p.get("category") for p in products if p["asin"] == a), "") for a, *_ in g["picks"]]
            page = max(set(cats), key=cats.count)
            g.update(cluster=cluster["id"], published=str(today), auto=True,
                     link_from=[CATEGORY_PAGE[page]] if page in CATEGORY_PAGE else [])
            if lang == "hi":
                g["lang"] = "hi"
            entry.update(status="published" if not dry_run else "dry run ok", slug=g["slug"])
            if not dry_run:
                auto = gs.load_json(AUTO, [])
                auto.append(g)
                gs.save_json(AUTO, auto)
    if not dry_run:
        log.append(entry)
        gs.save_json(LOG, log[-200:])
    gs.log(NAME, json.dumps(entry, ensure_ascii=False))
    return entry


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--dry-run", action="store_true")
    r.add_argument("--per-day", type=int, default=1)
    sub.add_parser("next")
    a = ap.parse_args(argv)
    if a.cmd == "next":
        c, lang = next_topic()
        print(f"{c['id']} ({lang})" if c else "all clusters covered")
        return 0
    print(json.dumps(run(dry_run=a.dry_run, per_day=a.per_day), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
