#!/usr/bin/env python3
"""Daily owner pack on Telegram: one ready-to-post Formless Realm story + two ready Quora answers.

Instagram has no API for stories with a link sticker and Quora has no posting API, so the owner posts these by hand
(2 minutes). Everything else is automatic: every morning this script
  1. picks today's story: a Hindi guide question (FAQ) + a licensed, Claude-checked topic photo (guide_photos),
     preferring the category that worked best (performance_learner weights) and anything not used in 21 days;
  2. draws a 1080x1920 story (full-bleed photo, Hindi question, "#ad · affiliate link", arrow where the link sticker
     goes, photo credit) and sends it to the owner's private chat with the bot, with the link to put in the sticker;
  3. sends two "ready" Quora drafts (devotional first) that were not sent before, question link + answer text.
The owner's chat id is learned once they send /start to the bot (daily_run.owner_chat_id). Until then nothing is
sent and nothing is marked as sent. History: data/history/story-pack.json.

  python3 scripts/story_pack.py run [--dry-run] [--out DIR]     # DIR: also save the story image there
"""
import argparse
import datetime as dt
import json
import re
import sys
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gs_common as gs  # noqa: E402

NAME = "story-pack"
HISTORY = gs.DATA / "history" / "story-pack.json"
W, H = 1080, 1920
REUSE_DAYS = 21
SHIV, GANESH = "हर हर महादेव", "गणपति बप्पा मोरया"
DEVOTIONAL = re.compile(r"shiv|mahadev|hanuman|ganesh|pooja|puja|idol|murti|buddha|vastu|god|temple|spiritual|bhagwan", re.I)
STICKER_TEXT = "पूरा जवाब पढ़ें"


def load_history():
    h = gs.load_json(HISTORY, {})
    h = h if isinstance(h, dict) else {}
    h.setdefault("stories", [])
    h.setdefault("quora_sent", [])
    return h


def candidates(guides, photos_db):
    """[(guide, question, photo_key)] for Hindi guides with a checked photo."""
    import guide_photos as gp
    out = []
    for g in guides:
        if g.get("lang") != "hi":
            continue
        keys = [k for k in (g["slug"], f"{g['slug']}--v2", f"{g['slug']}--v3") if gp.photo(k, photos_db)]
        if not keys:
            continue
        for n, qa in enumerate((g.get("faq") or [])[:3]):
            out.append((g, qa[0], keys[n % len(keys)]))
    return out


def pick(guides, photos_db, history, today, weights=None):
    """Today's (guide, question, photo_key) or None: best category first, then not used recently."""
    import performance_learner as pl
    weights = weights if weights is not None else (pl.load().get("category_weight") or {})
    recent = {(s["guide"], s["question"]) for s in history["stories"]
              if (today - dt.date.fromisoformat(s["date"])).days < REUSE_DAYS}
    last_used = {s["photo"]: s["date"] for s in history["stories"]}
    pool = [c for c in candidates(guides, photos_db) if (c[0]["slug"], c[1]) not in recent]
    if not pool:
        return None
    def score(c):
        g, q, key = c
        lf = g.get("link_from") or ""
        lf = " ".join(lf) if isinstance(lf, (list, tuple)) else str(lf)
        cat = pl.topic_category(" ".join([g["slug"], g["h1"], lf])) or lf
        return (-float(weights.get(cat, 0) or 0), last_used.get(key, ""), g["slug"], q)
    return sorted(pool, key=score)[0]


