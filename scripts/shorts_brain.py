#!/usr/bin/env python3
"""Shorts brain: the Content Agent loop (owner, 2 Dec 2026) inside our daily Hindi product Shorts.

The owner's Content Agent (going-social/content-agent) runs research -> hook bank -> script + fact check -> video ->
frame check -> publish -> learn. Our product Shorts (video_pipeline.py) already render, validate and publish every
day in the cloud, but every Short opened with the same line ("<product> ढूंढ रहे हैं?") and nothing learned from
views. This module adds the Content Agent's brain to that pipeline:

  research  Public YouTube channel feeds (no API key, no page scraping) of Hindi product / devotional / home Shorts
            channels. A video with >= OUTLIER_X times its channel's median views is an outlier: its title (the hook)
            goes into the hook bank with its pattern. Channels are found by a WebSearch-only Claude agent.
  hook      For each product, a no-tools Claude agent writes 3 Hindi hooks in today's pattern (best learned pattern,
            untried ones get a turn), from the product's own facts only. Each hook must pass deterministic checks
            (Hindi, length, no numbers / price / rating / superlatives / promises, names the product) and a no-tools
            fact check. Nothing passes -> the old hook line stays.
  frames    After render: a 6-frame contact sheet; a Read-only Claude agent checks Hindi text is readable and not cut
            off, a product photo is visible, the #ad label shows. "ok": false -> the video is not published.
  learn     3 days after upload: views vs our channel's median (public feed). >= HIT_X -> the pattern gains weight and
            the hook becomes an example; <= FLOP_X -> the pattern loses weight and one lesson is written that every
            later hook must obey.

No approval step (owner: no manual work). Every agent failure falls back to the old behaviour; nothing here can
stop a Short that would otherwise publish, except an explicit frame-check failure.

  python3 scripts/shorts_brain.py research [--discover]
  python3 scripts/shorts_brain.py learn
  python3 scripts/shorts_brain.py hook --product-id ASIN          # preview the hook for one product
  python3 scripts/shorts_brain.py status
Data: data/media/hook-bank.json
"""
import argparse
import datetime as dt
import hashlib
import html
import json
import re
import shutil
import statistics
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gs_common as gs  # noqa: E402

NAME = "shorts-brain"
OUTLIER_X, MIN_OUTLIER_VIEWS, LOOKBACK_DAYS = 3.0, 3000, 365   # a hook pattern stays valid for a year
MIN_CHANNEL_MEDIAN = 300   # channels whose typical Short gets fewer views teach nothing
HIT_X, FLOP_X, JUDGE_AFTER_DAYS = 1.5, 0.5, 3
MAX_CHANNELS, MAX_OUTLIERS, MAX_LESSONS = 30, 300, 12
FEED = "https://www.youtube.com/feeds/videos.xml?channel_id={}"
# Big Hindi Shorts channels (checked 2 Dec 2026 through their public feeds: typical Short 14k-1.3M views). Facts,
# gadgets and bhakti: their outliers teach opening patterns; the writer only borrows the pattern, never the claim.
SEED_CHANNELS = {"UCGdPm5Aq081vVD7ih9jZf6Q": "FactTechz", "UCS261lQDXjMvc8Jck-2CQEg": "Gyan Therapy",
                 "UCEk1jBxAl6fe-_G37G7huQA": "Bhajan Marg", "UCOhHO2ICt0ti9KAh-QHvttQ": "Technical Guruji",
                 "UCXUJJNoP1QupwsYIWFXmsZg": "Tech Burner", "UC1D1vdq169T7w5iJ45zZL5Q": "Technical Dost",
                 "UCYRTEJGse8mlO04orSyuDhA": "Facts With Faisal", "UCb_2aQH7ZcW8tvlnJvjW8rQ": "Live Hindi Facts",
                 "UC7ZivIYRB0fMSGh-THcTYbw": "Shemaroo Bhakti", "UCJSuvL_dMcLSI4-bLodNm8A": "Factified Hindi"}
