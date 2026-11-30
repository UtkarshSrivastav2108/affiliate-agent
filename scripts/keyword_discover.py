#!/usr/bin/env python3
"""Keyword discovery from Google autocomplete (real searches, no invented volumes) for every product type we list.

For each seed below that has not been fetched yet, ask Google autocomplete (suggestqueries.google.com, gl=in; Hindi
seeds with hl=hi) and keep the suggestions as evidence in data/seo/autocomplete-2026-11-29.json (the evidence file
scripts/seo_keyword_map.py validates against). Suggestions are grouped into a new cluster in data/seo/keyword-map.json
when at least MIN_QUERIES survive the intent filter (no price/rate/"under N" queries: we never state prices; no
photo/wallpaper/DIY/recipe/benefit queries: not shopping, or claims we can't make). The guide writer
(scripts/guide_writer.py) then writes guides for the new clusters.

  python3 scripts/keyword_discover.py run [--limit N]     # morning run; a no-op once every seed is fetched
"""
import argparse
import datetime as dt
import json
import re
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gs_common as gs  # noqa: E402

NAME = "keyword-discover"
MAP = gs.DATA / "seo" / "keyword-map.json"
MIN_QUERIES = 3
DROP = re.compile(r"\b20\d\d\b|kab hai|date\b|price|prise|rate|\bunder\b|\brs\b|₹|\d{3,}|amazon|flipkart|meesho|myntra|ajio|photo|image|wallpaper|"
                  r"\bdp\b|dikha|png|drawing|sketch|diy|recipe|workshop|benefit|meaning|song|status|video|near me|wholesale|"
                  r"दिखाएं|फोटो|प्राइस|रेट|डिजाइन फोटो|ऑनलाइन", re.I)
# (cluster id, priority, [seeds]) — product types we list today. Hindi (Devanagari) seeds are fetched with hl=hi.
SEEDS = [
    ("ganesh-murti-ghar", "high", ["ganesh ji ki murti ghar me", "गणेश जी की मूर्ति घर में"]),
    ("hanuman-murti-car", "medium", ["hanuman ji ki murti car me", "hanuman idol for"]),
    ("shiv-murti-ghar", "high", ["shiv ji ki murti ghar me", "शिव जी की मूर्ति घर में"]),
    ("agarbatti", "high", ["agarbatti kaun si", "best agarbatti for", "अगरबत्ती कौन सी"]),
    ("rudraksha-mala", "medium", ["rudraksha mala kaise", "rudraksha mala for"]),
    ("trishul-om-wall-art", "low", ["trishul for home", "om wall decor"]),
    ("radha-krishna-painting", "medium", ["radha krishna painting for", "radha krishna painting ghar me"]),
    ("tiffin-box", "medium", ["tiffin box for", "best tiffin box"]),
    ("kitchen-containers", "medium", ["kitchen containers set", "airtight containers for"]),
    ("room-heater", "high", ["room heater for", "room heater kaun sa", "best room heater for"]),
    ("shawl-women", "medium", ["shawl for women", "woolen shawl for"]),
    ("diffuser-humidifier", "low", ["aroma diffuser for", "humidifier for room"]),
    ("artificial-flowers", "low", ["artificial flowers for", "artificial plants for"]),
    ("flower-vase", "low", ["flower vase for", "ceramic vase for"]),
    ("photo-frame-collage", "medium", ["photo frame collage for", "wall photo frame for"]),
    ("doormat", "low", ["doormat for", "funny doormat"]),
    ("cushion-covers", "low", ["cushion covers for", "jute cushion cover"]),
    ("table-runner", "low", ["table runner for", "dining table runner"]),
    ("wall-shelves", "medium", ["wall shelf for", "floating shelves for"]),
    ("elephant-showpiece", "low", ["elephant showpiece for", "elephant statue for home"]),
    ("couple-showpiece", "low", ["couple showpiece for", "anniversary gift showpiece"]),
    ("scented-candles", "low", ["scented candles for", "scented candles gift"]),
    ("diya-tealight", "medium", ["tea light holder for", "diya stand for"]),
    ("dry-fruits-hamper", "medium", ["dry fruits gift hamper for", "dry fruit gift box"]),
    ("makeup-kit", "low", ["makeup kit for", "makeup kit for beginners"]),
    ("type-c-cable", "low", ["type c to c cable for", "fast charging cable for"]),
    ("keyboard-mouse", "low", ["wireless keyboard and mouse for"]),
    ("anniversary-gifts", "medium", ["anniversary gift for", "anniversary gift for parents"]),
    ("diwali-decor", "low", ["home decoration items for", "living room decor items"]),
    # Seasonal: 4th field = festival id in data/festivals.json. The guide writer writes these first while the festival
    # is 0-LEAD_DAYS away (scripts/guide_writer.py), so the page has weeks to get indexed before people shop.
    ("christmas-decor", "high", ["christmas decoration items for", "christmas gift ideas"], "christmas"),
    ("new-year-gifts", "high", ["new year gift for", "new year gift ideas"], "new-year"),
    ("winter-gifts", "medium", ["winter gift for"], None),
    ("lohri-sankranti-gifts", "high", ["lohri gift ideas", "makar sankranti gift ideas"], "makar-sankranti"),
    ("valentine-gifts", "high", ["valentine gift for", "valentine day gift ideas"], "valentines"),
    ("mahashivratri-gifts", "high", ["mahashivratri gift", "mahashivratri puja", "महाशिवरात्रि"], "maha-shivratri"),
    # Devotional / Vastu questions in Hindi (30 Nov research: these results are seller blogs and Hindi news, room for us)
    ("ghar-mein-murti-niyam", "high", ["ghar me kaun si murti nahi rakhni chahiye", "ghar ke mandir me"]),
    ("shiv-parivar-murti", "high", ["shiv parivar ki murti"]),
    ("shiv-photo-ghar-mein", "high", ["ghar me shiv ji ki photo", "shiv ji ki photo ghar me"]),
    ("puja-ghar-disha", "high", ["mandir kis disha mein", "पूजा घर"]),
    ("shivling-ghar-mein", "medium", ["shivling ghar me"]),
]


