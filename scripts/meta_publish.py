#!/usr/bin/env python3
"""Instagram + Facebook Page publishing through Meta's official Graph API (no browser automation).

Instagram (Content Publishing API, Facebook-Login flavour): create a container on /<IG_USER_ID>/media
(image_url | video_url + media_type=REELS | media_type=STORIES (business accounts only) | CAROUSEL with
children), poll the container's status_code until FINISHED, then POST /<IG_USER_ID>/media_publish.
Facebook Page: POST /<PAGE_ID>/photos (url=…) or /<PAGE_ID>/videos (file_url=…) with the Page token;
optional targeting.geo_locations (hard visibility limit on Page posts — it does not guarantee reach).
Media must sit at a PUBLIC HTTPS URL: `prepare-media` writes JPEG/MP4 copies to data/meta/media/; the
owner's pipeline copies them to deals-site/media/ before deploy, and they are then served from
<SITE_URL>/media/<file>. Instagram accepts JPEG images only (our pins are PNG -> converted).

Switches (default OFF): ENABLE_META=1 and META_PUBLISH=1. Credentials (.env, never printed):
META_PAGE_ID, META_IG_USER_ID, META_LONG_LIVED_TOKEN (a Page access token derived from a long-lived user
token — scripts/meta_oauth_setup.py). Optional: META_GRAPH_VERSION (default v26.0), META_DAILY_CAP_IG /
META_DAILY_CAP_FB (default 2 each), META_COOLDOWN_DAYS (default 14), META_MEDIA_BASE_URL.
History data/history/meta.json (dedupe + cooldown), insights data/meta/insights-<date>.json.

Usage:
  python3 scripts/meta_publish.py status
  python3 scripts/meta_publish.py prepare-media [--date D]
  python3 scripts/meta_publish.py publish [--date D] [--source pins] [--dry-run]   # pins = photo pins only (owner rule)
  python3 scripts/meta_publish.py insights [--date D]
  python3 scripts/meta_publish.py report [--date D]       # regional per-cluster report
"""
import argparse
import datetime as dt
import json
import shutil
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gs_common as gs  # noqa: E402

NAME = "meta"
API = "https://graph.facebook.com"
def media_dir():
    return gs.DATA / "meta" / "media"


# Graph API throttling error codes (app/user/page/IG business use-case limits).
RATE_CODES = {4, 17, 32, 613, 80001, 80002, 80005, 80006, 80008}


class MetaError(Exception):
    def __init__(self, message, code=None, rate_limited=False):
        super().__init__(message)
        self.code, self.rate_limited = code, rate_limited


def ver():
    return gs.env("META_GRAPH_VERSION", "v26.0")


def token():
    return gs.env("META_LONG_LIVED_TOKEN")


def scrub(text):
    t = token()
    return text.replace(t, "***") if t else text


def call(method, path, params=None, opener=None):
    """Graph API call. Token goes in the POST body / query, never in logs or errors."""
    params = dict(params or {})
    params["access_token"] = token()
    url = f"{API}/{ver()}/{path}"
    try:
        if method == "GET":
            return gs.http_json("GET", url + "?" + urllib.parse.urlencode(params), opener=opener, retries=2)
        return gs.http_json("POST", url, headers={"Content-Type": "application/x-www-form-urlencoded"},
                            body=params, opener=opener, retries=2)
    except gs.HttpError as e:
        try:
            err = json.loads(e.body).get("error", {})
        except (ValueError, AttributeError):
            err = {}
        code = err.get("code")
        msg = scrub(f"Graph {e.status} code={code}: {err.get('message') or e.body[:200]}")
        raise MetaError(msg, code=code, rate_limited=code in RATE_CODES or e.status == 429) from None


def public_ok(url, opener=None):
    """The media URL must be publicly reachable before Meta can fetch it."""
    try:
        req = urllib.request.Request(url, method="HEAD", headers={"User-Agent": "Mozilla/5.0"})
        with (opener or urllib.request.urlopen)(req, timeout=20) as r:
            return 200 <= r.status < 300
    except Exception:
        return False


# ------------------------------------------------------------------ Instagram

def ig_container(ig_id, *, image_url=None, video_url=None, media_type=None, caption=None,
                 is_carousel_item=False, children=None, opener=None):
    p = {}
    if image_url:
        p["image_url"] = image_url
    if video_url:
        p["video_url"] = video_url
    if media_type:
        p["media_type"] = media_type
    if caption:
        p["caption"] = caption[:2200]
    if is_carousel_item:
        p["is_carousel_item"] = "true"
    if children:
        p["children"] = ",".join(children)
    return call("POST", f"{ig_id}/media", p, opener)["id"]


