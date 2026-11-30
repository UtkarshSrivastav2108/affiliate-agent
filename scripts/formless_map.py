#!/usr/bin/env python3
"""Map a Formless Realm reel to one of the owner's Wishlink products (shown at the top of the Instagram bio pages).

  python3 scripts/formless_map.py add --asin B0GGRWS65G --wishlink https://www.wishlink.com/share/6er8xa \\
          --reel "Ravana reel 2 Dec" [--label "शिव जी की मूर्ति"]
  python3 scripts/formless_map.py list
  python3 scripts/formless_map.py remove --asin B0GGRWS65G
The product must be in the live catalogue (data/products.json) and the link must be a wishlink.com link.
After a change: commit + push; the next scheduled build/deploy (or any manual deploy) shows it on /ig.html,
/devotional.html and /shiv-ji-ki-painting-aur-murti.html (newest first, up to 4).
"""
import argparse
import datetime as dt
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MAP = ROOT / "data" / "formless-wishlink-map.json"


def load(path=None):
    path = path or MAP
    try:
        d = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        d = {}
    d.setdefault("items", [])
    return d


def save(d, path=None):
    (path or MAP).write_text(json.dumps(d, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def add(asin, wishlink, reel, label="", today=None, path=None, products=None):
    asin = asin.strip().upper()
    if not re.fullmatch(r"[A-Z0-9]{10}", asin):
        raise ValueError("ASIN must be 10 letters/digits")
    if not re.match(r"^https://(www\.)?wishlink\.com/", wishlink.strip()):
        raise ValueError("link must start with https://www.wishlink.com/ or https://wishlink.com/")
    products = products if products is not None else json.loads((ROOT / "data" / "products.json").read_text())
    if not any(str(p.get("asin", "")).upper() == asin for p in products):
        raise ValueError(f"{asin} is not in the live catalogue (data/products.json); add the product first")
    d = load(path)
    d["items"] = [i for i in d["items"] if str(i.get("asin", "")).upper() != asin]
    d["items"].append({"asin": asin, "wishlink": wishlink.strip(), "reel": reel.strip(), "label_hi": label.strip(),
                       "added": str(today or dt.date.today())})
    save(d, path)
    return d


def main(argv=None):
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("add")
    a.add_argument("--asin", required=True)
    a.add_argument("--wishlink", required=True)
    a.add_argument("--reel", required=True)
    a.add_argument("--label", default="")
    r = sub.add_parser("remove")
    r.add_argument("--asin", required=True)
    sub.add_parser("list")
    x = ap.parse_args(argv)
    if x.cmd == "add":
        try:
            add(x.asin, x.wishlink, x.reel, x.label)
        except ValueError as e:
            print(f"not added: {e}")
            return 1
        print(f"added {x.asin.upper()} (newest first on the bio pages after the next deploy)")
    elif x.cmd == "remove":
        d = load()
        d["items"] = [i for i in d["items"] if str(i.get("asin", "")).upper() != x.asin.upper()]
        save(d)
        print(f"removed {x.asin.upper()}")
    for i in sorted(load()["items"], key=lambda i: i.get("added", ""), reverse=True):
        print(f"{i['added']}  {i['asin']}  {i['reel']}  {i['wishlink']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