UA = "Mozilla/5.0 (compatible; GoingSocialDeals/1.0)"
CHANNEL_ID = re.compile(r"UC[\w-]{22}")

PATTERNS = {   # the rest of the Short says what the product is for and its listed features: every hook leads into that
    "question": "ज़रूरत का सीधा सवाल (जैसे: पूजा घर के लिए हल्के धुएँ वाली अगरबत्ती ढूंढ रहे हैं?)",
    "placement": "सही जगह का सवाल, अगर तथ्यों में जगह हो (जैसे: कार डैशबोर्ड पर शिव जी की मूर्ति कैसे लगाएं?)",
    "mistake": "चुनते समय ध्यान रखने की एक बात जो तथ्यों में हो (जैसे: अगरबत्ती लेते समय धुएँ पर ध्यान ज़रूर दें)",
    "secret": "इस्तेमाल की एक काम की बात जो तथ्यों में हो (जैसे: शिव जी की पेंटिंग चुनने से पहले फ्रेम ज़रूर देखें)",
    "benefit": "तथ्यों में लिखा एक ठोस इस्तेमाल (जैसे: कार के डैशबोर्ड के लिए शिव जी की मूर्ति चाहिए?)",
    "curiosity": "किसी असली खासियत पर जिज्ञासा (जैसे: कैनवास वाली शिव जी की पेंटिंग देखी है?)",
}
BANNED = re.compile(
    r"[0-9०-९₹%]|कीमत|दाम|रुपय|रुपए|सस्त|छूट|ऑफ़र|ऑफर|डिस्काउंट|सेल\b|रेटिंग|स्टार|सबसे|नंबर\s*वन|गारंटी|कमीशन|"
    r"चमत्कार|इलाज|बीमारी|धन\b|पैसा|पैसे|किस्मत|भाग्य|अमीर|लक्ष्मी\s*आएगी|जादू|हैरान|यकीन|असर|कुछ और ही|"
    r"क्या (?:करती|करता|करते) है|क्या हुआ|बदल (?:जाएगा|जाएगी|देगा|देगी|देता|देती)|ज़िंदगी|जिंदगी|"
    r"price|discount|offer|sale|rating|star|best|guarantee|commission|cheap|miracle|cure|luck", re.I)
DEVANAGARI = re.compile(r"[ऀ-ॿ]")

WRITE_PROMPT = """You write the FIRST spoken line (the hook) of a 10-second Hindi YouTube Short about one product.
Audience: Indian viewers in small towns, simple everyday Hindi.

Pattern to use: {pattern} — {pattern_desc}

Openings that went viral on similar Hindi channels (titles of Shorts that got 3x or more their channel's usual views):
{examples}

Rules learned from our own past Shorts (obey every one):
{lessons}

FACTS — the only things you may say about the product:
- product (Hindi): {noun_hi}
- product (English): {noun_en}
- used for: {why_hi}
- features from its listing: {features}
- category: {category}

Write 3 different hooks in the given pattern. Each hook: Devanagari Hindi (a brand name may stay in Latin), 4 to 8
words (it must be spoken in under 3 seconds), names the product ({noun_hi}), no numbers, no price / discount / offer / rating, no "best" or "सबसे", no
promises about luck, money, health or results, nothing that is not in FACTS.
The rest of the video only says what the product is used for and its listed features, so the hook must lead into that.
Never imply that something happens, changes or works (no mystery effects like "देखिए क्या हुआ", "क्या करती है").
Reply with ONLY a JSON array: [{{"hook": "..."}}, {{"hook": "..."}}, {{"hook": "..."}}]"""

CHECK_PROMPT = """FACTS about a product: {facts}
A line for a short video about it: "{line}"
Does the line claim anything that FACTS do not support (quality, results, benefits, popularity, price, health, luck,
religious promises)? A line that hints at an effect, change or mystery result ("कुछ और ही हुआ", "देखिए क्या करती है")
is NOT supported. A plain question about a need, a use or a listed feature is fine.
Also judge whether it is natural, fluent everyday Hindi that a person would actually say (not repetitive or awkward).
Reply with ONLY JSON: {{"supported": true or false, "natural": true or false, "problem": "short reason or empty"}}"""

