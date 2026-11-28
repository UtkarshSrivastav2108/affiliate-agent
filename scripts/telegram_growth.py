#!/usr/bin/env python3
"""Telegram growth: discover public deal/shopping channels, qualify them with the official Bot API
(read-only), keep a review registry, draft promo posts, run compliant outreach, report to the owner.
Publishing lives in scripts/telegram_growth_publish.py; email outreach in scripts/telegram_growth_outreach.py.

What this never does: search Telegram or message people with a user account (MTProto/Telethon), DM
channel admins from the bot (bots cannot start chats), post to channels that did not authorize our bot,
invent subscriber counts, ad policies, prices or results, or spend money.

Data (all under data/telegram-growth/): channels.json (registry), drafts.json, publish-log.json,
slot-ledger.json, outreach-ledger.json, reports/<date>.md.

Switches (.env, all default off): ENABLE_TELEGRAM_GROWTH (daily discovery+qualify+report inside the
09:00 daily job), ENABLE_TELEGRAM_OUTREACH (email inquiries to channels that publicly invite them),
ENABLE_TELEGRAM_PROMOTION (posting at the promo slots). See docs/telegram-growth.md.

Owner CLI:
  discover [--force] | add <u> [--evidence URL] | qualify [--all] | list [--status S] | show <u>
  set-status <u> <status> [note] | approve <u> --confirm-authorized owner|admin-authorized|partnership [--campaign C]
  check-permissions <u> | draft <u> | outreach <u> | outreach-sent <u> [note] | set-tag <u> <amazon-tag-21>
  set-paid <u> --price N --currency INR --booking TEXT --evidence-url URL --quote TEXT
  report [--dm] | daily [--dry-run]
"""
import argparse
import csv
import datetime as dt
import json
import random
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gs_common as gs  # noqa: E402

NAME = "telegram-growth"
DIR = gs.DATA / "telegram-growth"
STATUSES = ["discovered", "needs_review", "promotion_allowed", "admin_approval_required",
            "paid_promotion", "not_allowed", "approved_for_publishing"]
APPROVAL_BASIS = {"owner", "admin-authorized", "partnership"}
POLICY_TO_STATUS = {"allowed": "promotion_allowed", "admin_approval": "admin_approval_required",
                    "paid": "paid_promotion", "not_allowed": "not_allowed"}
INVITES_INQUIRIES = {"allowed", "admin_approval", "paid"}  # public text invites ad/promo contact
USERNAME_RE = re.compile(r"^[a-z][a-z0-9_]{3,31}$")
EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")
TAG_RE = re.compile(r"^[a-z0-9-]{3,40}-21$")
API = "https://api.telegram.org/bot{token}/{method}"
FORBIDDEN = [r"₹\s?\d", r"\brs\.?\s?\d", r"\d+\s?%", r"\b\d+\s?off\b", r"\bhurry\b", r"\blimited (time|stock|period)\b",
             r"\bonly today\b", r"\btoday only\b", r"\bending soon\b", r"\blast chance\b", r"\blowest\b", r"\bcheapest\b",
             r"\bbest price\b", r"\b\d(\.\d)?\s?(★|stars?)\b", r"\brated \d", r"\breviews?\b", r"\btestimonial", r"\bguarantee"]
DISCLOSURE = "#ad · affiliate links"


def now():
    return dt.datetime.now().isoformat(timespec="seconds")


def today():
    return dt.date.today()


def norm(username):
    """'@Deals_India', 't.me/Deals_India', 'https://t.me/s/Deals_India' -> 'deals_india' ('' if invalid)."""
    u = (username or "").strip()
    u = re.sub(r"^(https?://)?(www\.)?(t\.me|telegram\.me)/(s/)?", "", u, flags=re.I).lstrip("@").split("/")[0].split("?")[0]
    u = u.lower()
    return u if USERNAME_RE.match(u) else ""


def own_channels():
    own = {"goingsocial"}
    if norm(gs.env("TELEGRAM_CHANNEL")):
        own.add(norm(gs.env("TELEGRAM_CHANNEL")))
    return own


# ------------------------------------------------------------------ storage

def load_registry():
    return gs.load_json(DIR / "channels.json", {})


def save_registry(reg):
    gs.save_json(DIR / "channels.json", reg)


def append_log(name, entry):
    path = DIR / name
    items = gs.load_json(path, [])
    items.append({"at": now(), **entry})
    gs.save_json(path, items)
    return items[-1]


def set_status(reg, u, status, actor, note=""):
    if status not in STATUSES:
        raise ValueError(f"unknown status {status!r}; use one of {', '.join(STATUSES)}")
    ch = reg[u]
    old = ch.get("status")
    if old == status:
        return False
    ch["status"] = status
    ch.setdefault("history", []).append({"at": now(), "from": old, "to": status, "actor": actor, "note": note})
    return True


def new_channel(u, **kw):
    return {"username": u, "link": f"https://t.me/{u}", "title": kw.get("title", ""), "status": None, "history": [],
            "subscribers": {"count": None, "fetched_at": None, "source": "unavailable"},
            "relevance": {"score": None, "reasons": []}, "promo_policy": kw.get("promo_policy") or {"kind": "unknown"},
            "contact": kw.get("contact") or {}, "paid_placement": kw.get("paid_placement") or {},
            "evidence_url": kw.get("evidence_url", ""), "topic": kw.get("topic", ""), "language": kw.get("language", ""),
            "last_post_seen": kw.get("last_post_seen", ""), "cooldown_hours": None, "amazon_tag": None,
            "utm": utm_params(u), "bot_permissions": {}, "outreach": {"state": "none", "history": []},
            "added_at": now(), "source": kw.get("source", "manual")}


