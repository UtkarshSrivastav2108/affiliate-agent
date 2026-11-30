"""Shared pieces of the Reddit/Quora community module (see docs/community-module.md).

One item store, data/community/items.json, keyed by a stable id from platform + discussion id/url (dedup).
Each item: platform, kind, discussion_id, url, community, title, excerpt, discovered_at, product_asins,
score + score_explanation, rules_status, publish_path, draft, mentions_product, status, published_url,
published_at, error, history[{at, from, to, actor, note}].

Lifecycle: discovered -> draft_generated -> ready -> approved -> published | rejected | skipped | failed
  ready = passed every automated quality gate; ready to post, NO owner action required. Owner acts only to
  post by hand (Quora / manual Reddit) or to approve a third-party Reddit item. Failed gates -> skipped (reason).

Policy, enforced in code (not just in prompts):
  * Only verified products are mentioned. Subreddit rules gate everything:
      owned            data/community/owned-subreddits.json (the owner's own subreddit)
      verified-allows  rules (official API or owner override) explicitly allow self-promotion + links
      verified-silent  rules fetched, nothing forbids, nothing explicitly allows -> answer only, no link
      verified-forbids rules forbid promotion/links/bots -> no draft, no publish
      unverified       rules not fetched -> answer-only drafts, publish by hand only
  * Reddit posts/comments never carry affiliate links (only our site page, where allowed). Quora answers
    never carry affiliate links. Any mention of our site or a product we earn from gets a disclosure line.
  * No prices, discounts, ratings or availability claims (rejected, not edited).
  * Near-duplicates and repeat product promotion are blocked (shingle Jaccard + cooldowns + caps).
  * Switches (all default off): COMMUNITY_AUTO_PUBLISH (master), REDDIT_AUTO_POST (own subreddit only;
    legacy alias COMMUNITY_REDDIT_PUBLISH), QUORA_AUTO_POST (ignored: no supported Quora API).
"""
import base64
import datetime as dt
import hashlib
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

NAME = "community"
DIR = gs.DATA / "community"
RULES = DIR / "subreddit-rules.json"
OWNED = DIR / "owned-subreddits.json"
ITEMS = DIR / "items.json"
DRAFTS = DIR / "drafts.json"          # legacy (migrated into items.json)
HISTORY = DIR / "history.json"        # legacy (migrated into items.json)

DISCLOSURE_LINK = "Disclosure: I run Going Social Deals and this is an affiliate link."
DISCLOSURE = "Disclosure: I run Going Social Deals, which uses affiliate links."   # product named, no link
MAX_LINKS = 2
MAX_PRODUCTS = 2
SUITS = {  # "who it suits", by catalog category (our wording, no product claims)
    "Shiva Paintings": "a fit if you are decorating a pooja corner or a living-room wall",
    "Deity Paintings": "a fit if you are decorating a pooja corner or a living-room wall",
    "Car Dashboard Idols": "a fit if you want a small idol for a car dashboard",
    "Car Accessories": "a fit if you are kitting out a car",
    "Home Decor": "a fit if you are refreshing a room's walls or shelves",
    "Gifts & Decor": "a fit if you are looking for a home gift",
    "Home & Kitchen": "a fit if you are setting up or upgrading a kitchen",
    "Personal Care": "a fit if you want a home grooming tool",
    "Electronics": "a fit if you are comparing everyday gadgets",
    "Keychains": "a fit if you want a small gift or keychain",
    "Devotional": "a fit if you are setting up a home pooja space",
    "Fashion": "a fit if you want an everyday accessory",
    "Beauty": "a fit if you are building a simple beauty routine",
}
RULES_MAX_AGE_DAYS = 7

THIRD_PARTY_PER_SUB_DAYS = 7          # <= 1 post/comment per third-party subreddit per 7 days
THIRD_PARTY_PER_DAY = 3               # <= 3 third-party publications per day in total
OWNED_PER_DAY = 2                     # own subreddit: <= 2 automatic posts per day
PRODUCT_COOLDOWN_DAYS = 30            # same product in third-party communities <= once per 30 days
OWNED_PRODUCT_COOLDOWN_DAYS = 14      # same product in our own subreddit <= once per 14 days
DUPLICATE_JACCARD = 0.5

STATUSES = ("discovered", "draft_generated", "ready", "approved", "published", "rejected", "skipped", "failed")
TRANSITIONS = {
    "discovered": {"draft_generated", "rejected", "skipped", "failed"},
    "draft_generated": {"ready", "rejected", "skipped", "failed"},
    "ready": {"ready", "approved", "rejected", "skipped"},
    "approved": {"published", "failed", "ready", "rejected", "skipped"},
    "failed": {"ready", "rejected", "skipped"},
    "rejected": {"ready"},     # only through `edit` (re-validated)
    "skipped": {"ready"},      # only through `edit` (re-validated)
    "published": set(),
}
LEGACY_STATUS = {"pending_review": "ready"}  # first-version name