PATTERN_PROMPT = """These are titles of YouTube Shorts that got far more views than usual on Hindi channels.
For each, give the hook (the opening idea, in the title's own language, max 12 words) and its pattern, one of:
{patterns}, or "other".
Titles:
{titles}
Reply with ONLY a JSON array: [{{"video_id": "...", "hook": "...", "pattern": "..."}}]"""

DISCOVER_PROMPT = """Use web search only. Find up to 20 BIG YouTube channels (100,000+ subscribers, Shorts that often reach
hundreds of thousands of views) that post HINDI Shorts about: Amazon / Flipkart product finds and gadgets, kitchen and
home items, home decor, pooja items and Vastu tips, Mahadev / Shiva / Hanuman bhakti, car accessories.
Skip small or inactive channels and channels already listed here: {have}
For each give the channel URL exactly as seen in results (youtube.com/channel/UC... or youtube.com/@handle).
Reply with ONLY a JSON array: [{{"name": "...", "url": "..."}}]"""

FRAME_PROMPT = """Open the file sheet.jpg with the Read tool. It shows 6 frames of a vertical {language} product Short in time
order (left to right, top to bottom). The spoken lines are:
{lines}
Captions appear a few words at a time (word-by-word), so a frame showing only part of a line is correct.
Check: 1) every on-screen text is readable, not cut off at the edges, with no empty boxes or broken letters, and it is
in {language} (brand names may be in Latin letters); 2) a real product photo is visible in the first and the last frame
(middle frames may be animated text cards) and it plausibly shows the kind of product the lines talk about;
3) a small "#ad" label is visible; 4) nothing unrelated, offensive or visibly broken.
Reply with ONLY JSON: {{"ok": true or false, "problems": ["..."]}}"""

TOOLS_OFF = ["--model", "sonnet", "--permission-mode", "dontAsk", "--tools", "",
             "--disallowedTools", "Read,Write,Edit,Bash,Glob,Grep,NotebookEdit,Agent,Task,WebSearch,WebFetch",
             "--strict-mcp-config", "--mcp-config", '{"mcpServers":{}}', "--setting-sources", "",
             "--no-session-persistence"]
TOOLS_SEARCH = ["--model", "sonnet", "--permission-mode", "dontAsk", "--tools", "WebSearch", "--allowedTools",
                "WebSearch", "--strict-mcp-config", "--mcp-config", '{"mcpServers":{}}', "--setting-sources", "",
                "--no-session-persistence"]
TOOLS_READ = ["--model", "sonnet", "--permission-mode", "dontAsk", "--tools", "Read", "--allowedTools", "Read",
              "--strict-mcp-config", "--mcp-config", '{"mcpServers":{}}', "--setting-sources", "",
              "--no-session-persistence"]


# ------------------------------------------------------------------ storage

def bank_path():
    return gs.DATA / "media" / "hook-bank.json"


def load():
    b = gs.load_json(bank_path(), {})
    b.setdefault("channels", [])
    b.setdefault("outliers", [])
    b.setdefault("patterns", {})
    b.setdefault("lessons", [])
    b.setdefault("uses", {})
    for p in PATTERNS:
        b["patterns"].setdefault(p, {"weight": 0.0, "uses": 0, "hits": 0, "flops": 0})
    return b


def save(b):
    b["outliers"] = sorted(b["outliers"], key=lambda o: -float(o.get("ratio") or 0))[:MAX_OUTLIERS]
    b["lessons"] = b["lessons"][-MAX_LESSONS:]
    gs.save_json(bank_path(), b)


# ------------------------------------------------------------------ the Claude agents (all optional)