def utm_params(u, campaign=None):
    return {"utm_source": f"telegram_{u}", "utm_medium": "partner",
            "utm_campaign": campaign or gs.env("TELEGRAM_PROMO_CAMPAIGN", "growth")}


def tracked_url(u, path="/", campaign=None):
    return f"{gs.SITE_URL}{path}?{urllib.parse.urlencode(utm_params(u, campaign))}"


# ------------------------------------------------------------------ Telegram Bot API (official)

class TgError(Exception):
    def __init__(self, code, description):
        super().__init__(f"Telegram {code}: {description}")  # never contains the token or URL
        self.code, self.description = code, description


def tg_call(method, params=None, token=None, opener=None, sleep=time.sleep, retries=3):
    """Bot API call. Honors flood control (HTTP 429 with parameters.retry_after), retries 5xx/network
    errors with backoff. Raises TgError; messages never include the token."""
    token = token or gs.env("TELEGRAM_BOT_TOKEN")
    if not token:
        raise TgError("NOT_CONFIGURED", "TELEGRAM_BOT_TOKEN missing")
    data = urllib.parse.urlencode({k: (json.dumps(v) if isinstance(v, (dict, list)) else v)
                                   for k, v in (params or {}).items()}).encode()
    open_fn = opener or urllib.request.urlopen
    for attempt in range(retries + 1):
        req = urllib.request.Request(API.format(token=token, method=method), data=data, method="POST")
        try:
            with open_fn(req, timeout=30) as r:
                body = json.loads(r.read().decode() or "{}")
        except urllib.error.HTTPError as e:
            try:
                body = json.loads(e.read().decode() or "{}")
            except Exception:
                body = {"ok": False, "error_code": e.code, "description": "HTTP error"}
        except urllib.error.URLError as e:
            if attempt < retries:
                sleep(2 ** attempt + random.random())
                continue
            raise TgError(0, f"network error: {getattr(e, 'reason', 'unknown')}")
        if body.get("ok"):
            return body.get("result")
        code = body.get("error_code", 0)
        retry_after = (body.get("parameters") or {}).get("retry_after")
        if code == 429 and attempt < retries:
            sleep(min(float(retry_after or 2 ** attempt), 60))
            continue
        if isinstance(code, int) and code >= 500 and attempt < retries:
            sleep(2 ** attempt + random.random())
            continue
        raise TgError(code, body.get("description", "unknown error"))
    raise TgError(0, "retries exhausted")


# ------------------------------------------------------------------ discovery (isolated web-only agent)

def _https(u):
    return isinstance(u, str) and u.startswith("https://")


def parse_discovery(text, known):
    m = re.search(r"BEGIN_JSON\s*(\[.*?\])\s*END_JSON", text or "", re.S)
    if not m:
        return [], "no JSON array between BEGIN_JSON/END_JSON"
    try:
        raw = json.loads(m.group(1))
    except json.JSONDecodeError as e:
        return [], f"invalid JSON: {e}"
    out, seen = [], set()
    for c in raw if isinstance(raw, list) else []:
        if not isinstance(c, dict):
            continue
        u = norm(c.get("username", ""))
        if not u or u in known or u in seen or u in own_channels() or not _https(c.get("evidence_url")):
            continue
        seen.add(u)
        pol = c.get("promo_policy") if isinstance(c.get("promo_policy"), dict) else {}
        kind = pol.get("kind") if pol.get("kind") in POLICY_TO_STATUS else "unknown"
        quote, purl = str(pol.get("quote", ""))[:300], pol.get("url", "")
        if kind != "unknown" and not (quote and _https(purl)):
            kind = "unknown"  # a policy is recorded only with a public quote + source URL
        policy = {"kind": kind, "quote": quote, "url": purl} if kind != "unknown" else {"kind": "unknown"}
        ct = c.get("contact") if isinstance(c.get("contact"), dict) else {}
        contact = {}
        if EMAIL_RE.match(str(ct.get("email", "")).strip()):
            contact["email"] = str(ct["email"]).strip()
        if norm(ct.get("telegram", "")):
            contact["telegram"] = norm(ct["telegram"])
        if _https(ct.get("form_url")):
            contact["form_url"] = ct["form_url"]
        if contact:
            contact["source_url"] = ct.get("source_url") if _https(ct.get("source_url")) else purl or c["evidence_url"]
        paid = c.get("paid_placement") if isinstance(c.get("paid_placement"), dict) else {}
        paid_rec = {}
        if kind == "paid" and _https(paid.get("evidence_url")) and paid.get("quote"):
            paid_rec = {"price": paid.get("price"), "currency": str(paid.get("currency", ""))[:8],
                        "booking": str(paid.get("booking", ""))[:200], "quote": str(paid["quote"])[:300],
                        "evidence_url": paid["evidence_url"]}
        out.append({"username": u, "title": str(c.get("title", ""))[:120], "evidence_url": c["evidence_url"],
                    "topic": str(c.get("topic", ""))[:120], "language": str(c.get("language", ""))[:40],
                    "last_post_seen": str(c.get("last_post_seen", ""))[:10], "promo_policy": policy,
                    "contact": contact, "paid_placement": paid_rec})
    return out, None