# Quality gates
RELEVANCE_MIN = 20                      # relevance points (of 40): at least one real shared term with the product
WORD_BOUNDS = {"comment": (60, 300), "answer": (100, 500)}
SENSITIVE = {   # topic -> policy. answer-only: help, never mention products/links. skip: we don't answer at all.
    "self-harm": ("skip", r"\b(suicid\w*|self[- ]?harm|kill (my|him|her)self|end my life|want to die)\b"),
    "medical": ("skip", r"\b(doctor|disease|symptom\w*|medicine|medication|diagnos\w*|pregnan\w*|diabet\w*|cancer|infection|"
                        r"allerg\w*|dosage|prescription|treatment for|side effects?)\b"),
    "legal": ("skip", r"\b(lawyer|advocate|legal advice|court|lawsuit|sue|police complaint|fir\b|divorce|custody|consumer forum)\b"),
    "financial-distress": ("skip", r"\b(debt|loan default|bankrupt\w*|can'?t afford|cannot afford|lost my job|eviction|emi bounce\w*)\b"),
    "religious-practice": ("answer-only", r"\b(puja vidhi|pooja vidhi|vidhi|ritual\w*|mantra\w*|worship|pray\w*|auspicious|muhurat\w*|"
                                          r"vastu|which (side|direction)|what direction|facing (east|west|north|south)|"
                                          r"(is it|is that) (good|bad|right|ok|okay|wrong|harmful|lucky|unlucky|auspicious|inauspicious) to (keep|place|hang|paste|carry|wear|put)|"
                                          r"can (i|we) (keep|place|paste|carry)|proper way to (place|keep))\b"),
}

AFFILIATE_HOST_PARTS = ("amazon.", "amzn.", "flipkart.", "meesho.", "myntra.") + gs.NETWORK_HOSTS
URL_RE = re.compile(r"https?://[^\s)\]>\"']+", re.I)
CLAIM_RE = re.compile(r"(₹\s?\d|\brs\.?\s?\d|\binr\s?\d|\d+\s?%\s?off|\bdiscount(ed)?\b|\b[1-5](\.\d)?\s?(stars?|★)"
                      r"|\brated\s+[1-5]|\bin stock\b|\bout of stock\b|\blowest price\b|\bprice drop\b)", re.I)

FORBID_PROMO = re.compile(r"(no|not allowed|don'?t|do not|prohibited|banned|forbidden|isn'?t allowed)\W+(\w+\W+){0,6}?"
                          r"(self[- ]?promo\w*|promotion\w*|advertis\w*|marketing|spam|referral|affiliate)"
                          r"|(self[- ]?promo\w*|promotion\w*|advertis\w*|affiliate|referral)\W+(\w+\W+){0,5}?"
                          r"(not allowed|prohibited|banned|forbidden|will be removed|isn'?t allowed)", re.I)
FORBID_LINKS = re.compile(r"(no|not allowed|don'?t|do not)\W+(\w+\W+){0,3}?(links?|urls?)\b"
                          r"|\blinks?\b\W+(\w+\W+){0,4}?(not allowed|prohibited|banned|will be removed)", re.I)
FORBID_BOTS = re.compile(r"(no|not allowed|don'?t|do not|prohibited|banned)\W+(\w+\W+){0,3}?(bots?|automat\w+|ai[- ]generated|chatgpt)"
                         r"|\b(bots?|ai[- ]generated)\b\W+(\w+\W+){0,4}?(not allowed|prohibited|banned|will be removed)", re.I)
ALLOW_AFFILIATE = re.compile(r"affiliate links?\W+(\w+\W+){0,4}?(is |are )?(allowed|permitted|welcome|ok)\b", re.I)
ALLOW_PROMO = re.compile(r"(self[- ]?promo\w*|promotion|links? to your (own )?(site|blog|content)|affiliate links?)\W+"
                         r"(\w+\W+){0,4}?(is |are )?(allowed|permitted|welcome|ok)\b", re.I)


def now():
    return dt.datetime.now()


def today():
    return dt.date.today()


def stamp():
    return now().isoformat(timespec="seconds")


def days_since(iso, ref=None):
    try:
        t = dt.datetime.fromisoformat(str(iso)[:19])
    except (TypeError, ValueError):
        return 10 ** 6
    return ((ref or now()) - t).total_seconds() / 86400


# ------------------------------------------------------------------ switches

def switch(name):
    return gs.env(name) == "1"


def auto_publish_enabled(platform):
    """(enabled, reason). Master COMMUNITY_AUTO_PUBLISH AND the platform switch must both be 1."""
    if not switch("COMMUNITY_AUTO_PUBLISH"):
        return False, "COMMUNITY_AUTO_PUBLISH is off"
    if platform == "quora":
        return False, ("QUORA_AUTO_POST=1 ignored: Quora has no supported publishing API" if switch("QUORA_AUTO_POST")
                       else "QUORA_AUTO_POST is off (and Quora has no supported publishing API)")
    if not (switch("REDDIT_AUTO_POST") or switch("COMMUNITY_REDDIT_PUBLISH")):  # legacy alias
        return False, "REDDIT_AUTO_POST is off"
    return True, ""


# ------------------------------------------------------------------ rules registry

