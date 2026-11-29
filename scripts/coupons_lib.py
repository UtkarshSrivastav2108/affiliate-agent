#!/usr/bin/env python3
"""Coupon platform data model + validation (docs/coupons.md).

Storage = validated JSON in data/coupons/ (the site is static; no database or auth server):
  brands.json, networks.json, campaigns.json, coupons.json, tracking_codes.json
Each file: {"_about": "...", "items": [...]}.

Rules enforced here (never bypassed by the admin CLI, page builder or sync):
  - money is integer paise with an explicit currency (no floats); dates are ISO (YYYY-MM-DD)
  - a coupon is LIVE only if: published, status active, not past expiry, explicitly verified (verified_at),
    brand active, campaign active and allowing coupons, https tracking URL on an allowlisted host
  - code coupons need a code; tracking-code coupons need an APPROVED tracking code (the advertiser assigned it)
  - "exclusive" needs a note of the advertiser's grant
  - no Amazon destinations ever (Amazon India forbids Associates from posting coupon codes)
"""
import datetime as dt
import json
import re
import urllib.parse
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DIR = ROOT / "data" / "coupons"
FILES = ("brands", "networks", "campaigns", "coupons", "tracking_codes")

STATUSES = ("draft", "active", "paused", "expired", "unverified", "archived")
TYPES = ("code", "deal", "tracking_code")
DISCOUNT_TYPES = ("percent", "flat", "none", "other")
CATEGORIES = {"beauty-grooming": "Beauty & grooming", "fashion": "Fashion", "home-kitchen": "Home & kitchen",
              "electronics": "Electronics", "other": "Other"}
COUPON_POLICIES = ("allowed", "only_supplied", "not_allowed", "unknown")
TRACKING_APPROVALS = ("approved", "pending", "rejected")
ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]{1,79}$")
CODE_RE = re.compile(r"^[A-Za-z0-9_-]{2,40}$")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


# ------------------------------------------------------------------ storage

def load(dir_=None):
    d = Path(dir_ or DIR)
    db = {}
    for name in FILES:
        f = d / f"{name}.json"
        raw = json.loads(f.read_text()) if f.exists() else {}
        db[name] = list(raw.get("items", [])) if isinstance(raw, dict) else list(raw)
        db.setdefault("_about", {})[name] = raw.get("_about", "") if isinstance(raw, dict) else ""
    return db


def save(db, dir_=None):
    d = Path(dir_ or DIR)
    d.mkdir(parents=True, exist_ok=True)
    for name in FILES:
        about = db.get("_about", {}).get(name) or f"Coupon platform {name} (see docs/coupons.md). Edit with scripts/coupon_admin.py."
        (d / f"{name}.json").write_text(json.dumps({"_about": about, "items": db[name]}, indent=1, ensure_ascii=False) + "\n")


def by_id(db, kind, key="id"):
    return {x.get(key): x for x in db.get(kind, [])}


def now_iso():
    return dt.datetime.now().isoformat(timespec="seconds")


# ------------------------------------------------------------------ helpers

def parse_date(s):
    if not s:
        return None
    if not isinstance(s, str) or not DATE_RE.match(s):
        raise ValueError(f"date must be YYYY-MM-DD: {s!r}")
    return dt.date.fromisoformat(s)


def to_paise(value):
    """'₹1,299.50' / '1299.5' / 1299 -> 129950 (int paise). Rejects negatives and junk."""
    if value is None or value == "":
        return None
    if isinstance(value, int):
        if value < 0:
            raise ValueError("amount must not be negative")
        return value * 100
    s = str(value).strip().replace(",", "").replace("₹", "").replace("INR", "").replace("Rs.", "").replace("Rs", "").strip()
    if not re.fullmatch(r"\d+(\.\d{1,2})?", s):
        raise ValueError(f"not a valid amount: {value!r}")
    rupees, _, frac = s.partition(".")
    return int(rupees) * 100 + int((frac + "00")[:2])


def fmt_inr(paise):
    if paise is None:
        return "—"
    r, p = divmod(int(paise), 100)
    s = f"{r:,}"
    return f"₹{s}" + (f".{p:02d}" if p else "")


def host_of(url):
    try:
        u = urllib.parse.urlparse(url or "")
    except ValueError:
        return "", ""
    return u.scheme, (u.hostname or "").lower()


def is_amazon_host(host):
    return bool(re.search(r"(^|\.)amazon\.|(^|\.)amzn\.|(^|\.)a\.co$", host or ""))


def host_allowed(host, allowed):
    host = (host or "").lower()
    return any(host == a.lower() or host.endswith("." + a.lower()) for a in (allowed or []) if a)


def slugify(s):
    return re.sub(r"-+", "-", re.sub(r"[^a-z0-9]+", "-", (s or "").lower())).strip("-")[:80]


# ------------------------------------------------------------------ validation