def run_discovery(agent=None, limit=30):
    import discover_trending as dtg
    reg = load_registry()
    prompt = ((gs.ROOT / "agents" / "telegram-channel-discovery.md").read_text()
              + f"\n\n## Already known (skip)\n{', '.join(sorted(reg)) or 'none'}\n\nReturn at most {limit} channels.")
    found, err = parse_discovery((agent or dtg.run_agent)(prompt), set(reg))
    if err:
        gs.log(NAME, f"discovery returned nothing usable: {err}")
        return 0
    found = found[:limit]
    for c in found:
        u = c.pop("username")
        reg[u] = new_channel(u, source="discovery-agent", **c)
        set_status(reg, u, "discovered", "auto", "found by isolated web-only agent")
    save_registry(reg)
    gs.log(NAME, f"discovered {len(found)} new channels")
    return len(found)


def add_manual(u, evidence=""):
    reg = load_registry()
    u = norm(u)
    if not u:
        raise SystemExit("invalid Telegram username")
    if u in own_channels():
        raise SystemExit("that's our own channel (scripts/telegram_post.py posts there)")
    if u not in reg:
        reg[u] = new_channel(u, evidence_url=evidence, source="owner")
        set_status(reg, u, "discovered", "owner", "added manually")
        save_registry(reg)
    return reg[u]


# ------------------------------------------------------------------ qualification & priority

TOPIC_WORDS = ["deal", "offer", "loot", "discount", "coupon", "sale", "amazon", "flipkart", "meesho", "myntra",
               "shopping", "shop", "product", "gadget", "home", "kitchen", "decor", "electronics", "fashion",
               "beauty", "gift", "price drop", "bargain"]
INDIA_WORDS = ["india", "indian", "₹", "rupee", "flipkart", "meesho", "amazon.in", "hindi", "desi", "bharat"]


def score(ch, day=None):
    """Relevance 0-100 from public text only: topic (50), India audience (25), recent activity (15), public
    promo policy (10). Subscriber count and commission are not part of relevance."""
    day = day or today()
    text = " ".join([ch.get("title", ""), ch.get("description", ""), ch.get("topic", ""), ch.get("username", "")]).lower()
    reasons, s = [], 0
    hits = sorted({w for w in TOPIC_WORDS if w in text})
    if hits:
        s += min(50, 15 + 7 * len(hits))
        reasons.append(f"topic: {', '.join(hits[:6])}")
    india = sorted({w for w in INDIA_WORDS if w in text}) + (["devanagari"] if re.search(r"[ऀ-ॿ]", text) else [])
    lang = ch.get("language", "").lower()
    if india or "india" in lang or "hindi" in lang:
        s += 25
        reasons.append(f"India audience: {', '.join(india[:4]) or ch.get('language')}")
    try:
        days = (day - dt.date.fromisoformat(ch.get("last_post_seen", "")[:10])).days
        if 0 <= days <= 30:
            s += 15
            reasons.append(f"active: last post seen {days} days ago")
        else:
            reasons.append(f"inactive: last post seen {days} days ago")
    except ValueError:
        reasons.append("activity unknown")
    if (ch.get("promo_policy") or {}).get("kind") not in (None, "unknown"):
        s += 10
        reasons.append(f"public promo policy: {ch['promo_policy']['kind']}")
    return min(s, 100), reasons


def qualify(u, reg, call=tg_call):
    ch = reg[u]
    try:
        info = call("getChat", {"chat_id": f"@{u}"})
        ch["title"] = info.get("title") or ch.get("title", "")
        ch["description"] = (info.get("description") or "")[:500]
        ch["chat_type"] = info.get("type")
        ch.pop("qualify_error", None)
    except TgError as e:
        ch["qualify_error"] = str(e)[:160]
    try:
        n = call("getChatMemberCount", {"chat_id": f"@{u}"})
        ch["subscribers"] = {"count": int(n), "fetched_at": now(), "source": "bot_api.getChatMemberCount"}
    except (TgError, TypeError, ValueError) as e:
        ch["subscribers"] = {"count": None, "fetched_at": now(), "source": "unavailable", "error": str(e)[:120]}
    s, reasons = score(ch)
    ch["relevance"] = {"score": s, "reasons": reasons}
    ch["qualified_at"] = now()
    if ch.get("status") == "discovered":
        kind = (ch.get("promo_policy") or {}).get("kind", "unknown")
        set_status(reg, u, POLICY_TO_STATUS.get(kind, "needs_review"), "auto",
                   f"public policy: {kind}" if kind != "unknown" else "no public promo policy found; owner review")
    return ch


def qualify_all(refresh_all=False, call=tg_call, pause=0.5):
    reg = load_registry()
    done = 0
    for u, ch in reg.items():
        stale = not ch.get("qualified_at") or ch["qualified_at"][:10] < str(today() - dt.timedelta(days=7))
        if refresh_all or ch.get("status") == "discovered" or stale:
            qualify(u, reg, call)
            done += 1
            if pause:
                time.sleep(pause)
    save_registry(reg)
    return done