def _claude(prompt, flags, cwd=None, timeout=300):
    """(exit code, text). No CLI -> (127, ''). The environment carries no project secrets."""
    exe = shutil.which("claude")
    if not exe:
        return 127, ""
    try:
        import discover_trending as dtr
        env = dtr._safe_env()
    except Exception:  # noqa: BLE001
        import os
        env = {k: v for k, v in os.environ.items() if not re.search(r"TOKEN|SECRET|KEY|PASS|AUTH", k) or k == "CLAUDE_CODE_OAUTH_TOKEN"}
    with tempfile.TemporaryDirectory() as td:
        try:
            r = subprocess.run([exe, "-p", prompt, *flags, "--output-format", "text"], cwd=cwd or td, capture_output=True,
                               text=True, timeout=timeout, env=env, stdin=subprocess.DEVNULL)
        except subprocess.TimeoutExpired:
            return 124, ""
    return r.returncode, (r.stdout or "")


def parse_json(text, kind=list):
    pat = r"\[\s*[\{\"].*\]" if kind is list else r"\{.*\}"
    for m in reversed(list(re.finditer(r"```(?:json)?\s*(.*?)```", text, re.S))):
        try:
            v = json.loads(m.group(1))
            if isinstance(v, kind):
                return v
        except ValueError:
            pass
    m = re.search(pat, text, re.S)
    if m:
        try:
            v = json.loads(m.group(0))
            if isinstance(v, kind):
                return v
        except ValueError:
            pass
    return kind()


# ------------------------------------------------------------------ research: outliers from public feeds

def fetch(url, opener=None, timeout=25):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "en"})
    with (opener or urllib.request.urlopen)(req, timeout=timeout) as r:
        return r.read().decode("utf-8", "replace")


def parse_feed(xml):
    """[(video_id, title, views, published_date)] from a channel's public feed (latest 15 videos)."""
    out = []
    name = re.search(r"<title>(.*?)</title>", xml, re.S)
    for e in re.findall(r"<entry>.*?</entry>", xml, re.S):
        vid = re.search(r"<yt:videoId>(.*?)</yt:videoId>", e)
        views = re.search(r'views="(\d+)"', e)
        title = re.search(r"<title>(.*?)</title>", e, re.S)
        pub = re.search(r"<published>(.*?)</published>", e)
        if vid:
            out.append((vid.group(1), html.unescape(title.group(1)).strip() if title else "", int(views.group(1)) if views else 0,
                        pub.group(1)[:10] if pub else ""))
    return (html.unescape(name.group(1)).strip() if name else ""), out


def outliers_of(entries, channel, today):
    """Videos with >= OUTLIER_X x the channel median views (median over the feed), recent and big enough."""
    views = [v for _, _, v, _ in entries if v > 0]
    if len(views) < 5:
        return []
    med = max(statistics.median(views), 1)
    out = []
    for vid, title, v, pub in entries:
        try:
            age = (today - dt.date.fromisoformat(pub)).days
        except ValueError:
            continue
        if v >= OUTLIER_X * med and v >= MIN_OUTLIER_VIEWS and age <= LOOKBACK_DAYS and title:
            out.append({"video_id": vid, "title": title[:150], "views": v, "median": int(med), "ratio": round(v / med, 1),
                        "channel": channel, "published": pub})
    return out


def guess_pattern(text):
    t = text.lower()
    if re.search(r"कहाँ|कहां|where|किस दिशा|disha|kahan", t):
        return "placement"
    if re.search(r"गलती|mistake|मत करना|galti|never", t):
        return "mistake"
    if re.search(r"राज़|राज|secret|कम लोग|नहीं जानते|pata nahi|hidden", t):
        return "secret"
    if "?" in t or re.search(r"क्या|kya|kyun|क्यों|kaise|कैसे", t):
        return "question"
    if re.search(r"के लिए|for |liye", t):
        return "benefit"
    return "curiosity"