def suggest(q, opener=urllib.request.urlopen):
    hl = "hi" if re.search(r"[ऀ-ॿ]", q) else "en"
    u = "https://suggestqueries.google.com/complete/search?" + urllib.parse.urlencode({"client": "firefox", "hl": hl, "gl": "in", "q": q})
    with opener(urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0"}), timeout=15) as r:
        return [s for s in json.loads(r.read().decode("utf-8", "ignore"))[1] if isinstance(s, str)]


PLACEMENT = re.compile(r"kaha|kahan|rakh|lag[aā]|disha|direction|where|कहाँ|कहां|रख|लगा|दिशा", re.I)


def keep(q):
    """Real shopping/advice queries only. "photo" is dropped unless the query asks where to place one (wall picture)."""
    if len(q.split()) < 2:
        return False
    m = DROP.search(q)
    if m and m.group(0).lower() == "photo" and PLACEMENT.search(q) and not re.search(r"dikha|download|wallpaper|\bdp\b|hd\b", q, re.I):
        rest = DROP.sub(lambda x: "" if x.group(0).lower() == "photo" else x.group(0), q)
        return not DROP.search(rest)
    return not m


def run(limit=40, opener=urllib.request.urlopen, sleep=time.sleep, today=None):
    km = gs.load_json(MAP, {})
    ev_path = gs.ROOT / km["evidence_file"]
    ev = gs.load_json(ev_path, {})
    ev.setdefault("suggestions", {})
    ev.setdefault("fetched_extra", {})
    have = {c["id"] for c in km["clusters"]}
    added, fetched = [], 0
    for cid, prio, seeds, *rest in SEEDS:
        festival = rest[0] if rest else None
        if cid in have:
            continue
        queries = []
        for s in seeds:
            if s not in ev["suggestions"]:
                if fetched >= limit:
                    break
                try:
                    ev["suggestions"][s] = suggest(s, opener)
                    ev["fetched_extra"][s] = str(today or dt.date.today())
                except Exception as e:  # noqa: BLE001
                    gs.log(NAME, f"{s}: {type(e).__name__}")
                    continue
                fetched += 1
                sleep(1.5)
            queries += [q for q in ev["suggestions"].get(s, []) if keep(q)]
        queries = list(dict.fromkeys(q.lower() for q in queries))[:12]
        if len(queries) >= MIN_QUERIES and all(s in ev["suggestions"] for s in seeds):
            c = {"id": cid, "intent": "informational", "priority": prio, "queries": queries,
                 "source": "keyword_discover.py", "added": str(today or dt.date.today())}
            if festival:
                c["festival"] = festival
            km["clusters"].append(c)
            added.append(cid)
    gs.save_json(ev_path, ev)
    gs.save_json(MAP, km)
    out = {"fetched": fetched, "added_clusters": added}
    gs.log(NAME, json.dumps(out))
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--limit", type=int, default=40)
    a = ap.parse_args(argv)
    print(json.dumps(run(limit=a.limit)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
