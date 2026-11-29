"""Shared helpers for Going Social automation scripts (standard library only).

Every publishing script uses these so behaviour is consistent:
  env / require_env      .env first, then process environment; never print values
  integration_status     CONFIGURED / NOT_CONFIGURED with the missing variable names
  http_json              JSON HTTP with retries, exponential backoff and 429/5xx handling
  FileLock               prevents overlapping runs (launchd + manual)
  History                append-only publish history keyed by an idempotency key
  eligible_products      verified products only, with reasons for exclusions
  affiliate_link / is_our_link   link building and validation (our tag / our network links only)
  log                    timestamped logging to logs/<name>.log and stdout
"""
import datetime as dt
import json
import os
import random
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
LOGS = ROOT / "logs"
SITE_URL = "https://goingsocial-deals.netlify.app"
NETWORK_HOSTS = ("wishlink.com", "ekaro.in", "fktr.in", "myntr.it", "linkredirect.in", "linksredirect.com")
NOT_CONFIGURED = "NOT_CONFIGURED"
CONFIGURED = "CONFIGURED"


# ------------------------------------------------------------------ env & config

def env(key, default=""):
    p = ROOT / ".env"
    if p.exists():
        for line in p.read_text().splitlines():
            if line.startswith(key + "="):
                v = line.split("=", 1)[1].strip()
                if v:
                    return v
    return os.environ.get(key, default)


def integration_status(*keys):
    missing = [k for k in keys if not env(k)]
    return (NOT_CONFIGURED, missing) if missing else (CONFIGURED, [])


def production_enabled(flag):
    """Live publishing needs an explicit flag in .env, e.g. PINTEREST_PUBLISH=1."""
    return env(flag) == "1"


# ------------------------------------------------------------------ logging

def log(name, msg):
    LOGS.mkdir(exist_ok=True)
    line = f"{dt.datetime.now().isoformat(timespec='seconds')} [{name}] {msg}"
    print(line, flush=True)
    with (LOGS / f"{name}.log").open("a") as f:
        f.write(line + "\n")


# ------------------------------------------------------------------ JSON files

def load_json(path, default):
    try:
        return json.loads(Path(path).read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        return default


def save_json(path, obj):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(obj, indent=1, ensure_ascii=False) + "\n")
    tmp.replace(path)


# ------------------------------------------------------------------ HTTP with retries

class HttpError(Exception):
    def __init__(self, status, body):
        super().__init__(f"HTTP {status}: {body[:300]}")
        self.status, self.body = status, body


def http_json(method, url, headers=None, body=None, retries=4, timeout=30, opener=None, sleep=time.sleep):
    """JSON request with exponential backoff on 429/5xx/network errors. Returns parsed JSON (or {})."""
    data = None
    headers = dict(headers or {})
    if body is not None:
        if isinstance(body, (bytes, bytearray)):
            data = bytes(body)
        elif isinstance(body, dict) and headers.get("Content-Type") == "application/x-www-form-urlencoded":
            data = urllib.parse.urlencode(body).encode()
        else:
            data = json.dumps(body).encode()
            headers.setdefault("Content-Type", "application/json")
    open_fn = opener or urllib.request.urlopen
    for attempt in range(retries + 1):
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with open_fn(req, timeout=timeout) as r:
                raw = r.read().decode("utf-8", "replace")
                return json.loads(raw) if raw.strip() else {}
        except urllib.error.HTTPError as e:
            text = e.read().decode("utf-8", "replace") if hasattr(e, "read") else ""
            if e.code == 429 or 500 <= e.code < 600:
                if attempt < retries:
                    retry_after = e.headers.get("Retry-After") if getattr(e, "headers", None) else None
                    wait = float(retry_after) if retry_after and str(retry_after).isdigit() else (2 ** attempt) + random.random()
                    sleep(min(wait, 120))
                    continue
            raise HttpError(e.code, text)
        except (urllib.error.URLError, TimeoutError) as e:  # timeouts retry with backoff too
            if attempt < retries:
                sleep((2 ** attempt) + random.random())
                continue
            raise HttpError(0, str(e))
    raise HttpError(0, "retries exhausted")


# ------------------------------------------------------------------ locking

class FileLock:
    """Exclusive lock file; a lock older than max_age seconds is treated as stale."""

    def __init__(self, name, max_age=3 * 3600):
        self.path = DATA / f".{name}.lock"
        self.max_age = max_age

    def __enter__(self):
        if self.path.exists() and time.time() - self.path.stat().st_mtime < self.max_age:
            raise RuntimeError(f"another '{self.path.name}' run is in progress")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(str(os.getpid()))
        return self

    def __exit__(self, *exc):
        self.path.unlink(missing_ok=True)
        return False