def channel_stats(reg, clicks=None, commissions=None):
    """Per-channel performance from actual data only: posts (publish log), visits (Umami), commission
    (earnings-log.csv rows tagged with the channel's tracking ID or utm source)."""
    posts = {}
    for e in gs.load_json(DIR / "publish-log.json", []):
        if e.get("result") == "published":
            posts[e["username"]] = posts.get(e["username"], 0) + 1
    clicks = clicks or {}
    commissions = commissions if commissions is not None else commissions_by_channel(reg)
    out = {}
    for u in reg:
        c = clicks.get(f"telegram_{u}")
        comm = sum(float(r.get("commission_approved_inr") or 0) + float(r.get("commission_pending_inr") or 0)
                   for r in commissions.get(u, []))
        p = posts.get(u, 0)
        out[u] = {"posts": p, "visits": c, "commission_inr": comm if commissions.get(u) else None,
                  "visits_per_post": round(c / p, 2) if c is not None and p else None,
                  "commission_per_post": round(comm / p, 2) if commissions.get(u) and p else None}
    return out


def priority(ch, stats):
    """Higher = publish/outreach first. Uses actual clicks/commission per post when we have them; falls back
    to relevance. Subscriber count alone never decides."""
    st = stats.get(ch["username"], {})
    if st.get("commission_per_post") is not None or st.get("visits_per_post") is not None:
        return 1000 + (st.get("commission_per_post") or 0) * 10 + (st.get("visits_per_post") or 0)
    return (ch.get("relevance") or {}).get("score") or 0


# ------------------------------------------------------------------ approval & permissions

def approve(u, basis, by="owner", note="", campaign=None, reg=None):
    reg = reg if reg is not None else load_registry()
    if u not in reg:
        raise SystemExit(f"{u} not in registry")
    if basis not in APPROVAL_BASIS:
        raise SystemExit("approval needs --confirm-authorized owner|admin-authorized|partnership "
                         "(the channel is ours, its admin authorized our bot, or a documented partnership)")
    if reg[u].get("status") == "not_allowed":
        raise SystemExit(f"{u} does not allow promotion; set-status first if that changed (with evidence)")
    reg[u]["approval"] = {"by": by, "at": now(), "basis": basis, "note": note,
                          "campaign": campaign or gs.env("TELEGRAM_PROMO_CAMPAIGN", "growth")}
    set_status(reg, u, "approved_for_publishing", by, f"authorized: {basis}. {note}".strip())
    save_registry(reg)
    return reg[u]


def check_permissions(u, reg, call=tg_call):
    """Bot must be the channel's administrator with can_post_messages (Bot API ChatMemberAdministrator)."""
    try:
        me = call("getMe", {})
        m = call("getChatMember", {"chat_id": f"@{u}", "user_id": me["id"]})
        status = m.get("status")
        can = status == "creator" or (status == "administrator" and m.get("can_post_messages") is True)
        perm = {"checked_at": now(), "status": status, "is_admin": status in ("administrator", "creator"),
                "can_post_messages": can, "ok": can}
    except TgError as e:
        perm = {"checked_at": now(), "status": "unknown", "is_admin": False, "can_post_messages": False, "ok": False,
                "error": str(e)[:160]}
    reg[u]["bot_permissions"] = perm
    return perm


# ------------------------------------------------------------------ drafts

TEMPLATES = [
    "🛍️ <b>Going Social Deals</b>: handpicked, well-chosen products from Amazon India, sorted by category "
    "(home &amp; kitchen, decor, gadgets, devotional gifts).\n\n{picks}👉 Browse: {url}\n\n<i>{disclosure}</i>",
    "Looking for useful things for home, car or gifting? <b>Going Social Deals</b> keeps a short list of popular "
    "picks with links to today's price on the store.\n\n{picks}🔗 {url}\n\n<i>{disclosure}</i>",
    "📌 New to <b>Going Social Deals</b>? We check every listing before adding it (live, well liked by buyers, in stock) "
    "and group picks by need, so you can find something quickly.\n\n{picks}See the picks: {url}\n\n<i>{disclosure}</i>",
]
AUDIENCE_PAGE = [("kitchen", "/home-kitchen.html"), ("decor", "/home-decor.html"), ("home", "/home-decor.html"),
                 ("gadget", "/electronics.html"), ("electronic", "/electronics.html"), ("tech", "/electronics.html"),
                 ("devotional", "/devotional.html"), ("spiritual", "/devotional.html"), ("car", "/car.html")]


def esc(s):
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def short_name(title, limit=48):
    """Readable product name: first clause of the store title, cut at a word, no dangling 'with'/'(' bits."""
    t = re.split(r"\s[-|–]\s|,|\(", title, 1)[0].strip()
    if len(t) > limit:
        t = t[:limit].rsplit(" ", 1)[0]
    words = t.split()
    while words and (words[-1].lower() in {"with", "for", "and", "&", "of", "the", "a", "to", "in"} or re.fullmatch(r"\d+", words[-1])):
        words.pop()
    return " ".join(words) or title[:limit]


def template_of(text):
    """Which template a draft came from (by its fixed opening), or None."""
    for i, t in enumerate(TEMPLATES):
        if text and text.startswith(t.split("{", 1)[0][:40]):
            return i
    return None


def violations(text):
    t = re.sub(r"<[^>]+>", " ", text).lower()
    t = re.sub(r"https?://\S+", " ", t)
    return [p for p in FORBIDDEN if re.search(p, t)]