def effective_status(c, today=None):
    today = today or dt.date.today()
    if c.get("status") == "active":
        try:
            exp = parse_date(c.get("expiry_date"))
        except ValueError:
            return "unverified"
        if exp and exp < today:
            return "expired"
    return c.get("status", "draft")


def validate_brand(b):
    errs = []
    if not ID_RE.match(b.get("slug", "")):
        errs.append("brand slug must be lowercase letters/digits/hyphens")
    if not (b.get("name") or "").strip():
        errs.append("brand name required")
    sch, host = host_of(b.get("website_url"))
    if b.get("website_url") and sch != "https":
        errs.append("brand website_url must be https")
    if is_amazon_host(host) or any(is_amazon_host(h) for h in b.get("allowed_hosts", [])):
        errs.append("Amazon is not allowed in the coupon platform (Amazon India forbids posting coupon codes)")
    return errs


def validate_campaign(c, db):
    errs = []
    if not ID_RE.match(c.get("id", "")):
        errs.append("campaign id must be lowercase letters/digits/hyphens")
    if c.get("network") not in by_id(db, "networks"):
        errs.append(f"unknown network {c.get('network')!r}")
    if c.get("brand") and c["brand"] not in by_id(db, "brands", "slug"):
        errs.append(f"unknown brand {c.get('brand')!r}")
    if c.get("coupon_policy", "unknown") not in COUPON_POLICIES:
        errs.append(f"coupon_policy must be one of {COUPON_POLICIES}")
    for h in c.get("tracking_hosts", []):
        if is_amazon_host(h):
            errs.append("Amazon hosts are not allowed")
    return errs


def validate_tracking_code(t, db):
    errs = []
    if not CODE_RE.match(t.get("code", "")):
        errs.append("tracking code must be 2-40 letters/digits/-/_")
    if t.get("approval") not in TRACKING_APPROVALS:
        errs.append(f"tracking code approval must be one of {TRACKING_APPROVALS}")
    if t.get("brand") not in by_id(db, "brands", "slug"):
        errs.append(f"unknown brand {t.get('brand')!r}")
    return errs


def validate_coupon(c, db, today=None, for_publish=False):
    """List of problems. for_publish=True adds the rules a coupon must meet to go live."""
    today = today or dt.date.today()
    errs = []
    brands, camps, nets = by_id(db, "brands", "slug"), by_id(db, "campaigns"), by_id(db, "networks")
    tcodes = by_id(db, "tracking_codes")
    if not ID_RE.match(c.get("id", "")):
        errs.append("coupon id must be lowercase letters/digits/hyphens (2-80)")
    if c.get("type") not in TYPES:
        errs.append(f"type must be one of {TYPES}")
    if c.get("status", "draft") not in STATUSES:
        errs.append(f"status must be one of {STATUSES}")
    if c.get("category") not in CATEGORIES:
        errs.append(f"category must be one of {list(CATEGORIES)}")
    if not (c.get("title") or "").strip():
        errs.append("title required")
    if c.get("currency", "INR") != "INR":
        errs.append("currency must be INR")
    if c.get("discount_type", "none") not in DISCOUNT_TYPES:
        errs.append(f"discount_type must be one of {DISCOUNT_TYPES}")
    dv = c.get("discount_value")
    if dv is not None and (not isinstance(dv, int) or dv < 0):
        errs.append("discount_value must be a non-negative integer (percent, or paise for flat)")
    if c.get("discount_type") == "percent" and isinstance(dv, int) and dv > 100:
        errs.append("percent discount cannot exceed 100")
    mo = c.get("min_order_paise")
    if mo is not None and (not isinstance(mo, int) or mo < 0):
        errs.append("min_order_paise must be a non-negative integer")
    try:
        start, exp = parse_date(c.get("start_date")), parse_date(c.get("expiry_date"))
        if start and exp and exp < start:
            errs.append("expiry_date is before start_date")
    except ValueError as e:
        errs.append(str(e))
        start = exp = None
    if c.get("type") == "code" and not CODE_RE.match(c.get("code") or ""):
        errs.append("a code coupon needs a valid code (2-40 letters/digits/-/_)")
    if c.get("type") == "deal" and c.get("code"):
        errs.append("a deal has no code (use type=code)")
    if c.get("type") == "tracking_code":
        t = tcodes.get(c.get("tracking_code_id"))
        if not t:
            errs.append("tracking_code coupon needs tracking_code_id of a registered tracking code")
        elif t.get("approval") != "approved":
            errs.append("tracking code is not approved by the advertiser")
        elif (c.get("code") or t.get("code")) != t.get("code"):
            errs.append("coupon code differs from its tracking code")
    if c.get("exclusive") and not (c.get("exclusive_grant_note") or "").strip():
        errs.append("exclusive needs exclusive_grant_note (who granted exclusivity, when)")
    brand = brands.get(c.get("brand"))
    if not brand:
        errs.append(f"unknown brand {c.get('brand')!r}")
    camp = camps.get(c.get("campaign")) if c.get("campaign") else None
    if c.get("campaign") and not camp:
        errs.append(f"unknown campaign {c.get('campaign')!r}")
    if camp and c.get("network") and camp.get("network") != c.get("network"):
        errs.append("network differs from the campaign's network")
    if c.get("network") and c["network"] not in nets:
        errs.append(f"unknown network {c.get('network')!r}")
    allowed = (brand or {}).get("allowed_hosts", []) + (camp or {}).get("tracking_hosts", [])
    for field in ("tracking_url", "destination_url"):
        url = c.get(field)
        if not url:
            continue
        sch, host = host_of(url)
        if sch != "https":
            errs.append(f"{field} must be https")
        if is_amazon_host(host):
            errs.append(f"{field}: Amazon is not allowed in the coupon platform (Amazon India forbids posting coupon codes)")
        elif not host_allowed(host, allowed):
            errs.append(f"{field} host {host!r} is not in the brand/campaign allowlist")
        if re.search(r"\s", url):
            errs.append(f"{field} must not contain spaces")
    if for_publish:
        if not brand or not brand.get("active", True):
            errs.append("brand is not active")
        if not camp:
            errs.append("a published coupon needs an affiliate campaign")
        elif camp.get("status", "active") != "active":
            errs.append("campaign is not active")
        elif camp.get("coupon_policy") == "not_allowed":
            errs.append("this campaign does not allow coupon traffic")
        if not c.get("tracking_url"):
            errs.append("a published coupon needs the network's tracking_url")
        if not c.get("verified_at"):
            errs.append("not verified: run coupon_admin.py verify (verification is an explicit action)")
        if exp and exp < today:
            errs.append("already expired")
        if start and start > today:
            errs.append("starts in the future")
    return errs