# ------------------------------------------------------------------ publish history (idempotency)

class History:
    """data/history/<channel>.json: {key: {"at": iso, ...result}}. A key is published at most once."""

    def __init__(self, channel):
        self.path = DATA / "history" / f"{channel}.json"
        self.items = load_json(self.path, {})

    def done(self, key):
        return key in self.items and self.items[key].get("status") == "published"

    def record(self, key, **info):
        self.items[key] = {"at": dt.datetime.now().isoformat(timespec="seconds"), **info}
        save_json(self.path, self.items)


# ------------------------------------------------------------------ products & links

# Per-channel Amazon tracking IDs (created once in Associates Central -> Manage Tracking IDs). Unset -> main Store ID.
CHANNEL_TAG_ENV = {"web": "AMAZON_TAG_WEB", "telegram": "AMAZON_TAG_TELEGRAM", "pinterest": "AMAZON_TAG_PINTEREST",
                   "youtube": "AMAZON_TAG_YOUTUBE", "facebook": "AMAZON_TAG_FACEBOOK", "instagram": "AMAZON_TAG_INSTAGRAM",
                   "reddit": "AMAZON_TAG_REDDIT", "quora": "AMAZON_TAG_QUORA", "newsletter": "AMAZON_TAG_NEWSLETTER",
                   "whatsapp": "AMAZON_TAG_WHATSAPP"}


def private_path(name):
    """data/private/<name>: business data that must never be committed (the repo is public)."""
    return DATA / "private" / name


def earnings_log_path(write=False):
    """Earnings log: data/private/earnings-log.csv (legacy public data/earnings-log.csv is read only as a fallback)."""
    p = private_path("earnings-log.csv")
    if write or p.exists():
        return p
    return DATA / "earnings-log.csv"


def automation(key, default=None):
    """Owner switch from data/automation.json (committed config)."""
    try:
        return json.loads((DATA / "automation.json").read_text()).get(key, default)
    except (OSError, ValueError):
        return default


def shorts_paused(env_fn=None):
    """Static YouTube Shorts are paused unless SHORTS_PAUSED=0 (env) or data/automation.json says otherwise."""
    v = (env_fn or env)("SHORTS_PAUSED")
    if v in ("0", "1"):
        return v == "1"
    return bool(automation("shorts_paused", False))


def tag_file():
    """data/tracking-ids.json: our own tracking IDs (not secret) so checks and cloud runs know them without .env."""
    try:
        d = json.loads((DATA / "tracking-ids.json").read_text())
        return {k: v for k, v in d.items() if not k.startswith("_") and isinstance(v, str) and v}
    except (OSError, ValueError):
        return {}


def amazon_tag(channel=None):
    specific = CHANNEL_TAG_ENV.get(channel or "")
    f = tag_file()
    return ((env(specific) if specific else "") or (f.get(channel) if channel else "")
            or env("AMAZON_TRACKING_ID") or f.get("main", ""))


def all_amazon_tags():
    """Every tracking ID we own: main Store ID + configured channel IDs (.env and data/tracking-ids.json)."""
    return {t for t in [env("AMAZON_TRACKING_ID")] + [env(k) for k in CHANNEL_TAG_ENV.values()]
            + list(tag_file().values()) if t}


def channel_of_tag(tag):
    """Which channel a tracking ID belongs to ('main' for the Store ID, None if not ours)."""
    for ch, k in CHANNEL_TAG_ENV.items():
        if tag and env(k) == tag:
            return ch
    f = tag_file()
    for ch, t in f.items():
        if tag and t == tag:
            return ch
    return "main" if tag and tag == env("AMAZON_TRACKING_ID") else None


def affiliate_link(p, channel=None):
    if p.get("store", "amazon") == "amazon":
        tag = amazon_tag(channel)
        if not tag or not p.get("asin"):
            return None
        return f"https://www.amazon.in/dp/{p['asin']}?tag={urllib.parse.quote(tag)}"
    return p.get("url")


def is_our_link(url, channel=None):
    """True only for amazon.in links carrying one of our tags, or our network share links."""
    if not url:
        return False
    host = urllib.parse.urlparse(url).netloc.lower()
    if "amazon." in host:
        tags = all_amazon_tags() | ({amazon_tag(channel)} if amazon_tag(channel) else set())
        q = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
        return bool(tags & set(q.get("tag", [])))
    return any(host == h or host.endswith("." + h) for h in NETWORK_HOSTS)


def product_key(p):
    return p.get("asin") or p.get("url")