def resolve_channel(url, opener=None):
    """UC… id from a channel URL (direct, or one fetch of the @handle page). None when unknown."""
    m = CHANNEL_ID.search(url or "")
    if m and "/channel/" in url:
        return m.group(0)
    h = re.search(r"youtube\.com/(@[\w.\-]+)", url or "")
    if not h:
        return None
    try:
        page = fetch(f"https://www.youtube.com/{h.group(1)}", opener)
    except Exception:  # noqa: BLE001
        return None
    m = (re.search(r'"externalId":"(UC[\w-]{22})"', page) or re.search(r'channel/(UC[\w-]{22})"', page)
         or re.search(r'"channelId":"(UC[\w-]{22})"', page))
    return m.group(1) if m else None


def discover(b, today, agent=None, opener=None):
    """Adds channels found by a WebSearch-only agent (each must have a readable public feed). Returns how many."""
    have_names = ", ".join(c.get("name", "") for c in b["channels"])[:600] or "none"
    code, out = (agent or (lambda p: _claude(p, TOOLS_SEARCH, timeout=600)))(DISCOVER_PROMPT.format(have=have_names))
    rows = parse_json(out, list)
    have = {c["id"] for c in b["channels"]}
    own = gs.env("YT_CHANNEL_ID", "") or "UCWv9TttvRXp3jYxl1mhu43A"
    added = 0
    for r in rows:
        if not isinstance(r, dict) or len(b["channels"]) >= MAX_CHANNELS:
            continue
        cid = resolve_channel(str(r.get("url", "")), opener)
        if not cid or cid in have or cid == own:
            continue
        try:
            name, entries = parse_feed(fetch(FEED.format(cid), opener))
        except Exception:  # noqa: BLE001
            continue
        if len(entries) < 5 or statistics.median([e[2] for e in entries]) < MIN_CHANNEL_MEDIAN:
            continue
        b["channels"].append({"id": cid, "name": (name or str(r.get("name", "")))[:80], "url": str(r.get("url", ""))[:200],
                              "added": str(today)})
        have.add(cid)
        added += 1
    b["discovered_at"] = str(today)
    gs.log(NAME, f"discover: {added} new channels (agent exit {code}, {len(rows)} suggested)")
    return added


def research(today=None, agent=None, opener=None, force_discover=False):
    """Scan every channel's feed for outliers and label their hook patterns. Returns a summary dict."""
    today = today or dt.date.today()
    b = load()
    have = {c["id"] for c in b["channels"]}
    for cid, name in SEED_CHANNELS.items():
        if cid not in have and cid not in b.get("dropped", []):
            b["channels"].append({"id": cid, "name": name, "url": f"https://www.youtube.com/channel/{cid}", "added": str(today),
                                  "seed": True})
    last = b.get("discovered_at")
    age = (today - dt.date.fromisoformat(last)).days if last else 999
    if force_discover or age >= 14 or (len(b["channels"]) < 6 and age >= 3):   # a WebSearch agent call: not every run
        discover(b, today, agent=agent, opener=opener)
    seen = {o["video_id"] for o in b["outliers"]}
    fresh, scanned = [], 0
    for c in b["channels"]:
        try:
            name, entries = parse_feed(fetch(FEED.format(c["id"]), opener))
        except Exception as e:  # noqa: BLE001
            gs.log(NAME, f"feed failed for {c.get('name') or c['id']}: {str(e)[:80]}")
            continue
        scanned += 1
        if len(entries) >= 5 and statistics.median([e[2] for e in entries]) < MIN_CHANNEL_MEDIAN:
            c["weak"] = str(today)   # dropped below; a later discovery can replace it
            continue
        fresh += [o for o in outliers_of(entries, name or c.get("name", ""), today) if o["video_id"] not in seen]
    if fresh:
        titles = "\n".join(f"- {o['video_id']}: {o['title']}" for o in fresh[:40])
        code, out = (agent or (lambda p: _claude(p, TOOLS_OFF, timeout=300)))(
            PATTERN_PROMPT.format(patterns=", ".join(PATTERNS), titles=titles))
        labels = {r.get("video_id"): r for r in parse_json(out, list) if isinstance(r, dict)}
        for o in fresh:
            lab = labels.get(o["video_id"]) or {}
            pat = lab.get("pattern") if lab.get("pattern") in PATTERNS else guess_pattern(o["title"])
            o.update(hook=str(lab.get("hook") or o["title"])[:120], pattern=pat, found=str(today))
        b["outliers"] += fresh
    b["dropped"] = sorted(set(b.get("dropped", [])) | {c["id"] for c in b["channels"] if c.get("weak")})
    b["channels"] = [c for c in b["channels"] if not c.get("weak")]
    b["researched_at"] = str(today)
    save(b)
    res = {"channels": len(b["channels"]), "scanned": scanned, "new_outliers": len(fresh), "bank": len(b["outliers"])}
    gs.log(NAME, f"research: {res}")
    return res