def is_live(c, db, today=None):
    today = today or dt.date.today()
    return (bool(c.get("published")) and effective_status(c, today) == "active"
            and not validate_coupon(c, db, today, for_publish=True))


def live_coupons(db, today=None):
    today = today or dt.date.today()
    out = [c for c in db.get("coupons", []) if is_live(c, db, today)]
    return sorted(out, key=lambda c: (not c.get("featured"), c.get("expiry_date") or "9999-12-31", c.get("title", "")))


# ------------------------------------------------------------------ lifecycle actions

def auto_expire(db, today=None):
    """Active coupons past their expiry become 'expired' (and unpublished). Returns ids changed."""
    today = today or dt.date.today()
    changed = []
    for c in db.get("coupons", []):
        if c.get("status") == "active" and effective_status(c, today) == "expired":
            c["status"], c["published"], c["updated_at"] = "expired", False, now_iso()
            changed.append(c["id"])
    return changed


def verify(c, by, note, when=None):
    """Explicit verification (a person checked the offer on the merchant/network). Never automatic."""
    if not (by or "").strip() or not (note or "").strip():
        raise ValueError("verify needs who verified and a note (what was checked)")
    c["verified_at"] = when or now_iso()
    c["verified_by"], c["verification_note"] = by.strip(), note.strip()
    c["verification_type"] = "manual"  # a person checked it (network-trusted imports use "network")
    if c.get("status") in ("draft", "unverified"):
        c["status"] = "active"
    c["updated_at"] = now_iso()
    return c


def publish(c, db, today=None):
    errs = validate_coupon(c, db, today, for_publish=True)
    if c.get("status") != "active":
        errs.append(f"status is {c.get('status')!r}, must be active")
    if errs:
        raise ValueError("cannot publish: " + "; ".join(errs))
    c["published"], c["updated_at"] = True, now_iso()
    return c


def tracking_hosts_for(c, db):
    brand = by_id(db, "brands", "slug").get(c.get("brand"), {})
    camp = by_id(db, "campaigns").get(c.get("campaign"), {})
    return brand.get("allowed_hosts", []) + camp.get("tracking_hosts", [])


def redirect_rules(db, today=None):
    """_redirects lines for /go/<coupon-id>. Only live coupons point to their stored, validated tracking URL;
    any other known coupon id lands on /coupons.html. Destinations come only from our data (no open redirect)."""
    today = today or dt.date.today()
    lines = []
    for c in db.get("coupons", []):
        if not ID_RE.match(c.get("id", "")):
            continue
        dest = "/coupons.html"
        if is_live(c, db, today):
            sch, host = host_of(c.get("tracking_url"))
            if sch == "https" and host_allowed(host, tracking_hosts_for(c, db)) and not is_amazon_host(host) \
                    and not re.search(r"\s", c["tracking_url"]):
                dest = c["tracking_url"]
        lines.append(f"/go/{c['id']} {dest} 302!")
    return lines