def shingles(text, k=3):
    w = re.findall(r"[a-z0-9]+", re.sub(r"https?://\S+", "", re.sub(r"<[^>]+>", " ", text.lower())))
    return {" ".join(w[i:i + k]) for i in range(max(0, len(w) - k + 1))}


def similar(a, b):
    A, B = shingles(a), shingles(b)
    return len(A & B) / len(A | B) if A and B else 0.0


def posted_today_keys(day=None):
    """Products our own channel already posted today (telegram_post.py ledger), so promos don't repeat them."""
    day = str(day or today())
    times = gs.load_json(gs.DATA / "history" / "telegram-times.json", {})
    return {k for k, v in times.items() if str((v or {}).get("at", "")).startswith(day)}


def make_draft(u, reg, products=None, drafts=None, rng=None, exclude_keys=(), direct_links=None):
    """Audience-matched promo text with per-channel UTM link and disclosure. Rotates templates, skips any
    variant too similar to the channel's last 5 posts, and refuses text with prices/discounts/urgency/ratings.
    With a partner Amazon tracking ID and TELEGRAM_PROMO_DIRECT_LINKS=1, picks link to Amazon with that tag."""
    rng = rng or random.Random(f"{u}{today()}")
    ch = reg[u]
    drafts = drafts if drafts is not None else gs.load_json(DIR / "drafts.json", {})
    src = " ".join([ch.get("title", ""), ch.get("description", ""), ch.get("topic", "")]).lower()
    path = next((p for k, p in AUDIENCE_PAGE if k in src), "/")
    if products is None:
        products = gs.eligible_products(gs.load_json(gs.DATA / "products.json", []))[0]
    products = [p for p in products if gs.product_key(p) not in set(exclude_keys)]
    rng.shuffle(products)
    tag = ch.get("amazon_tag") if TAG_RE.match(str(ch.get("amazon_tag") or "")) else None
    direct = (gs.env("TELEGRAM_PROMO_DIRECT_LINKS") == "1") if direct_links is None else direct_links
    lines = []
    for p in products[:3]:
        name = esc(short_name(p["title"]))
        if direct and tag and p.get("store", "amazon") == "amazon" and p.get("asin"):
            lines.append(f'• <a href="https://www.amazon.in/dp/{p["asin"]}?tag={urllib.parse.quote(tag)}">{name}</a>')
        else:
            lines.append(f"• {name}")
    picks = "\n".join(lines) + ("\n\n" if lines else "")
    recent = [d["text"] for d in drafts.values() if d.get("username") == u and d.get("status") != "dry-run"][-5:]
    last_templates = {template_of(t) for t in recent[-(len(TEMPLATES) - 1):]}
    order = list(range(len(TEMPLATES)))
    rng.shuffle(order)
    order = [i for i in order if i not in last_templates] + [i for i in order if i in last_templates]
    for i in order:
        text = TEMPLATES[i].format(picks=picks, url=tracked_url(u, path, (ch.get("approval") or {}).get("campaign")),
                                   disclosure=DISCLOSURE)
        if violations(text) or any(similar(text, r) >= 0.8 for r in recent):
            continue
        return text
    return None  # every variant too close to a recent post: skip rather than repeat


def save_draft(u, text, drafts=None, status="draft"):
    drafts = drafts if drafts is not None else gs.load_json(DIR / "drafts.json", {})
    did = f"{u}-{dt.datetime.now():%Y%m%d%H%M%S}-{len(drafts)}"
    drafts[did] = {"username": u, "text": text, "created_at": now(), "status": status}
    gs.save_json(DIR / "drafts.json", drafts)
    return did


# ------------------------------------------------------------------ outreach (manual parts)

def inquiry_text(u, reg, bot_username=""):
    ch = reg[u]
    return (f"Hi! I run Going Social Deals ({gs.SITE_URL}, Telegram https://t.me/goingsocial), a small site that lists "
            f"handpicked products from Amazon India by category (home, kitchen, decor, gadgets, devotional gifts).\n\n"
            f"Do you accept promotional posts in {ch.get('title') or '@' + u}? If yes, could you share your rate card "
            f"or placement terms? We label every post #ad / affiliate links and never use fake prices or urgency. "
            + (f"If you prefer, you can add our bot @{bot_username} as admin with only 'Post messages' for scheduled "
               f"posts and remove it any time. " if bot_username else "")
            + "If it's not a fit, no problem, and we won't message again.")


def telegram_one_tap(u, reg, bot_username=""):
    """t.me link that opens a chat with the channel's public contact with the inquiry pre-filled.
    The OWNER taps and sends it; nothing is sent automatically."""
    admin = (reg[u].get("contact") or {}).get("telegram")
    if not admin:
        return None
    return f"https://t.me/{admin}?text={urllib.parse.quote(inquiry_text(u, reg, bot_username))}"


def mark_outreach(reg, u, method, state, note="", **extra):
    o = reg[u].setdefault("outreach", {"state": "none", "history": []})
    o["state"] = state
    o.setdefault("history", []).append({"at": now(), "method": method, "state": state, "note": note, **extra})
    append_log("outreach-ledger.json", {"username": u, "method": method, "state": state, "note": note, **extra})


# ------------------------------------------------------------------ report