def parse_rules(rules):
    """rules: list of {short_name, description} (Reddit API shape) or plain strings -> flags dict."""
    text = " \n".join((r.get("short_name", "") + ". " + r.get("description", "")) if isinstance(r, dict) else str(r)
                      for r in rules or [])
    forbids_promo = bool(FORBID_PROMO.search(text))
    forbids_links = bool(FORBID_LINKS.search(text))
    forbids_affiliate = forbids_promo or bool(re.search(r"(no|not allowed|banned|prohibited)\W+(\w+\W+){0,3}?(affiliate|referral)", text, re.I))
    forbids_bots = bool(FORBID_BOTS.search(text))
    allows = bool(ALLOW_PROMO.search(text)) and not forbids_promo
    return {"allow_links": allows and not forbids_links, "allow_self_promo": allows,
            "allow_affiliate": False if forbids_affiliate else (True if allows and ALLOW_AFFILIATE.search(text) and not forbids_links else None),
            "forbids_promo": forbids_promo, "forbids_links": forbids_links, "bot_policy": "forbids" if forbids_bots else "unknown"}


def explain_rules(entry):
    if not entry:
        return "no rules on record"
    if entry.get("override"):
        return f"owner override: {entry['override']}"
    if entry.get("excluded"):
        return entry.get("note") or "excluded in research (never promote)"
    f = entry.get("flags")
    if not f:
        return "rules not fetched yet (" + (entry.get("rule_hint") or "unverified") + ")"
    bits = [k for k in ("forbids_promo", "forbids_links") if f.get(k)] + (["no bots"] if f.get("bot_policy") == "forbids" else [])
    bits += ["explicitly allows self-promotion + links"] if f.get("allow_self_promo") and f.get("allow_links") else []
    return (", ".join(bits) or "rules silent on promotion") + f" (fetched {str(entry.get('fetched_at'))[:10]})"


def status_from(entry):
    if not entry:
        return "unverified"
    if entry.get("override") in ("allows", "forbids", "silent"):
        return "verified-" + entry["override"]
    if entry.get("excluded"):
        return "verified-forbids"
    flags = entry.get("flags")
    if not entry.get("fetched_at") or not flags:
        return "unverified"
    if flags.get("forbids_promo") or flags.get("bot_policy") == "forbids":
        return "verified-forbids"
    if flags.get("allow_self_promo") and flags.get("allow_links") and not entry.get("answer_only"):
        return "verified-allows"
    return "verified-silent"


def load_rules():
    reg = gs.load_json(RULES, {})
    reg.setdefault("subreddits", {})
    return reg


def owned_config():
    """data/community/owned-subreddits.json -> {name: entry}. Entry fields (all needed for auto-publish):
    name, confirmed_by, confirmed_at (owner confirms it is their subreddit), disclosure_phrase (must appear in the
    sidebar/description, default "automated"), limits {per_day, product_cooldown_days}, content_rules
    {site_link: true|false, affiliate_links: false}. Plain strings are accepted but count as unconfirmed."""
    out = {}
    for e in gs.load_json(OWNED, []):
        e = {"name": e} if isinstance(e, str) else dict(e)
        name = str(e.get("name", "")).lower().removeprefix("r/")
        if name:
            out[name] = {**e, "name": name}
    return out


def owned_subreddits():
    return set(owned_config())


def owned_limits(sub):
    lim = (owned_config().get(sub) or {}).get("limits") or {}
    return int(lim.get("per_day") or OWNED_PER_DAY), int(lim.get("product_cooldown_days") or OWNED_PRODUCT_COOLDOWN_DAYS)


def owned_preconditions(sub, client_factory=None):
    """Blockers (list of strings) for automatic publishing to an own subreddit. Empty list = allowed."""
    blockers = []
    e = owned_config().get((sub or "").lower())
    if not e:
        return [f"r/{sub} is not listed in data/community/owned-subreddits.json"]
    if not (e.get("confirmed_by") and e.get("confirmed_at")):
        blockers.append(f"r/{sub}: owner confirmation missing (confirmed_by + confirmed_at)")
    lim = e.get("limits") or {}
    if not (isinstance(lim.get("per_day"), int) and isinstance(lim.get("product_cooldown_days"), int)):
        blockers.append(f"r/{sub}: limits.per_day and limits.product_cooldown_days not configured")
    rules = e.get("content_rules")
    if not isinstance(rules, dict) or rules.get("affiliate_links") is not False:
        blockers.append(f"r/{sub}: content_rules not configured (needs affiliate_links: false)")
    if not switch("COMMUNITY_AUTO_PUBLISH"):
        blockers.append("COMMUNITY_AUTO_PUBLISH is off")
    if not (switch("REDDIT_AUTO_POST") or switch("COMMUNITY_REDDIT_PUBLISH")):
        blockers.append("REDDIT_AUTO_POST is off")
    status, missing = reddit_status()
    if status != gs.CONFIGURED:
        blockers.append(f"Reddit API credentials missing ({', '.join(missing)})")
        return blockers
    try:
        client = (client_factory or Reddit)()
        me = (client.me() or "").lower()
        if not me:
            blockers.append("Reddit token works but the account name could not be read")
        mods = {m.lower() for m in client.moderators(sub)}
        if me and me not in mods:
            blockers.append(f"u/{me} is not a moderator of r/{sub}")
        about = client.about(sub)
        phrase = (e.get("disclosure_phrase") or "automated").lower()
        if phrase not in (about.get("public_description", "") + " " + about.get("description", "")).lower():
            blockers.append(f"r/{sub} sidebar/description lacks the automation disclosure phrase '{phrase}'")
    except Exception as ex:
        blockers.append(f"Reddit check failed: {str(ex)[:160]}")
    return blockers