# ------------------------------------------------------------------ hook writer + fact check

def choose_pattern(b, key, today):
    """Best learned pattern; untried patterns get a turn; never the same pattern as the last Short."""
    counts = {}
    for o in b["outliers"]:
        counts[o.get("pattern")] = counts.get(o.get("pattern"), 0) + 1
    last = max(b["uses"].values(), key=lambda u: u.get("published", ""), default={}).get("pattern")

    def score(p):
        s = b["patterns"][p]
        explore = 1.0 if s["uses"] < 2 else 0.0
        return s["weight"] + 0.3 * min(counts.get(p, 0), 10) ** 0.5 + explore + int(hashlib.md5(f"{key}|{today}|{p}".encode()).hexdigest()[:4], 16) % 100 / 1000

    ranked = sorted(PATTERNS, key=score, reverse=True)
    return next((p for p in ranked if p != last), ranked[0])


LOOK_SKIP = {"बिना", "के", "की", "साथ", "परत", "से", "वाला", "तरफ़", "दिखने", "दोनों", "होने", "हाथ", "बना", "रूप"}


def look_words():
    """Material / finish words (पीतल, चांदी, कैनवास...): never in a hook over a similar (not exact) photo."""
    import video_script as vs
    return {w for t in vs.APPEARANCE for w in t.split() if w not in LOOK_SKIP and len(w) > 1}


def check_hook(text, f, similar=False):
    """Deterministic checks. Returns a problem string or ''."""
    t = (text or "").strip()
    if similar:
        bad = next((w for w in look_words() if w in t), None)
        if bad:
            return f"names a look ({bad}) the similar photo may not show"
    if not 10 <= len(t) <= 48:   # spoken in under ~3 s: the whole Short stays within 10-12 s
        return "length"
    letters = [c for c in t if c.isalpha()]
    if not letters or sum(1 for c in letters if DEVANAGARI.match(c)) / len(letters) < 0.6:
        return "not Hindi"
    if BANNED.search(t):
        return f"banned word: {BANNED.search(t).group(0)}"
    words = [w for w in re.split(r"\s+", f.get("noun_hi", "")) if len(w) >= 2 and w not in ("की", "के", "का", "और")]
    if words and not any(w in t for w in words):
        return "does not name the product"
    try:
        import video_script as vs
        why = vs.validate_hindi([{"text": t, "speech": vs.spoken(t), "kind": "hook"}])
        if why:
            return f"hindi validation: {why}"
    except Exception:  # noqa: BLE001
        pass
    return ""


def facts_text(f, p):
    return json.dumps({"product": f.get("noun_hi"), "english": f.get("noun_en"), "used_for": f.get("why_hi"),
                       "features": f.get("features_hi") or [], "category": p.get("category")}, ensure_ascii=False)