def ig_wait(container_id, timeout=300, interval=10, opener=None, sleep=time.sleep):
    waited = 0
    while True:
        status = call("GET", container_id, {"fields": "status_code,status"}, opener).get("status_code")
        if status in ("FINISHED", "PUBLISHED"):
            return status
        if status in ("ERROR", "EXPIRED"):
            raise MetaError(f"container {container_id} {status}")
        if waited >= timeout:
            raise MetaError(f"container {container_id} still {status} after {timeout}s")
        sleep(interval)
        waited += interval


def ig_publish(ig_id, creation_id, opener=None):
    return call("POST", f"{ig_id}/media_publish", {"creation_id": creation_id}, opener)["id"]


def ig_quota(ig_id, opener=None):
    d = call("GET", f"{ig_id}/content_publishing_limit", {"fields": "quota_usage,config"}, opener)
    row = (d.get("data") or [{}])[0]
    return row.get("quota_usage", 0), (row.get("config") or {}).get("quota_total")


def ig_permalink(media_id, opener=None):
    try:
        return call("GET", media_id, {"fields": "permalink"}, opener).get("permalink")
    except MetaError:
        return None


def publish_ig(item, kind, opener=None, sleep=time.sleep):
    ig = gs.env("META_IG_USER_ID")
    cap = item.get("caption", "")
    if kind == "reel":
        cid = ig_container(ig, video_url=item["video_url"], media_type="REELS", caption=cap, opener=opener)
    elif kind == "story":
        media = {"video_url": item["video_url"]} if item.get("video_url") else {"image_url": item["image_url"]}
        cid = ig_container(ig, media_type="STORIES", opener=opener, **media)
    elif kind == "carousel":
        kids = [ig_container(ig, image_url=u, is_carousel_item=True, opener=opener) for u in item["image_urls"][:10]]
        for k in kids:
            ig_wait(k, opener=opener, sleep=sleep)
        cid = ig_container(ig, media_type="CAROUSEL", children=kids, caption=cap, opener=opener)
    else:  # image
        cid = ig_container(ig, image_url=item["image_url"], caption=cap, opener=opener)
    ig_wait(cid, opener=opener, sleep=sleep)
    mid = ig_publish(ig, cid, opener)
    return mid, ig_permalink(mid, opener)


# ------------------------------------------------------------------ Facebook Page

def publish_fb(item, kind, opener=None):
    page = gs.env("META_PAGE_ID")
    extra = {}
    if item.get("geo"):  # optional hard visibility limit (Page posts only)
        extra["targeting"] = json.dumps({"geo_locations": item["geo"]})
    if kind in ("reel", "video") and item.get("video_url"):
        r = call("POST", f"{page}/videos", {"file_url": item["video_url"], "description": item.get("caption", ""), **extra}, opener)
    else:
        r = call("POST", f"{page}/photos", {"url": item["image_url"], "caption": item.get("caption", ""), **extra}, opener)
    pid = r.get("post_id") or r.get("id")
    return pid, f"https://www.facebook.com/{pid}" if pid else None


# ------------------------------------------------------------------ gating + history

def configured(platform):
    keys = ["META_LONG_LIVED_TOKEN", "META_PAGE_ID"] + (["META_IG_USER_ID"] if platform == "instagram" else [])
    return gs.integration_status(*keys)


def enabled():
    return gs.production_enabled("ENABLE_META") and gs.production_enabled("META_PUBLISH")


def today_count(history, platform, day):
    return sum(1 for k, v in history.items.items()
               if k.startswith(platform + ":") and v.get("status") == "published" and str(v.get("at", "")).startswith(str(day)))


def in_cooldown(history, hkey, day):
    v = history.items.get(hkey)
    if not v or v.get("status") != "published":
        return False
    days = int(gs.env("META_COOLDOWN_DAYS", "14") or 14)
    try:
        return (day - dt.date.fromisoformat(str(v["at"])[:10])).days < days
    except (KeyError, ValueError):
        return True