def rules_status(sub, registry=None):
    sub = (sub or "").lower().removeprefix("r/")
    if sub in owned_subreddits():
        return "owned"
    return status_from((registry or load_rules())["subreddits"].get(sub))


def answer_only(sub, registry=None):
    """Communities where we answer but never mention products or links (e.g. religious-practice subs)."""
    return bool((registry or load_rules())["subreddits"].get((sub or "").lower(), {}).get("answer_only"))


def record_rules(sub, rules, source="reddit-api"):
    reg = load_rules()
    e = reg["subreddits"].setdefault(sub.lower(), {})
    e.update({"rules": [{"short_name": r.get("short_name", ""), "description": (r.get("description") or "")[:600]}
                        for r in rules], "fetched_at": stamp(), "source": source, "flags": parse_rules(rules)})
    gs.save_json(RULES, reg)
    return status_from(e)


def seed_from_research(path=None):
    """Seed registry rows from research/reddit-community-database.md (tier + hints; rules stay unverified)."""
    path = Path(path or gs.ROOT / "research" / "reddit-community-database.md")
    if not path.exists():
        return 0
    reg = load_rules()
    added = 0
    for line in path.read_text().splitlines():
        m = re.match(r"\|\s*\d+\s*\|\s*\[r/(\w+)\]", line)
        if not m:
            continue
        cells = [c.strip() for c in line.strip("|").split("|")]
        sub = m.group(1).lower()
        if sub in reg["subreddits"]:
            continue
        tier = cells[9] if len(cells) > 9 else ""
        reg["subreddits"][sub] = {"tier": tier, "rule_hint": cells[8] if len(cells) > 8 else "",
                                  "approach": cells[10] if len(cells) > 10 else "", "source": "research/reddit-community-database.md",
                                  "excluded": tier.lower().startswith("excluded") or None, "fetched_at": None, "flags": None}
        added += 1
    gs.save_json(RULES, reg)
    return added


def candidate_subreddits(registry=None):
    reg = (registry or load_rules())["subreddits"]
    out = [(s, e) for s, e in reg.items() if status_from(e) != "verified-forbids" and str(e.get("tier", "")).strip()[:1] in "12"]
    return [s for s, e in sorted(out, key=lambda x: str(x[1].get("tier", "9")))]


def publish_path(platform, status):
    if platform == "quora":
        return "manual"
    return {"owned": "owned-auto", "verified-allows": "api-after-approval"}.get(status, "manual")


# ------------------------------------------------------------------ text checks

def links_in(text):
    return URL_RE.findall(text or "")


def is_affiliate_url(url):
    host = urllib.parse.urlparse(url).netloc.lower()
    return any(part in host for part in AFFILIATE_HOST_PARTS) or gs.is_our_link(url)


def is_site_url(url):
    return urllib.parse.urlparse(url).netloc.lower() == urllib.parse.urlparse(gs.SITE_URL).netloc


def shingles(text, n=5):
    w = re.findall(r"[a-z0-9]+", (text or "").lower())
    return {" ".join(w[i:i + n]) for i in range(max(1, len(w) - n + 1))}


def jaccard(a, b):
    sa, sb = shingles(a), shingles(b)
    return len(sa & sb) / len(sa | sb) if sa and sb else 0.0


def is_near_duplicate(text, previous, threshold=DUPLICATE_JACCARD):
    return any(jaccard(text, p) >= threshold for p in previous)


def sensitive_topic(text):
    """(topic, policy) for the first sensitive topic found in a discussion title/excerpt, else (None, None)."""
    for topic, (policy, pattern) in SENSITIVE.items():
        if re.search(pattern, text or "", re.I):
            return topic, policy
    return None, None


def devanagari_ratio(text):
    letters = re.findall(r"[A-Za-z\u0900-\u097F]", text or "")
    return sum(1 for c in letters if "\u0900" <= c <= "\u097F") / len(letters) if letters else 0.0


def is_answer_only(item):
    return bool(item.get("answer_only")) or (item.get("platform") == "reddit" and answer_only(item.get("community")))


def link_policy(item, registry=None):
    """none: answer only, no product/link | site: link to OUR product page (+utm) | affiliate: tagged retailer link.
    Quora -> site (never affiliate). Reddit: own subreddit -> site; rules verified-allow affiliate links -> affiliate;
    rules forbid links/promotion -> none; allow links but not affiliate, or silent/unverified -> site."""
    if is_answer_only(item):
        return "none"
    if item.get("platform") == "quora":
        return "site"
    status = item.get("rules_status") or rules_status(item.get("community"), registry)
    if status == "owned":
        return "site"
    if status == "verified-forbids":
        return "none"
    e = (registry or load_rules())["subreddits"].get((item.get("community") or "").lower(), {})
    flags = e.get("flags") or {}
    if e.get("override") != "allows" and flags.get("forbids_links"):
        return "none"
    if status == "verified-allows" and (flags.get("allow_affiliate") is True or e.get("allow_affiliate_override") is True):
        return "affiliate"
    return "site"