def clicks_by_channel(reg, start, end):
    """Website visits per utm_source from Umami Cloud, only if configured; else None ('unavailable')."""
    status, missing = gs.integration_status("UMAMI_API_KEY", "UMAMI_WEBSITE_ID")
    if status != gs.CONFIGURED:
        return None, f"unavailable (Umami not configured: {', '.join(missing)})"
    try:
        s = int(dt.datetime.combine(start, dt.time()).timestamp() * 1000)
        e = int(dt.datetime.combine(end + dt.timedelta(days=1), dt.time()).timestamp() * 1000)
        res = gs.http_json("GET", f"https://api.umami.is/v1/websites/{gs.env('UMAMI_WEBSITE_ID')}/metrics?"
                           + urllib.parse.urlencode({"startAt": s, "endAt": e, "type": "utm_source"}),
                           headers={"x-umami-api-key": gs.env("UMAMI_API_KEY"), "Accept": "application/json"}, retries=1)
        wanted = {f"telegram_{u}" for u in reg}
        return {r["x"]: r["y"] for r in res if isinstance(r, dict) and r.get("x") in wanted}, "umami"
    except Exception as ex:
        return None, f"unavailable (Umami error: {str(ex)[:80]})"


def commissions_by_channel(reg):
    """Rows of data/earnings-log.csv attributed to a channel: campaign == telegram_<u> or channel_tag == its
    partner Amazon tracking ID. Actual reported numbers only."""
    path = gs.DATA / "earnings-log.csv"
    out = {}
    if not path.exists():
        return out
    tags = {(c.get("amazon_tag") or "").lower(): u for u, c in reg.items() if c.get("amazon_tag")}
    for row in csv.DictReader(path.open()):
        camp, tag = (row.get("campaign") or "").lower(), (row.get("channel_tag") or "").lower()
        u = camp[len("telegram_"):] if camp.startswith("telegram_") and camp[len("telegram_"):] in reg else tags.get(tag)
        if u:
            out.setdefault(u, []).append(row)
    return out


def report(day=None, bot_username=""):
    day = day or today()
    reg = load_registry()
    drafts = gs.load_json(DIR / "drafts.json", {})
    plog = [e for e in gs.load_json(DIR / "publish-log.json", []) if str(e.get("at", "")).startswith(str(day))]
    olog = [e for e in gs.load_json(DIR / "outreach-ledger.json", []) if str(e.get("at", "")).startswith(str(day))]
    by = {s: [u for u, c in reg.items() if c.get("status") == s] for s in STATUSES}
    rel = lambda c: (c.get("relevance") or {}).get("score") or 0
    sub = lambda u: reg[u]["subscribers"]["count"] if reg[u]["subscribers"].get("count") is not None else "unknown"
    published = [e for e in plog if e.get("result") == "published"]
    clicks, csrc = clicks_by_channel(reg, day - dt.timedelta(days=29), day)
    stats = channel_stats(reg, clicks or {})
    L = [f"# Telegram growth report — {day}", "",
         f"- Channels discovered today: {sum(1 for c in reg.values() if str(c.get('added_at', '')).startswith(str(day)))} "
         f"(registry {len(reg)})",
         f"- Qualified today (Bot API): {sum(1 for c in reg.values() if str(c.get('qualified_at', '')).startswith(str(day)))}",
         f"- Relevant (score ≥ 60): {sum(1 for c in reg.values() if rel(c) >= 60)}",
         f"- Promotion publicly allowed {len(by['promotion_allowed'])} · admin approval {len(by['admin_approval_required'])}"
         f" · paid {len(by['paid_promotion'])} · not allowed {len(by['not_allowed'])} · needs review {len(by['needs_review'])}",
         f"- Approved for publishing: {len(by['approved_for_publishing'])}",
         f"- Drafted today {sum(1 for d in drafts.values() if str(d.get('created_at', '')).startswith(str(day)))}"
         f" · published today {len(published)}",
         f"- Outreach today: {sum(1 for e in olog if e.get('method') == 'email' and e.get('state') in ('contacted', 'followed_up'))} "
         f"email(s) sent, {sum(1 for e in olog if e.get('state') in ('replied', 'declined', 'opted_out'))} repl(ies)",
         f"- Switches: GROWTH={gs.env('ENABLE_TELEGRAM_GROWTH', '0') or '0'} OUTREACH={gs.env('ENABLE_TELEGRAM_OUTREACH', '0') or '0'}"
         f" PROMOTION={gs.env('ENABLE_TELEGRAM_PROMOTION', '0') or '0'}", ""]
    if published:
        L += ["## Published (Telegram-confirmed links)", ""] + [f"- @{e['username']}: {e.get('link')} ({e['at'][11:16]})" for e in published] + [""]
    tap = [(u, telegram_one_tap(u, reg, bot_username)) for u in reg
           if reg[u].get("outreach", {}).get("state") == "none" and reg[u].get("status") in ("admin_approval_required", "promotion_allowed", "paid_promotion")]
    tap = [(u, link) for u, link in tap if link]
    if tap:
        L += ["## Telegram inquiries to send yourself (tap, review, send; then `outreach-sent <u>`)", ""] + [f"- @{u}: {l}" for u, l in tap] + [""]
    forms = [(u, reg[u]["contact"]["form_url"]) for u in reg if (reg[u].get("contact") or {}).get("form_url")
             and reg[u].get("outreach", {}).get("state") == "none"]
    if forms:
        L += ["## Advertising forms (fill in manually)", ""] + [f"- @{u}: {f}" for u, f in forms] + [""]
    paid = [u for u in by["paid_promotion"] if reg[u].get("paid_placement")]
    if paid:
        budget = gs.env("TELEGRAM_PROMO_BUDGET_INR")
        L += ["## Paid placements (your decision; nothing is paid automatically)" + (f" · budget noted: ₹{budget}" if budget else ""), ""]
        L += [f"- @{u}: {reg[u]['paid_placement'].get('price')} {reg[u]['paid_placement'].get('currency')} · "
              f"{reg[u]['paid_placement'].get('booking')} · source {reg[u]['paid_placement'].get('evidence_url')}" for u in paid] + [""]
    if by["approved_for_publishing"]:
        L += ["## Approved channels", ""] + [
            f"- @{u} · basis {reg[u].get('approval', {}).get('basis')} · bot can post: {reg[u].get('bot_permissions', {}).get('ok', 'not checked')}"
            for u in by["approved_for_publishing"]] + [""]
    L += ["## Performance by channel (actual data only)", ""]
    rows = [(u, s) for u, s in stats.items() if s["posts"] or s["visits"] is not None or s["commission_inr"] is not None]
    L += [f"- @{u}: posts {s['posts']} · visits (30d) {s['visits'] if s['visits'] is not None else 'unavailable'} · "
          f"commission {('₹%.0f' % s['commission_inr']) if s['commission_inr'] is not None else 'no attributed data'}"
          + (f" · ₹{s['commission_per_post']}/post" if s["commission_per_post"] is not None else "") for u, s in rows] or ["- no posts or attributed data yet"]
    if clicks is None:
        L.append(f"- website visits: {csrc}")
    L += ["", "## Errors and blocked attempts", ""]
    L += [f"- {e['at'][11:16]} @{e.get('username', '-')}: {e['result']} — {e.get('reason', '')}"
          for e in plog if e.get("result") in ("failed", "blocked")] + \
         [f"- {e['at'][11:16]} @{e.get('username', '-')}: outreach {e['state']} — {e.get('note', '')}"
          for e in olog if e.get("state") in ("failed", "blocked")] or ["- none"]
    path = DIR / "reports" / f"{day}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(L) + "\n")
    return path