def draw(question, kicker, photo, out):
    """The story image (same layout as the first hand-made week)."""
    import guide_images as gi
    import guide_photos as gp
    from PIL import Image, ImageDraw, ImageOps
    vr = gi._fonts()
    if not vr:
        return False
    img = ImageOps.fit(Image.open(gp.ROOT / photo["file"]).convert("RGB"), (W, H), Image.LANCZOS, centering=(0.5, 0.42))
    d = ImageDraw.Draw(img, "RGBA")
    for y in range(0, 900):
        d.line([(0, y), (W, y)], fill=(12, 2, 16, int(215 * (1 - y / 900) ** 1.3)))
    for y in range(1150, H):
        d.line([(0, y), (W, y)], fill=(12, 2, 16, int(200 * ((y - 1150) / (H - 1150)) ** 1.1)))
    kf = vr._font("deva", 40)
    d.rounded_rectangle((70, 170, 70 + kf.getlength(kicker) + 56, 240), radius=35, fill=(255, 140, 0, 230))
    d.text((98, 220), kicker, font=kf, fill=(255, 255, 255, 255), anchor="ls")
    af, lab = vr._font("latin", 32), "#ad · affiliate link"
    d.rounded_rectangle((W - 110 - af.getlength(lab), 178, W - 70, 234), radius=28, fill=(0, 0, 0, 150))
    d.text((W - 90, 217), lab, font=af, fill=(255, 255, 255, 235), anchor="rs")
    size = 92
    while True:
        lines = gi._wrap(vr, question.split(), size, W - 140)
        if len(lines) <= 4 or size <= 60:
            break
        size -= 4
    y = 300
    for ln in lines[:4]:
        y += size
        gi._words(d, vr, ln, 70, y, size, (255, 255, 255, 255))
        y += int(size * 0.32)
    cf, cta = vr._font("deva", 52), "जवाब इस लिंक में"
    cw = cf.getlength(cta)
    d.rounded_rectangle(((W - cw) / 2 - 40, 1168, (W + cw) / 2 + 40, 1254), radius=43, fill=(12, 2, 16, 215))
    d.text(((W - cw) / 2, 1228), cta, font=cf, fill=(255, 255, 255, 255), anchor="ls")
    ax = W // 2
    d.line([(ax, 1268), (ax, 1336)], fill=(255, 255, 255, 240), width=8)
    d.polygon([(ax - 26, 1324), (ax + 26, 1324), (ax, 1358)], fill=(255, 255, 255, 240))
    lic = photo["license"].upper()
    lic = "CC0" if lic == "CC0" else "Public Domain" if lic == "PDM" else f"CC BY {photo.get('license_version') or ''}".strip()
    credit = f"Photo: {(photo.get('creator') or 'Openverse')[:40]}, {lic}, via Openverse"
    d.text((W // 2, 1640), credit, font=vr._font("latin", 26), fill=(255, 255, 255, 215), anchor="ms")
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    img.save(out, optimize=True)
    return True


def wishlink_post_for_guide(g):
    """A Wishlink post (reel with tagged products) on the same topic as the guide: car guides -> a post with a car
    idol, Shiva guides -> a post with a Shiva painting/idol. None when nothing matches."""
    data = gs.load_json(gs.DATA / "wishlink-links.json", {})
    posts = data.get("posts", []) if isinstance(data, dict) else []
    products = {str(p.get("asin", "")).upper(): p for p in gs.load_json(gs.DATA / "products.json", [])}
    want = ("Car Dashboard Idols",) if re.search(r"car|dashboard", g["slug"]) else \
           ("Shiva Paintings", "Deity Paintings", "Devotional") if re.search(r"shiv|mahadev|murti|buddha", g["slug"]) else ()
    if not want:
        return None
    hits = [x for x in posts if any((products.get(str(a).upper()) or {}).get("category") in want for a in x.get("asins", []))]
    return hits[-1] if hits else None


def quora_today(history, n=2):
    import community_common as cc
    items = cc.load_items()
    ready = [i for i in items.values() if i.get("status") == "ready" and i.get("draft") and i["id"] not in history["quora_sent"]
             and not re.search(r"commission|कमीशन", i["draft"], re.I)]
    ready.sort(key=lambda i: (0 if DEVOTIONAL.search(i.get("title", "")) else 1, -(i.get("score") or 0)))
    return ready[:n]


def tg(method, fields, files=None, token=None, opener=None):
    """Telegram Bot API call (multipart when a file is attached)."""
    token = token or gs.env("TELEGRAM_BOT_TOKEN")
    url = f"https://api.telegram.org/bot{token}/{method}"
    if files:
        b = uuid.uuid4().hex
        body = b""
        for k, v in fields.items():
            body += f"--{b}\r\nContent-Disposition: form-data; name=\"{k}\"\r\n\r\n{v}\r\n".encode()
        for k, (name, data, ctype) in files.items():
            body += (f"--{b}\r\nContent-Disposition: form-data; name=\"{k}\"; filename=\"{name}\"\r\n"
                     f"Content-Type: {ctype}\r\n\r\n").encode() + data + b"\r\n"
        body += f"--{b}--\r\n".encode()
        req = urllib.request.Request(url, data=body, headers={"Content-Type": f"multipart/form-data; boundary={b}"})
    else:
        req = urllib.request.Request(url, data=urllib.parse.urlencode(fields).encode())
    with (opener or urllib.request.urlopen)(req, timeout=60) as r:
        res = json.loads(r.read().decode())
    if not res.get("ok"):
        raise RuntimeError(str(res)[:200])
    return res


def run(dry_run=False, out_dir=None, today=None, chat=None, opener=None, guides=None):
    import daily_run
    import guide_photos as gp
    day = today or dt.date.today()
    hist = load_history()
    if any(s["date"] == str(day) for s in hist["stories"]):
        gs.log(NAME, f"already sent today ({day})")
        return 0
    if guides is None:
        import guide_data
        guides = guide_data.GUIDES
    db = gp.load()
    choice = pick(guides, db, hist, day)
    if not choice:
        gs.log(NAME, "no unused Hindi guide question with a checked photo; nothing to send")
        return 0
    g, question, key = choice
    photo = gp.photo(key, db)
    kicker = GANESH if re.search(r"car|ganesh|ganpati", g["slug"]) else SHIV if re.search(r"shiv|mahadev", g["slug"]) else "आज का सवाल"
    link = (f"{gs.SITE_URL}/guides/{g['slug']}.html?utm_source=instagram&utm_medium=story"
            f"&utm_campaign=formless-{day.isoformat()}")
    wl = wishlink_post_for_guide(g) if day.toordinal() % 3 == 0 else None   # every 3rd day: the owner's Wishlink reel
    if wl:
        link = wl["url"]
    tmp = Path(out_dir or (gs.ROOT / "data" / "media" / "previews")) / f"story-{day.isoformat()}.png"
    if not draw(question, kicker, photo, tmp):
        gs.log(NAME, "fonts or Pillow missing; story not drawn")
        return 0
    answers = quora_today(hist)
    if dry_run:
        gs.log(NAME, f"DRY RUN story {tmp.name}: {question} -> {link}; Quora {[a['id'] for a in answers]}")
        return 0
    state = gs.load_json(gs.DATA / "state.json", {})
    chat = chat or daily_run.owner_chat_id(state)
    if not chat:
        gs.log(NAME, "waiting: the owner has not sent /start to the bot yet, so nothing was sent (story drawn locally)")
        return 0
    gs.save_json(gs.DATA / "state.json", state)
    caption = (f"आज की Formless story ({day.strftime('%d %b')})\n\n"
               f"1) ये फोटो story में लगाएं\n2) Link sticker लगाएं, URL:\n{link}\n3) Sticker text: {STICKER_TEXT}\n"
               f"4) Sticker को सफ़ेद तीर के ठीक नीचे रखें। शाम 7-9 बजे पोस्ट करें।")
    tg("sendDocument", {"chat_id": chat, "caption": caption[:1000]},
       {"document": (tmp.name, tmp.read_bytes(), "image/png")}, opener=opener)
    for n, a in enumerate(answers, 1):
        text = (f"Quora जवाब {n}/{len(answers)}: question खोलें → Answer → नीचे का पूरा जवाब paste करें → Post\n"
                f"{a['url']}\n\n{a['draft'].strip()}")
        tg("sendMessage", {"chat_id": chat, "text": text[:4000], "disable_web_page_preview": "true"}, opener=opener)
        hist["quora_sent"].append(a["id"])
    hist["stories"].append({"date": str(day), "guide": g["slug"], "question": question, "photo": key, "link": link})
    gs.save_json(HISTORY, hist)
    gs.log(NAME, f"sent story ({g['slug']}: {question}) and {len(answers)} Quora answers to the owner")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--dry-run", action="store_true")
    r.add_argument("--out")
    a = ap.parse_args(argv)
    return run(dry_run=a.dry_run, out_dir=a.out)


if __name__ == "__main__":
    sys.exit(main())