def link_allowed(item):
    return link_policy(item) != "none"


def reddit_tag():
    return gs.amazon_tag("reddit")  # AMAZON_TAG_REDDIT, else the main Store ID


def our_tags():
    return gs.all_amazon_tags()


def is_tagged_affiliate(url):
    """Our own affiliate link: amazon.in with one of our tags, or one of our network share links."""
    u = urllib.parse.urlparse(url)
    if "amazon." in u.netloc.lower():
        return bool(our_tags() & set(urllib.parse.parse_qs(u.query).get("tag", [])))
    return any(u.netloc.lower() == h or u.netloc.lower().endswith("." + h) for h in gs.NETWORK_HOSTS)


def product_page_url(p, source, medium, campaign):
    key = gs.product_key(p)
    utm = urllib.parse.urlencode({"utm_source": source, "utm_medium": medium, "utm_campaign": campaign})
    if gs.product_page_file(key).exists():
        return f"{gs.product_page_url(key)}?{utm}"
    return f"{gs.SITE_URL}/picks.html?{utm}#{key}"


def product_link(item, p, policy=None):
    policy = policy or link_policy(item)
    if policy == "none":
        return ""
    if policy == "affiliate":
        if p.get("store", "amazon") == "amazon" and p.get("asin") and reddit_tag():
            return f"https://www.amazon.in/dp/{p['asin']}?tag={urllib.parse.quote(reddit_tag())}"
        if p.get("url") and is_tagged_affiliate(p["url"]):
            return p["url"]
    if item.get("platform") == "quora":
        return product_page_url(p, "quora", "answer", item.get("id", "community"))
    return product_page_url(p, f"reddit_{(item.get('community') or 'own').lower()}", item.get("kind") or "comment",
                            item.get("id", "community"))


def product_paragraph(p):
    title = p["title"] if len(p["title"]) <= 90 else p["title"][:90].rsplit(" ", 1)[0]
    blurb = (p.get("blurb") or "").strip()
    suits = SUITS.get(p.get("category"), "a fit if it matches what you described")
    return f"If it helps, one option: {title}. {blurb + ' ' if blurb else ''}It is {suits}."


def compose(item, answer, products):
    """Answer first, then up to MAX_PRODUCTS product paragraphs each followed by its link (per link policy),
    then the right disclosure. Returns (text, mentions_product)."""
    text = (answer or "").strip()
    policy = link_policy(item)
    products = [] if policy == "none" else list(products)[:MAX_PRODUCTS]
    if not products:
        return text, False
    parts, links = [], 0
    for p in products:
        link = product_link(item, p, policy)
        parts.append(product_paragraph(p) + (f"\n{link}" if link and links < MAX_LINKS else ""))
        links += bool(link)
    disclosure = DISCLOSURE_LINK if links else DISCLOSURE
    return f"{text}\n\n" + "\n\n".join(parts) + f"\n\n{disclosure}", True


def validate_draft(d, link_ok=None, previous=()):
    """(ok, reason, text). Rejects instead of silently editing, except normalising the disclosure line."""
    text = (d.get("text") if "text" in d else d.get("draft") or "").strip()
    if len(text) < 120:
        return False, "too short to be a complete answer", text
    policy = link_policy(d) if d.get("platform") else ("site" if link_ok else "none")
    urls = links_in(text)
    for u in urls:
        if is_site_url(u):
            if policy == "none":
                return False, "contains a link where links are not permitted", text
        elif is_affiliate_url(u) or is_tagged_affiliate(u):
            if d.get("platform") == "quora":
                return False, "contains an affiliate/retailer link (never allowed on Quora)", text
            if policy != "affiliate" or not is_tagged_affiliate(u):
                return False, "contains an affiliate/retailer link where only our own page (or nothing) is allowed", text
        else:
            return False, "contains a non-Going-Social link", text
    if len(urls) > MAX_LINKS:
        return False, f"more than {MAX_LINKS} links", text
    if CLAIM_RE.search(text):
        return False, "contains a price/discount/rating/availability claim", text
    if is_answer_only(d) and (d.get("mentions_product") or urls or "going social" in text.lower()):
        return False, "answer-only topic/community: products, links and our site must not be mentioned", text
    kind = d.get("kind")
    if kind in WORD_BOUNDS:
        n, (lo, hi) = len(text.split()), WORD_BOUNDS[kind]
        if not lo <= n <= hi:
            return False, f"length {n} words outside {lo}-{hi}", text
        first = re.split(r"\n\s*\n", text, 1)[0]
        before = re.split(r"https?://|if it helps, one option", text, 1, flags=re.I)[0]
        sentences = [x for x in re.split(r"(?<=[.!?।])\s+", before.strip()) if len(x.split()) >= 4]
        if (len(sentences) < 2 or len(first.split()) < 15 or links_in(first) or "going social" in first.lower()
                or "disclosure" in first.lower()
                or re.match(r"\s*(check out|buy|get this|i recommend (this|the) product|here'?s a link)", first, re.I)):
            return False, "not answer-first (at least two helpful sentences before any product or link)", text
    if d.get("title"):
        q, a = devanagari_ratio(d["title"] + " " + (d.get("excerpt") or "")), devanagari_ratio(text)
        if (q >= 0.3) != (a >= 0.3):
            return False, "language does not match the question", text
    if previous and is_near_duplicate(text, previous):
        return False, "near-duplicate of an earlier draft", text
    if urls or d.get("mentions_product"):
        body = "\n".join(l for l in text.splitlines() if not l.strip().lower().startswith("disclosure:")).rstrip()
        text = f"{body}\n\n{DISCLOSURE_LINK if urls else DISCLOSURE}"
    if re.search(r"commission|कमीशन", text, re.I):   # owner rule (30 Nov 2026): never in anything public
        return False, "mentions commission (only '#ad · affiliate link' style disclosure is allowed)", text
    return True, "", text