def dm_owner(text, call=tg_call):
    """Send the report to the OWNER's private chat (the id daily_run learned after /start); never a channel."""
    import daily_run
    state = gs.load_json(gs.DATA / "state.json", {})
    had = state.get("owner_chat_id")
    chat = daily_run.owner_chat_id(state) if call is tg_call else state.get("owner_chat_id")
    if chat and not had:
        gs.save_json(gs.DATA / "state.json", state)
    if not chat:
        return "no owner chat id (send /start to the bot once)"
    try:
        call("sendMessage", {"chat_id": chat, "text": text[:3900], "link_preview_options": {"is_disabled": True}})
        return "sent to owner"
    except TgError as e:
        return f"owner DM failed: {e}"


# ------------------------------------------------------------------ CLI

def main(argv=None):
    ap = argparse.ArgumentParser(description="Telegram growth: discovery, qualification, approval, drafts, outreach, report")
    sp = ap.add_subparsers(dest="cmd", required=True)
    d = sp.add_parser("discover"); d.add_argument("--force", action="store_true"); d.add_argument("--limit", type=int, default=30)
    a = sp.add_parser("add"); a.add_argument("username"); a.add_argument("--evidence", default="")
    q = sp.add_parser("qualify"); q.add_argument("--all", action="store_true")
    li = sp.add_parser("list"); li.add_argument("--status", choices=STATUSES)
    for c in ("show", "outreach", "check-permissions", "draft"):
        sp.add_parser(c).add_argument("username")
    s = sp.add_parser("set-status"); s.add_argument("username")
    s.add_argument("status", choices=[x for x in STATUSES if x != "approved_for_publishing"]); s.add_argument("note", nargs="?", default="")
    ap_ = sp.add_parser("approve"); ap_.add_argument("username"); ap_.add_argument("--confirm-authorized", default="")
    ap_.add_argument("--by", default="owner"); ap_.add_argument("--note", default=""); ap_.add_argument("--campaign")
    os_ = sp.add_parser("outreach-sent"); os_.add_argument("username"); os_.add_argument("note", nargs="?", default="")
    st = sp.add_parser("set-tag"); st.add_argument("username"); st.add_argument("tag")
    pp = sp.add_parser("set-paid"); pp.add_argument("username")
    for f in ("--price", "--currency", "--booking", "--evidence-url", "--quote"):
        pp.add_argument(f, required=True)
    r = sp.add_parser("report"); r.add_argument("--dm", action="store_true")
    dl = sp.add_parser("daily"); dl.add_argument("--dry-run", action="store_true")
    o = ap.parse_args(argv)
    reg = load_registry()
    u = norm(getattr(o, "username", "") or "")
    if hasattr(o, "username") and o.cmd != "add" and u not in reg:
        print(f"@{u or o.username} is not in the registry (add it first)."); return 1
    if o.cmd == "discover":
        if not o.force and gs.env("ENABLE_TELEGRAM_GROWTH") != "1":
            print("Discovery uses the Claude plan via the isolated web-only agent: run with --force, or set "
                  "ENABLE_TELEGRAM_GROWTH=1 for the daily run."); return 0
        print(f"new channels: {run_discovery(limit=o.limit)}")
    elif o.cmd == "add":
        ch = add_manual(o.username, o.evidence); print(f"@{ch['username']} status {ch['status']}")
    elif o.cmd == "qualify":
        print(f"qualified: {qualify_all(o.all)}")
    elif o.cmd == "list":
        stats = channel_stats(reg)
        for k, c in sorted(reg.items(), key=lambda kv: -priority(kv[1], stats)):
            if not o.status or c.get("status") == o.status:
                n = c["subscribers"].get("count")
                print(f"@{k:28} {c.get('status') or '':24} score {(c.get('relevance') or {}).get('score')} "
                      f"subs {n if n is not None else 'unknown'} outreach {c.get('outreach', {}).get('state')}  {c.get('title', '')[:40]}")
    elif o.cmd == "show":
        print(json.dumps(reg[u], indent=1, ensure_ascii=False))
    elif o.cmd == "set-status":
        set_status(reg, u, o.status, "owner", o.note); save_registry(reg); print(f"@{u} → {o.status}")
    elif o.cmd == "approve":
        ch = approve(u, o.confirm_authorized, o.by, o.note, o.campaign, reg)
        print(f"@{u} approved_for_publishing (basis {ch['approval']['basis']}, campaign {ch['approval']['campaign']}). "
              f"Posts need ENABLE_TELEGRAM_PROMOTION=1 and our bot as channel admin with 'Post messages'.")
    elif o.cmd == "check-permissions":
        perm = check_permissions(u, reg); save_registry(reg)
        print(f"@{u}: {'OK' if perm['ok'] else 'BLOCKED'} (status {perm['status']}, can_post_messages {perm['can_post_messages']})")
    elif o.cmd == "draft":
        text = make_draft(u, reg)
        if not text:
            print("No draft: every variant is too similar to a recent one."); return 1
        print(text); print(f"\n(saved as {save_draft(u, text)})")
    elif o.cmd == "outreach":
        try:
            bot = tg_call("getMe", {}).get("username", "")
        except TgError:
            bot = ""
        print(inquiry_text(u, reg, bot))
        link = telegram_one_tap(u, reg, bot)
        if link:
            print(f"\nOne-tap (opens Telegram with this text; you press send): {link}")
        if (reg[u].get("contact") or {}).get("form_url"):
            print(f"\nAdvertising form: {reg[u]['contact']['form_url']}")
    elif o.cmd == "outreach-sent":
        mark_outreach(reg, u, "telegram-manual", "contacted", o.note or "sent by owner"); save_registry(reg)
        print(f"@{u}: outreach recorded")
    elif o.cmd == "set-tag":
        if not TAG_RE.match(o.tag):
            print("Amazon India tracking IDs look like name-21"); return 1
        reg[u]["amazon_tag"] = o.tag; save_registry(reg); print(f"@{u}: tracking ID {o.tag}")
    elif o.cmd == "set-paid":
        if not _https(o.evidence_url):
            print("evidence URL must be https"); return 1
        reg[u]["paid_placement"] = {"price": o.price, "currency": o.currency, "booking": o.booking, "quote": o.quote,
                                    "evidence_url": o.evidence_url, "recorded_by": "owner", "at": now()}
        set_status(reg, u, "paid_promotion", "owner", "paid placement recorded"); save_registry(reg)
        print(f"@{u}: paid placement recorded (nothing is paid automatically)")
    elif o.cmd == "report":
        path = report()
        print(path)
        if o.dm:
            print(dm_owner(path.read_text()))
    elif o.cmd == "daily":
        return daily(dry_run=o.dry_run)
    return 0