def publish_item(item, platform, kind, day, history, opener=None, sleep=time.sleep, check_url=public_ok):
    """One post. Returns a result dict and records it. Never raises for expected failures."""
    hkey = f"{platform}:{kind}:{item['key']}"
    if not enabled():
        return {"status": "disabled", "reason": "ENABLE_META/META_PUBLISH not 1"}
    status, missing = configured(platform)
    if status != gs.CONFIGURED:
        return {"status": gs.NOT_CONFIGURED, "reason": f"missing {', '.join(missing)}"}
    if in_cooldown(history, hkey, day):
        return {"status": "skipped", "reason": "already published within cooldown"}
    cap = int(gs.env("META_DAILY_CAP_IG" if platform == "instagram" else "META_DAILY_CAP_FB", "2") or 2)
    if today_count(history, platform, day) >= cap:
        return {"status": "skipped", "reason": f"daily cap {cap} reached"}
    urls = [u for u in [item.get("video_url"), item.get("image_url")] + list(item.get("image_urls") or []) if u]
    bad = [u for u in urls if not check_url(u, opener)]
    if not urls or bad:
        res = {"status": "failed", "stage": "media", "error": f"media not public yet: {bad or 'none'}"}
        history.record(hkey, **res)
        return res
    try:
        if platform == "instagram":
            used, total = ig_quota(gs.env("META_IG_USER_ID"), opener)
            if total and used >= total - 2:
                return {"status": "skipped", "reason": f"IG publishing quota {used}/{total}"}
            pid, link = publish_ig(item, kind, opener, sleep)
        else:
            pid, link = publish_fb(item, kind, opener)
    except MetaError as e:
        res = {"status": "rate_limited" if e.rate_limited else "failed", "stage": "api", "error": str(e)[:300]}
        history.record(hkey, **res)
        return res
    res = {"status": "published", "id": pid, "url": link, "campaign": item.get("campaign")}
    history.record(hkey, **res)
    return res


# ------------------------------------------------------------------ media + items

def media_base():
    return gs.env("META_MEDIA_BASE_URL", gs.SITE_URL + "/media").rstrip("/")


def prepare_media(day):
    """JPEG copies of our pins + MP4 copies of rendered Shorts for the day's bundles/calendar, in data/meta/media."""
    media_dir().mkdir(parents=True, exist_ok=True)
    made = []
    for f in sorted((gs.DATA / "content" / str(day)).glob("*.json")):
        b = gs.load_json(f, {})
        if not isinstance(b, dict) or not b.get("key"):
            continue
        pin = gs.ROOT / "deals-site" / (b.get("images", {}).get("pin") or "").lstrip("/")
        if pin.is_file():
            out = media_dir() / f"{b['key']}.jpg"
            if not out.exists():
                try:
                    from PIL import Image
                    Image.open(pin).convert("RGB").save(out, "JPEG", quality=90)
                    made.append(out.name)
                except Exception as e:
                    gs.log(NAME, f"{b['key']}: jpeg conversion failed: {e}")
        vid = b.get("video", {}).get("file")
        if vid and (gs.ROOT / vid).is_file():
            out = media_dir() / Path(vid).name
            if not out.exists():
                shutil.copy2(gs.ROOT / vid, out)
                made.append(out.name)
    return made


def items_from_bundles(day):
    out = []
    for f in sorted((gs.DATA / "content" / str(day)).glob("*.json")):
        b = gs.load_json(f, {})
        if not isinstance(b, dict) or not b.get("key") or not (b.get("checks") or {}).get("ok", True):
            continue
        vid = b.get("video", {}).get("file")
        out.append({"key": b["key"], "campaign": b.get("campaign"), "kind": "reel" if vid else "image",
                    "caption": b["instagram"]["reel_caption"], "fb_caption": b["facebook"]["caption"],
                    "video_url": f"{media_base()}/{Path(vid).name}" if vid else None,
                    "image_url": f"{media_base()}/{b['key']}.jpg"})
    return out


def items_from_calendar(day, lang="hinglish"):
    cal = gs.load_json(gs.DATA / "regional" / f"calendar-{day}.json", {})
    out = []
    ig_cats = instagram_categories()
    cat_of = {gs.product_key(p): p.get("category") for p in gs.load_json(gs.DATA / "products.json", [])}
    for e in cal.get("entries", []):
        caps = e.get("captions", {}).get(lang) or e.get("captions", {}).get("en") or {}
        keys = e.get("products", [])
        if not keys:
            continue
        vid = e.get("media", {}).get("video")
        out.append({"key": f"{e['slot']}-{keys[0]}", "campaign": e.get("utm_campaign"), "kind": e["format"],
                    "ig_ok": ig_cats is None or all(cat_of.get(k) in ig_cats for k in keys),
                    "caption": caps.get("instagram", ""), "fb_caption": caps.get("facebook", ""),
                    "video_url": f"{media_base()}/{Path(vid).name}" if vid else None,
                    "image_url": f"{media_base()}/{keys[0]}.jpg",
                    "image_urls": [f"{media_base()}/{k}.jpg" for k in keys] if e["format"] == "carousel" else None})
    return out