def product_page_name(key):
    """File name of a product detail page: lowercase key + .html. Netlify 301-redirects any path with capital
    letters to its lowercase pretty URL, so pages, links and canonicals are all lowercase (canonical = /p/<key>.html)."""
    return f"{str(key).lower()}.html"


def product_page_file(key, site=None):
    return Path(site or ROOT / "deals-site") / "p" / product_page_name(key)


def product_page_url(key):
    return f"{SITE_URL}/p/{product_page_name(key)}"


def eligible_products(products, need_image=False, need_price=False, min_stars=3.5):
    """Return (eligible, rejected[(product, reason)]). Verified data only, nothing inferred."""
    ok, rejected, seen = [], [], set()
    for p in products:
        k = product_key(p)
        reason = None
        if not k:
            reason = "no product id"
        elif k in seen:
            reason = "duplicate"
        elif not p.get("title") or not p.get("category"):
            reason = "missing title/category"
        elif p.get("store", "amazon") == "amazon" and (p.get("_stars") or 0) < min_stars:
            reason = f"rating below {min_stars} or unverified"
        elif p.get("_available") is False:
            reason = "unavailable"
        elif p.get("_commission_note"):
            reason = p["_commission_note"]
        elif not is_our_link(affiliate_link(p)):
            reason = "no valid affiliate link"
        elif need_image and not (p.get("image_url") and p.get("image_source") in ("pa-api", "network-feed", "owner")):
            reason = "no licensed image (Amazon images only via PA-API)"
        elif need_price and not (isinstance(p.get("price_inr"), (int, float)) and p.get("price_inr") > 0
                                 and (p.get("price_source") in ("pa-api", "network-feed")
                                      # owner-confirmed EarnKaro price; never valid for Amazon (PA-API only)
                                      or (p.get("price_source") == "earnkaro" and p.get("store", "amazon") != "amazon"))):
            reason = "no verified price from an authorized source"
        if reason:
            rejected.append((p, reason))
        else:
            seen.add(k)
            ok.append(p)
    return ok, rejected


def font(size, bold=True):
    """Pillow font with the rupee glyph on macOS (Helvetica) and Linux/CI (DejaVu Sans)."""
    from PIL import ImageFont
    mac = Path("/System/Library/Fonts/Helvetica.ttc")
    if mac.exists():
        return ImageFont.truetype(str(mac), size, index=1 if bold else 0)
    for f in (["/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"] if bold else []) + \
             ["/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/dejavu/DejaVuSans.ttf"]:
        if Path(f).exists():
            return ImageFont.truetype(f, size)
    return ImageFont.load_default()


def tool_path(name):
    """Absolute path of a CLI tool: <NAME>_BIN env override, PATH, Homebrew, then nvm/npm-global installs
    (launchd jobs have a minimal PATH, so e.g. the Netlify CLI under ~/.nvm is not on it)."""
    import os as _os
    import shutil
    override = _os.environ.get(name.upper().replace("-", "_") + "_BIN")
    if override and Path(override).exists():
        return override
    found = shutil.which(name)
    if found:
        return found
    home = Path.home()
    candidates = [Path(f"/opt/homebrew/bin/{name}"), Path(f"/usr/local/bin/{name}"), home / ".npm-global" / "bin" / name]
    candidates += sorted((home / ".nvm" / "versions" / "node").glob(f"*/bin/{name}"), reverse=True)
    return next((str(c) for c in candidates if c.exists()), name)


def page_exists(path, site_dir=None):
    """Check a site page exists locally (deals-site/), mirroring Netlify pretty URLs."""
    site = Path(site_dir) if site_dir else ROOT / "deals-site"
    path = path.split("?")[0].lstrip("/") or "index.html"
    f = site / path
    return f.exists() or f.with_suffix(".html").exists()


CATEGORY_PAGE = {"Shiva Paintings": "devotional.html", "Deity Paintings": "devotional.html",
                 "Car Dashboard Idols": "car.html", "Keychains": "devotional.html", "Devotional": "devotional.html",
                 "Home Decor": "home-decor.html", "Gifts & Decor": "home-decor.html", "Home & Kitchen": "home-kitchen.html",
                 "Electronics": "electronics.html", "Personal Care": "grooming.html", "Beauty": "grooming.html",
                 "Car Accessories": "car.html", "Fashion": "fashion.html"}


def destination_for(p, source, campaign):
    page = CATEGORY_PAGE.get(p.get("category"), "picks.html")
    if not page_exists(page):
        page = "picks.html"
    return f"{SITE_URL}/{page}?utm_source={source}&utm_medium=social&utm_campaign={urllib.parse.quote(campaign)}"