def hook_for(p, today=None, agent=None, b=None, similar=False):
    """{"text", "pattern", "source"} for this product, or None (keep the old hook). similar=True: the Short shows a
    similar (not exact) photo, so the writer gets no material/finish facts and the hook may not name one."""
    import video_script as vs
    today = today or dt.date.today()
    f = vs.facts(p)
    if not f:
        return None
    if similar:
        f = dict(f, features_hi=[x for x in (f.get("features_hi") or []) if x not in vs.APPEARANCE])
    b = b or load()
    key = str(gs.product_key(p))
    pattern = choose_pattern(b, key, today)
    ex = [o for o in b["outliers"] if o.get("pattern") == pattern] or b["outliers"]
    ex = sorted(ex, key=lambda o: -float(o.get("ratio") or 0))[:6]
    ours = [u["hook"] for u in b["uses"].values() if u.get("judged") == "hit" and u.get("pattern") == pattern][:3]
    examples = "\n".join([f"- {o.get('hook') or o['title']} ({o['ratio']}x)" for o in ex] + [f"- {h} (our hit)" for h in ours]) or "- (none yet)"
    lessons = "\n".join(f"- {l['text']}" for l in b["lessons"]) or "- (none yet)"
    ask = agent or (lambda prompt: _claude(prompt, TOOLS_OFF, timeout=300))
    code, out = ask(WRITE_PROMPT.format(pattern=pattern, pattern_desc=PATTERNS[pattern], examples=examples, lessons=lessons,
                                        noun_hi=f["noun_hi"], noun_en=f["noun_en"], why_hi=f.get("why_hi") or "-",
                                        features=", ".join(f.get("features_hi") or []) or "-", category=p.get("category") or "-"))
    tried = []
    for row in parse_json(out, list)[:3]:
        text = str(row.get("hook", "") if isinstance(row, dict) else row).strip()
        if text and text[-1] not in "?।!":
            text += "?" if re.search(r"क्या|कहाँ|कहां|कैसे|क्यों|कौन|किस", text) else "।"
        why = check_hook(text, f, similar)
        if why:
            tried.append((text, why))
            continue
        c2, o2 = ask(CHECK_PROMPT.format(facts=facts_text(f, p), line=text))
        verdict = parse_json(o2, dict)
        if verdict.get("supported") is True and verdict.get("natural", True) is not False:
            gs.log(NAME, f"{key}: hook ({pattern}) {text}")
            return {"text": text, "pattern": pattern, "source": "agent", "date": str(today)}
        tried.append((text, f"fact check: {verdict.get('problem') or 'no answer'}"))
    gs.log(NAME, f"{key}: no hook passed (agent exit {code}); kept the old line. Tried: {tried[:3]}")
    return None


def apply_hook(lines, hook):
    """Replace the script's first line with the hook (Hindi only)."""
    if not hook or not lines:
        return lines
    import video_script as vs
    return [{"text": hook["text"], "speech": vs.spoken(hook["text"]), "kind": "hook"}] + list(lines[1:])


# ------------------------------------------------------------------ frame check

def contact_sheet(mp4, out, seconds):
    fps = max(6 / max(float(seconds or 6), 1.0), 0.05)
    r = subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(mp4), "-vf", f"fps={fps:.4f},scale=360:-2,tile=3x2",
                        "-frames:v", "1", "-q:v", "3", str(out)], capture_output=True, text=True)
    return r.returncode == 0 and Path(out).exists()


def frame_check(mp4, lines, seconds, lang="hi", agent=None):
    """(ok, detail): ok True/False from a Read-only agent looking at 6 frames; None when the check could not run."""
    with tempfile.TemporaryDirectory() as td:
        sheet = Path(td) / "sheet.jpg"
        if not contact_sheet(mp4, sheet, seconds):
            return None, "could not build the contact sheet"
        prompt = FRAME_PROMPT.format(language="Hindi" if lang == "hi" else "English",
                                     lines="\n".join(f"- {l['text']}" for l in lines))
        code, out = (agent or (lambda pr, cwd: _claude(pr, TOOLS_READ, cwd=cwd, timeout=300)))(prompt, td)
    v = parse_json(out, dict)
    if "ok" not in v:
        return None, f"frame check gave no answer (exit {code})"
    probs = [str(x)[:120] for x in (v.get("problems") or [])][:4]
    return bool(v["ok"]), "; ".join(probs) or "clean"