def items_from_pins(day, site=None):
    """Facebook Page photo posts from the Pinterest pin plan: released pins with a real, checked, openly licensed
    photo (owner rule: never a text-only card), newest first. Image = the pin JPEG already served by the site."""
    import guide_photos
    import pin_plan
    site = site or (gs.ROOT / "deals-site")
    photos = guide_photos.load()
    out = []
    for t in sorted(pin_plan.targets(site=site), key=lambda t: t["release"], reverse=True):
        if t["release"] > day or not guide_photos.photo(t["key"], photos):
            continue
        pins = sorted((site / "pins" / "g").glob(f"{t['key']}-*.jpg"))
        pins = [f for f in pins if len(f.name) == len(t["key"]) + 13]
        if not pins:
            continue
        hi = t["lang"] == "hi"
        link = f"{gs.SITE_URL}{t['path']}?utm_source=facebook&utm_medium=social&utm_campaign=fb-{t['key']}"
        more = "पूरी जानकारी यहाँ:" if hi else "Full guide:"
        shop = "Formless Realm की शॉप:" if hi else "Formless Realm shop:"
        cap = (f"{t['image_title']}\n\n{t['desc']}\n\n{more} {link}\n{shop} https://wishlink.com/formless.realm\n\n#ad · affiliate link\n"
               f"{guide_photos.credit(guide_photos.photo(t['key'], photos))}, cropped, text added")
        out.append({"key": f"pin-{t['key']}", "campaign": f"fb-{t['key']}", "kind": "image", "ig_ok": False,
                    "caption": cap, "fb_caption": cap, "video_url": None,
                    "image_url": f"{gs.SITE_URL}/pins/g/{pins[-1].name}"})
    return out


def instagram_categories():
    """Product categories allowed on the connected Instagram account (data/meta/accounts.json), or None = all.
    The IG account is @formless.realm_ (devotional art audience), so only devotional/decor/gift products go there;
    the Facebook Page gets everything."""
    cfg = gs.load_json(gs.DATA / "meta" / "accounts.json", {})  # resolved per call (tests patch gs.DATA)
    cats = (cfg.get("instagram") or {}).get("allowed_categories")
    return set(cats) if cats else None


def publish_day(day, source="pins", dry_run=False, opener=None):
    if source != "pins":   # owner rule (1 Dec 2026): calendar/bundle posts use product text cards -> never published
        gs.log(NAME, f"source {source!r} refused: its images are text-only cards (owner rule: real images only); use pins")
        return []
    items = items_from_pins(day)
    history = gs.History("meta")
    results = []
    for it in items:
        for platform in ("instagram", "facebook"):
            kind = it["kind"]
            if platform == "facebook" and kind == "story":
                continue  # FB Page stories are not part of this adapter
            if platform == "instagram" and not it.get("ig_ok", True):
                results.append({"platform": platform, "kind": kind, "key": it["key"], "status": "skipped",
                                "reason": "category not allowed on the Instagram account (data/meta/accounts.json)"})
                continue
            item = dict(it, caption=it["caption"] if platform == "instagram" else it["fb_caption"])
            if dry_run:
                results.append({"platform": platform, "kind": kind, "key": it["key"], "status": "dry-run"})
                continue
            r = publish_item(item, platform, "image" if (platform == "facebook" and kind == "carousel") else kind,
                             day, history, opener=opener)
            results.append({"platform": platform, "kind": kind, "key": it["key"], **r})
            if r.get("status") == "rate_limited":
                gs.log(NAME, "rate limited by Meta; stopping this run")
                return results
    return results


# ------------------------------------------------------------------ insights + regional report

def fetch_insights(day, opener=None):
    hist = gs.History("meta").items
    out = {}
    for k, v in hist.items():
        if v.get("status") != "published" or not v.get("id"):
            continue
        try:
            if k.startswith("instagram:"):
                d = call("GET", f"{v['id']}/insights", {"metric": "reach,views,likes,comments,shares,saved,total_interactions"}, opener)
                out[k] = {m["name"]: (m.get("values") or [{}])[0].get("value") for m in d.get("data", [])}
            else:
                d = call("GET", v["id"], {"fields": "shares,reactions.summary(true),comments.summary(true)"}, opener)
                out[k] = {"shares": (d.get("shares") or {}).get("count", 0),
                          "reactions": ((d.get("reactions") or {}).get("summary") or {}).get("total_count"),
                          "comments": ((d.get("comments") or {}).get("summary") or {}).get("total_count")}
        except MetaError as e:
            out[k] = {"unavailable": str(e)[:160]}
    gs.save_json(gs.DATA / "meta" / f"insights-{day}.json", out)
    return out