# ------------------------------------------------------------------ item store + lifecycle

def item_id(platform, discussion_id):
    return f"{platform[0]}-{hashlib.sha1(f'{platform}:{discussion_id}'.encode()).hexdigest()[:10]}"


def discussion_id_for(platform, url):
    if platform == "reddit":
        m = re.search(r"/comments/([a-z0-9]+)", url or "", re.I)
        return m.group(1).lower() if m else url
    m = re.match(r"https://(www\.)?quora\.com/([^?#/]+)", url or "")
    return m.group(2) if m else url


def load_items():
    items = gs.load_json(ITEMS, None)
    if items is None:
        items = migrate()
    for it in items.values():   # rename first-version statuses
        if it.get("status") in LEGACY_STATUS:
            new = LEGACY_STATUS[it["status"]]
            it.setdefault("history", []).append({"at": stamp(), "from": it["status"], "to": new, "actor": "migration",
                                                 "note": "status renamed (ready = passed automated checks, no review needed)"})
            it["status"] = new
    return items


def save_items(items):
    gs.save_json(ITEMS, items)


def transition(item, to, actor="auto", note=""):
    frm = item.get("status")
    if frm is not None and to not in TRANSITIONS.get(frm, set()):
        raise ValueError(f"{item.get('id')}: cannot go from {frm} to {to}")
    item["status"] = to
    item.setdefault("history", []).append({"at": stamp(), "from": frm, "to": to, "actor": actor, "note": note[:300]})
    return item


def new_item(platform, url, title, *, kind, community="", excerpt="", source="", discussion_id=None, actor="auto"):
    did = discussion_id or discussion_id_for(platform, url)
    it = {"id": item_id(platform, did), "platform": platform, "kind": kind, "discussion_id": did, "url": url,
          "community": community, "title": title[:300], "excerpt": excerpt[:600], "discovered_at": stamp(), "source": source,
          "product_asins": [], "score": 0, "score_explanation": {}, "rules_status": "", "publish_path": "manual",
          "draft": "", "mentions_product": False, "status": None, "published_url": "", "published_at": "", "error": "",
          "history": []}
    return transition(it, "discovered", actor, f"found via {source or 'unknown'}")


def title_key(it):
    return it.get("platform", "") + ":" + re.sub(r"[^a-z0-9]+", "", (it.get("title") or "").lower())[:120]


def add_items(items, new):
    """Dedup by id (platform + discussion id), by url and by normalised title (the same Quora question is often
    reachable under several URL slugs). Returns the list actually added."""
    urls = {i.get("url") for i in items.values() if i.get("url")}
    titles = {title_key(i) for i in items.values() if i.get("kind") != "post" and i.get("title")}
    added = []
    for it in new:
        tk = title_key(it) if it.get("kind") != "post" and it.get("title") else None
        if it["id"] in items or (it.get("url") and it["url"] in urls) or (tk and tk in titles):
            continue
        items[it["id"]] = it
        urls.add(it.get("url"))
        titles.add(tk)
        added.append(it)
    return added


def migrate():
    """Build items.json from the first-version files (opportunities/*.json, drafts.json, history.json)."""
    items = {}
    legacy_status = {"auto": "ready", "needs-approval": "ready", "manual-only": "ready",
                     "ready-manual": "ready", "rejected": "rejected", "published": "published",
                     "published-manual": "published", "failed": "failed"}
    for f in sorted((DIR / "opportunities").glob("*.json")) if (DIR / "opportunities").exists() else []:
        for o in gs.load_json(f, {}).get("items", []):
            it = new_item(o["platform"], o["url"], o.get("title", ""), kind=o.get("kind", "comment"),
                          community=o.get("subreddit", ""), source=o.get("source", ""), actor="migration")
            it.update(product_asins=[o["product_key"]] if o.get("product_key") else [], score=o.get("score", 0),
                      rules_status=o.get("rules_status", ""), publish_path=publish_path(o["platform"], o.get("rules_status")),
                      discovered_at=gs.load_json(f, {}).get("generated_at", it["discovered_at"]))
            add_items(items, [it])
    hist = gs.load_json(HISTORY, {})
    for d in gs.load_json(DRAFTS, {}).values():
        did = discussion_id_for(d["platform"], d.get("thread_url")) if d.get("thread_url") else d["id"]
        iid = item_id(d["platform"], did)
        it = items.get(iid) or new_item(d["platform"], d.get("thread_url", ""), d.get("title", ""), kind=d.get("kind", "comment"),
                                        community=d.get("subreddit", ""), discussion_id=did, actor="migration")
        it.update(draft=d.get("text", ""), mentions_product=d.get("mentions_product", False),
                  product_asins=[d["product_key"]] if d.get("product_key") else it["product_asins"],
                  rules_status=d.get("rules_status", it["rules_status"]))
        it["publish_path"] = publish_path(it["platform"], it["rules_status"])
        target = legacy_status.get(d.get("status"), "ready")
        it["status"] = target
        it["history"].append({"at": stamp(), "from": "discovered", "to": target, "actor": "migration",
                              "note": f"legacy status {d.get('status')}" + (f": {d['reason']}" if d.get("reason") else "")})
        h = hist.get(d["id"])
        if h:
            it.update(published_url=h.get("url", ""), published_at=h.get("at", ""), error=h.get("failure_reason", ""))
        items[iid] = it
    if items:
        save_items(items)
    return items