# ------------------------------------------------------------------ learning

def record_use(video_id, hook, product, today=None):
    if not video_id or not hook:
        return
    b = load()
    b["uses"][video_id] = {"product": str(product), "hook": hook["text"], "pattern": hook["pattern"],
                           "published": str(today or dt.date.today()), "judged": None}
    b["patterns"][hook["pattern"]]["uses"] += 1
    save(b)


def learn(today=None, views=None, agent=None):
    """Judge every Short with a recorded hook that is JUDGE_AFTER_DAYS old. Returns {hits, flops, normal}."""
    today = today or dt.date.today()
    if views is None:
        import performance_learner as pl
        views = pl.youtube_views()
    b = load()
    old = [v for v, _, pub in views.values() if pub and (today - dt.date.fromisoformat(pub)).days >= JUDGE_AFTER_DAYS]
    med = max(statistics.median(old), 1) if len(old) >= 3 else None
    res = {"hits": 0, "flops": 0, "normal": 0, "waiting": 0}
    for vid, u in b["uses"].items():
        if u.get("judged"):
            continue
        age = (today - dt.date.fromisoformat(u["published"])).days
        if age < JUDGE_AFTER_DAYS or med is None:
            res["waiting"] += 1
            continue
        if vid not in views:
            if age > 14:
                u["judged"] = "unknown"   # fell out of the 15-video feed before we could read it
            continue
        n = views[vid][0]
        ratio = round(n / med, 2)
        s = b["patterns"][u["pattern"]]
        u.update(views=n, ratio=ratio, judged_at=str(today))
        if ratio >= HIT_X:
            u["judged"] = "hit"
            s["hits"] += 1
            s["weight"] += 1.0
            res["hits"] += 1
        elif ratio <= FLOP_X:
            u["judged"] = "flop"
            s["flops"] += 1
            s["weight"] -= 1.0
            res["flops"] += 1
            prompt = (f'Our Hindi product Short opened with "{u["hook"]}" (pattern {u["pattern"]}) and got only {ratio}x our '
                      "usual views. Write ONE short rule (max 20 words, English) for future openings. Reply with the rule only.")
            code, out = (agent or (lambda pr: _claude(pr, TOOLS_OFF, timeout=180)))(prompt)
            rule = (out or "").strip().splitlines()[-1][:160] if (out or "").strip() else ""
            if not rule or code:
                rule = f'Openings like "{u["hook"]}" ({u["pattern"]}) got {ratio}x our usual views: try a different angle.'
            b["lessons"].append({"text": rule, "date": str(today), "from": vid})
        else:
            u["judged"] = "normal"
            res["normal"] += 1
    b["learned_at"] = str(today)
    save(b)
    gs.log(NAME, f"learn: {res} (channel median {med})")
    return res


def status():
    b = load()
    return {"channels": len(b["channels"]), "outliers": len(b["outliers"]), "uses": len(b["uses"]),
            "patterns": {p: {k: s[k] for k in ("weight", "uses", "hits", "flops")} for p, s in b["patterns"].items()},
            "lessons": [l["text"] for l in b["lessons"]][-5:], "researched_at": b.get("researched_at"),
            "learned_at": b.get("learned_at")}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("research")
    r.add_argument("--discover", action="store_true")
    sub.add_parser("learn")
    h = sub.add_parser("hook")
    h.add_argument("--product-id", required=True)
    sub.add_parser("status")
    a = ap.parse_args(argv)
    if a.cmd == "research":
        print(json.dumps(research(force_discover=a.discover), ensure_ascii=False))
    elif a.cmd == "learn":
        print(json.dumps(learn(), ensure_ascii=False))
    elif a.cmd == "hook":
        products = gs.load_json(gs.DATA / "products.json", [])
        p = next((x for x in products if str(gs.product_key(x)) == a.product_id), None)
        print(json.dumps(hook_for(p) if p else {"error": "unknown product"}, ensure_ascii=False))
    else:
        print(json.dumps(status(), ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
