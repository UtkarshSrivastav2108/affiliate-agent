#!/usr/bin/env python3
"""Pinterest publisher via the official Pinterest API v5 (POST /v5/pins). Dry-run by default.

Needs in .env: PINTEREST_ACCESS_TOKEN (scopes pins:write, boards:read), PINTEREST_BOARD_ID
(or --board-id), and PINTEREST_PUBLISH=1 for live posting. Board IDs are never guessed.
Note: while the app has Trial access, Pinterest makes API-created pins visible only to the creator.

Creative: a licensed product image (image_source pa-api/network-feed/owner) if the product has one,
otherwise our own branded pin image from content/pins/ (no Amazon images are used).
Each pin links to an existing category/guide page with UTM tags (checked locally before publishing).
History: data/history/pinterest.json (idempotent by product key). Default 3 pins per run.

Usage: python3 scripts/auto_pinterest.py [--dry-run] [--limit 3] [--board-id ID]
"""
import argparse
import base64
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gs_common as gs  # noqa: E402

NAME = "pinterest"
API = "https://api.pinterest.com/v5/pins"
BRANDED = {"Shiva Paintings": "shiva-paintings", "Deity Paintings": "shiva-paintings", "Keychains": "keychains",
           "Devotional": "shiva-paintings", "Car Dashboard Idols": "dashboard-idols", "Home Decor": "home-decor",
           "Gifts & Decor": "home-decor", "Home & Kitchen": "kitchen"}


def branded_image(category):
    slug = BRANDED.get(category)
    if not slug:
        return None
    files = sorted((gs.ROOT / "content" / "pins").glob(f"*/{slug}.png"))
    return files[-1] if files else None


def build_pin(p, board_id):
    link = gs.destination_for(p, "pinterest", f"pin-{gs.product_key(p)}")
    if not gs.page_exists(link.split(gs.SITE_URL)[1]):
        return None, "destination page missing"
    if p.get("image_url") and p.get("image_source") in ("pa-api", "network-feed", "owner"):
        media = {"source_type": "image_url", "url": p["image_url"]}
    else:
        img = branded_image(p.get("category"))
        if not img:
            return None, "no licensed or branded image for this category"
        media = {"source_type": "image_base64", "content_type": "image/png",
                 "data": base64.b64encode(img.read_bytes()).decode()}
    desc = (f"{p.get('blurb', '').strip()} Well-rated pick; see today's price on the store. "
            f"Affiliate link.")[:500]
    return {"board_id": board_id, "title": p["title"][:100], "description": desc, "link": link,
            "alt_text": p["title"][:500], "media_source": media}, None


def publish(pin, token, opener=None):
    return gs.http_json("POST", API, headers={"Authorization": f"Bearer {token}"}, body=pin, opener=opener)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--limit", type=int, default=3)
    ap.add_argument("--board-id")
    a = ap.parse_args(argv)

    board = a.board_id or gs.env("PINTEREST_BOARD_ID")
    status, missing = gs.integration_status("PINTEREST_ACCESS_TOKEN")
    live = not a.dry_run and gs.production_enabled("PINTEREST_PUBLISH")
    if not board:
        missing.append("PINTEREST_BOARD_ID (or --board-id)")
    if missing:
        gs.log(NAME, f"{gs.NOT_CONFIGURED}: missing {', '.join(missing)}; running as dry run")
        live = False
    history = gs.History("pinterest")
    ok, rejected = gs.eligible_products(gs.load_json(gs.DATA / "products.json", []))
    # rotate categories so a run doesn't post three pins from the same category
    by_cat = {}
    for p in sorted(ok, key=lambda p: -(p.get("_score") or p.get("_stars") or 0)):
        by_cat.setdefault(p["category"], []).append(p)
    ok = []
    while any(by_cat.values()):
        for c in list(by_cat):
            if by_cat[c]:
                ok.append(by_cat[c].pop(0))
    done = 0
    for p in ok:
        if done >= a.limit:
            break
        key = gs.product_key(p)
        if history.done(key):
            continue
        pin, why = build_pin(p, board or "BOARD_ID_REQUIRED")
        if not pin:
            gs.log(NAME, f"skip {key}: {why}")
            continue
        if not live:
            gs.log(NAME, f"DRY RUN pin: {pin['title'][:60]} -> {pin['link']} ({pin['media_source']['source_type']})")
            done += 1
            continue
        try:
            res = publish(pin, gs.env("PINTEREST_ACCESS_TOKEN"))
            history.record(key, status="published", pin_id=res.get("id"), link=pin["link"])
            gs.log(NAME, f"published pin {res.get('id')} for {key}")
            done += 1
        except gs.HttpError as e:
            history.record(key, status="failed", error=str(e)[:300])
            gs.log(NAME, f"publish failed for {key}: {e}")
            if e.status in (401, 403):
                break  # permission problem; stop instead of hammering the API
    gs.log(NAME, f"done: {'published' if live else 'dry-run'} {done}, eligible {len(ok)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