# ------------------------------------------------------------------ cooldowns / caps

def can_publish(item, items, ref=None):
    """(ok, reason) for caps and cooldowns. Owned vs third-party have separate limits."""
    ref = ref or now()
    pubs = [i for i in items.values() if i.get("status") == "published" and i.get("platform") == "reddit" and i["id"] != item.get("id")]
    sub = (item.get("community") or "").lower()
    owned = item.get("rules_status") == "owned"
    todays = [i for i in pubs if str(i.get("published_at", ""))[:10] == ref.date().isoformat()]
    if owned:
        per_day, cool = owned_limits(sub)
        if sum(1 for i in todays if i.get("rules_status") == "owned" and (i.get("community") or "").lower() == sub) >= per_day:
            return False, f"own-subreddit daily cap ({per_day}) reached"
    else:
        if sum(1 for i in todays if i.get("rules_status") != "owned") >= THIRD_PARTY_PER_DAY:
            return False, f"third-party daily cap ({THIRD_PARTY_PER_DAY}) reached"
        if any((i.get("community") or "").lower() == sub and i.get("rules_status") != "owned"
               and days_since(i.get("published_at"), ref) < THIRD_PARTY_PER_SUB_DAYS for i in pubs):
            return False, f"r/{sub} already used in the last {THIRD_PARTY_PER_SUB_DAYS} days"
        cool = PRODUCT_COOLDOWN_DAYS
    asins = set(item.get("product_asins") or [])
    if item.get("mentions_product") and asins and any(
            asins & set(i.get("product_asins") or []) and i.get("mentions_product") and (i.get("rules_status") == "owned") == owned
            and days_since(i.get("published_at"), ref) < cool for i in pubs):
        return False, f"product promoted in the last {cool} days"
    if item.get("url") and any(i.get("url") == item["url"] and i.get("kind") != "post" for i in pubs):
        return False, "already replied in this thread"
    return True, ""


# ------------------------------------------------------------------ Reddit official API (OAuth)

REDDIT_KEYS = ("REDDIT_CLIENT_ID", "REDDIT_CLIENT_SECRET", "REDDIT_USERNAME")
REDDIT_SCOPES = "identity read submit"   # identity: who am I; read: rules/search; submit: post + comment


def reddit_status():
    status, missing = gs.integration_status(*REDDIT_KEYS)
    if status == gs.CONFIGURED and not (gs.env("REDDIT_PASSWORD") or gs.env("REDDIT_REFRESH_TOKEN")):
        return gs.NOT_CONFIGURED, ["REDDIT_PASSWORD or REDDIT_REFRESH_TOKEN"]
    return status, missing


class RedditError(RuntimeError):
    def __init__(self, status, reason):
        super().__init__(f"Reddit HTTP {status}: {reason}")
        self.status = status


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