def umami_clicks_by_campaign(opener=None):
    """Clicks per utm_campaign from Umami (best effort). None = unavailable."""
    key, site = gs.env("UMAMI_API_KEY"), gs.env("ANALYTICS_UMAMI_WEBSITE_ID") or gs.env("UMAMI_WEBSITE_ID")
    if not key or not site:
        return None
    end = int(time.time() * 1000)
    url = (f"https://api.umami.is/v1/websites/{site}/metrics?type=query&startAt={end - 30 * 86400000}&endAt={end}")
    try:
        rows = gs.http_json("GET", url, headers={"x-umami-api-key": key, "Accept": "application/json"}, opener=opener, retries=1)
    except gs.HttpError:
        return None
    out = {}
    for r in rows if isinstance(rows, list) else []:
        q = urllib.parse.parse_qs(str(r.get("x", "")).lstrip("?"))
        c = (q.get("utm_campaign") or [None])[0]
        if c:
            out[c] = out.get(c, 0) + int(r.get("y", 0))
    return out


def regional_report(day, opener=None):
    cal = gs.load_json(gs.DATA / "regional" / f"calendar-{day}.json", {})
    insights = gs.load_json(gs.DATA / "meta" / f"insights-{day}.json", {})
    hist = gs.History("meta").items
    clicks = umami_clicks_by_campaign(opener)
    lines = [f"# Regional Meta report {day}", "",
             "City/cluster comes only from our UTM campaign labels; nothing is inferred about visitors.",
             "Commission per cluster is not attributable unless each cluster has its own Amazon tracking ID.", "",
             "| Slot | Cluster | Category | Format | Status | Reach | Views | Clicks (UTM) |", "|---|---|---|---|---|---|---|---|"]
    for e in cal.get("entries", []):
        keys = e.get("products") or ["-"]
        hk = f"instagram:{e['format']}:{e['slot']}-{keys[0]}"
        h = hist.get(hk, {})
        ins = insights.get(hk, {})
        c = "unavailable" if clicks is None else clicks.get(e.get("utm_campaign"), 0)
        lines.append(f"| {e['slot']} | {e['cluster']} | {e['category']} | {e['format']} | {h.get('status', 'not published')} "
                     f"| {ins.get('reach', 'unavailable')} | {ins.get('views', 'unavailable')} | {c} |")
    earn = gs.earnings_log_path()
    lines += ["", f"Commissions (actual, all channels): see {earn.relative_to(gs.ROOT)}" if earn.exists() else "", ""]
    out = gs.DATA / "regional" / f"report-{day}.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(lines) + "\n")
    return out


# ------------------------------------------------------------------ CLI

def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["status", "prepare-media", "publish", "insights", "report"])
    ap.add_argument("--date")
    ap.add_argument("--source", choices=["pins", "calendar", "bundles"], default="pins")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args(argv)
    day = dt.date.fromisoformat(a.date) if a.date else dt.date.today()
    if a.cmd == "status":
        for platform in ("instagram", "facebook"):
            s, missing = configured(platform)
            print(f"{platform}: {s}" + (f" (missing {', '.join(missing)})" if missing else ""))
        print(f"publishing switch: {'ON' if enabled() else 'OFF (ENABLE_META=1 and META_PUBLISH=1 needed)'}")
        return 0
    if a.cmd == "prepare-media":
        made = prepare_media(day)
        gs.log(NAME, f"prepared {len(made)} media files in data/meta/media (copy to deals-site/media before deploy)")
        return 0
    if a.cmd == "publish":
        with gs.FileLock("meta"):
            res = publish_day(day, a.source, a.dry_run)
        summary = {}
        for r in res:
            summary[r["status"]] = summary.get(r["status"], 0) + 1
        gs.log(NAME, f"publish {day} ({a.source}): {summary or 'nothing to publish'}")
        return 0
    if a.cmd == "insights":
        if configured("instagram")[0] != gs.CONFIGURED:
            gs.log(NAME, "insights: NOT_CONFIGURED")
            return 0
        fetch_insights(day)
        return 0
    out = regional_report(day)
    gs.log(NAME, f"regional report -> {out.relative_to(gs.ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