def daily(dry_run=False, agent=None, call=tg_call, outreach_fn=None):
    """Daily step (called from daily_run 'telegram_growth'): discover -> qualify -> outreach -> report -> owner DM."""
    if gs.env("ENABLE_TELEGRAM_GROWTH") != "1":
        print(f"[{NAME}] skipped (ENABLE_TELEGRAM_GROWTH is off)")
        return 0
    notes = []
    with gs.FileLock("telegram-growth"):
        if dry_run:
            notes.append("dry run: no agent, no Bot API, no email, no DM")
        else:
            try:
                notes.append(f"discovered {run_discovery(agent=agent)}")
            except Exception as e:
                notes.append(f"discovery failed: {str(e)[:100]}")
            if gs.integration_status("TELEGRAM_BOT_TOKEN")[0] == gs.CONFIGURED:
                notes.append(f"qualified {qualify_all(call=call, pause=0.5 if call is tg_call else 0)}")
            if gs.env("ENABLE_TELEGRAM_OUTREACH") == "1":
                import telegram_growth_outreach as tgo
                if outreach_fn:
                    notes.append(outreach_fn())
                else:
                    for fn in (tgo.check_replies, tgo.run):  # replies first: a reply stops any follow-up
                        try:
                            notes.append(fn())
                        except Exception as e:
                            notes.append(f"{fn.__name__} failed: {type(e).__name__}")
        path = report()
        if not dry_run:
            notes.append(dm_owner(path.read_text(), call=call))
    shown = path.relative_to(gs.ROOT) if path.is_relative_to(gs.ROOT) else path
    print(f"[{NAME}] " + " | ".join(notes) + f" | report {shown}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