class Reddit:
    """Minimal official-API client for a 'script' app. Retries with exponential backoff on 5xx/network errors,
    honours 429 Retry-After and X-Ratelimit-Remaining/Reset, refreshes the token when it expires or on 401.
    Error messages never include request bodies or tokens."""

    TOKEN_URL = "https://www.reddit.com/api/v1/access_token"
    API = "https://oauth.reddit.com"

    def __init__(self, opener=None, sleep=time.sleep, clock=time.time, retries=4):
        status, missing = reddit_status()
        if status != gs.CONFIGURED:
            raise RuntimeError(f"Reddit {status}: missing {', '.join(missing)}")
        self.opener, self.sleep, self.clock, self.retries = opener or urllib.request.urlopen, sleep, clock, retries
        self.ua = gs.env("REDDIT_USER_AGENT") or f"script:goingsocial-community:v1 (by /u/{gs.env('REDDIT_USERNAME')})"
        self.token, self.expires, self.remaining, self.reset, self.last_fullname = None, 0.0, None, None, None
        self.refresh_token()

    def refresh_token(self):
        basic = base64.b64encode(f"{gs.env('REDDIT_CLIENT_ID')}:{gs.env('REDDIT_CLIENT_SECRET')}".encode()).decode()
        form = ({"grant_type": "refresh_token", "refresh_token": gs.env("REDDIT_REFRESH_TOKEN")} if gs.env("REDDIT_REFRESH_TOKEN")
                else {"grant_type": "password", "username": gs.env("REDDIT_USERNAME"), "password": gs.env("REDDIT_PASSWORD"),
                      "scope": REDDIT_SCOPES})
        req = urllib.request.Request(self.TOKEN_URL, data=urllib.parse.urlencode(form).encode(), method="POST",
                                     headers={"Authorization": f"Basic {basic}", "User-Agent": self.ua,
                                              "Content-Type": "application/x-www-form-urlencoded"})
        tok = self._send(req, auth=False)
        if "access_token" not in tok:
            raise RedditError(200, f"token refused ({tok.get('error', 'unknown')})")
        self.token = tok["access_token"]
        self.expires = self.clock() + float(tok.get("expires_in", 3600))

    def _send(self, req, auth=True):
        refreshed = False
        for attempt in range(self.retries + 1):
            if self.remaining is not None and self.remaining < 1 and self.reset:
                self.sleep(min(self.reset, 600))   # window used up: wait for the reset
                self.remaining = None
            if auth:
                if self.clock() > self.expires - 60:
                    self.refresh_token()
                req.headers["Authorization"] = f"Bearer {self.token}"   # urllib stores header names capitalised
            try:
                with self.opener(req, timeout=30) as r:
                    h = getattr(r, "headers", {}) or {}
                    self.remaining, self.reset = _num(h.get("X-Ratelimit-Remaining")), _num(h.get("X-Ratelimit-Reset"))
                    raw = r.read().decode("utf-8", "replace")
                    return json.loads(raw) if raw.strip() else {}
            except urllib.error.HTTPError as e:
                h = e.headers or {}
                body_raw = e.read() if hasattr(e, "read") else b""
                e.close()
                if e.code == 401 and auth and not refreshed:
                    refreshed = True
                    self.refresh_token()
                    continue
                if (e.code == 429 or 500 <= e.code < 600) and attempt < self.retries:
                    wait = _num(h.get("Retry-After")) or (_num(h.get("X-Ratelimit-Reset")) if e.code == 429 else None) \
                        or (2 ** attempt) + random.random()
                    self.sleep(min(wait, 600))
                    continue
                reason = ""
                try:
                    body = json.loads(body_raw.decode() or "{}")
                    reason = str(body.get("error") or body.get("message") or "")[:80]
                except Exception:
                    pass
                raise RedditError(e.code, reason or e.reason) from None
            except urllib.error.URLError as e:
                if attempt < self.retries:
                    self.sleep((2 ** attempt) + random.random())
                    continue
                raise RedditError(0, f"network: {e.reason}") from None
        raise RedditError(0, "retries exhausted")

    def get(self, path, **params):
        q = urllib.parse.urlencode({**params, "raw_json": 1})
        return self._send(urllib.request.Request(f"{self.API}{path}?{q}", headers={"User-Agent": self.ua}))

    def post(self, path, form):
        return self._send(urllib.request.Request(f"{self.API}{path}", method="POST",
                                                 data=urllib.parse.urlencode({**form, "api_type": "json"}).encode(),
                                                 headers={"User-Agent": self.ua, "Content-Type": "application/x-www-form-urlencoded"}))

    def me(self):
        return self.get("/api/v1/me").get("name")

    def moderators(self, sub):
        return [c.get("name", "") for c in self.get(f"/r/{sub}/about/moderators").get("data", {}).get("children", [])]

    def about(self, sub):
        return self.get(f"/r/{sub}/about").get("data", {})

    def info(self, fullnames):
        """Score/num_comments of our own published posts/comments (t3_/t1_ fullnames)."""
        if not fullnames:
            return {}
        res = self.get("/api/info", id=",".join(fullnames[:100]))
        return {c["data"].get("name"): {"score": c["data"].get("score"), "num_comments": c["data"].get("num_comments")}
                for c in res.get("data", {}).get("children", [])}

    def rules(self, sub):
        return self.get(f"/r/{sub}/about/rules").get("rules", [])

    def search(self, sub, query, limit=10):
        res = self.get(f"/r/{sub}/search", q=query, restrict_sr=1, sort="new", t="week", limit=limit)
        return [c["data"] for c in res.get("data", {}).get("children", [])]

    @staticmethod
    def _check(res):
        j = res.get("json", {})
        if j.get("errors"):
            raise RedditError(200, f"refused: {j['errors']}"[:200])
        return j.get("data", {})

    def submit_self(self, sub, title, text):
        data = self._check(self.post("/api/submit", {"sr": sub, "kind": "self", "title": title[:300], "text": text,
                                                     "resubmit": "false", "sendreplies": "true"}))
        if not data.get("url"):
            raise RedditError(200, "no post URL returned")
        self.last_fullname = data.get("name") or (f"t3_{data['id']}" if data.get("id") else None)
        return data["url"]

    def comment(self, thread_url, text):
        m = re.search(r"/comments/([a-z0-9]+)", thread_url or "", re.I)
        if not m:
            raise RedditError(0, "thread URL has no post id")
        things = self._check(self.post("/api/comment", {"thing_id": f"t3_{m.group(1)}", "text": text})).get("things", [])
        link = things and things[0].get("data", {}).get("permalink")
        if not link:
            raise RedditError(200, "no comment permalink returned")
        self.last_fullname = things[0].get("data", {}).get("name")
        return link if link.startswith("http") else "https://www.reddit.com" + link
