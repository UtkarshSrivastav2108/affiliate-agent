#!/usr/bin/env python3
"""Hindi-first product-visual video pipeline: one command, end to end.

  python3 scripts/video_pipeline.py run [--dry-run] [--no-upload] [--cap N]   # scheduled entry (morning.yml)
  python3 scripts/video_pipeline.py render --product-id ASIN [--platform youtube|instagram] [--lang hi|en]
  python3 scripts/video_pipeline.py status                                    # Hindi summary of today

Run = choose language (data/automation.json video_language.hindi_share, rolling window of the last 10 videos)
-> rank products (valid affiliate link + live + visual available + audience relevance + clicks + no recent
duplicates) -> for each product: find a valid product visual (owner > brand > Openverse; never a text card),
build the deterministic script, voice it, render a 9:16 MP4 per platform, validate (format, duration, frame-0
product, audio audible, disclosure) -> status READY / BLOCKED_* / SKIPPED_* -> publish gate -> YouTube upload
(with retries) and the Instagram package (auto-published through meta_publish.py once ENABLE_META + token exist).
Stops after the daily cap (data/automation.json video_pipeline.daily_cap, default 1). Every skip is logged with its
reason in data/media/video-log.json; previews (MP4 + manifest JSON) go to data/media/previews/ (git-ignored).
Fully autonomous: there is no manual approval step anywhere; anything not READY is skipped with its reason.
"""
import argparse
import datetime as dt
import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gs_common as gs  # noqa: E402
import video_render as vr  # noqa: E402
import video_script as vs  # noqa: E402
import shorts_brain as sb  # noqa: E402
import remotion_render as rr  # noqa: E402

NAME = "video-pipeline"
LOG = vr.MEDIA / "video-log.json"
INSTAGRAM = vr.MEDIA / "instagram"
REPORTS = gs.ROOT / "reports" / "video"
HISTORY_SUFFIX = "|hv"            # data/history/youtube.json keys for product-visual videos
PUBLISHABLE = {vr.READY}
AUDIENCE = {"Shiva Paintings": 3, "Deity Paintings": 3, "Car Dashboard Idols": 3, "Devotional": 3, "Keychains": 2,
            "Home Decor": 2, "Gifts & Decor": 2, "Home & Kitchen": 1}
PLATFORMS = ("youtube", "instagram")
BRAIN = {"on": False}   # shorts_brain (hooks, frame check, learning): switched on by the CLI run (cloud), off in tests


def cfg(key, default=None):
    return (gs.automation("video_pipeline", {}) or {}).get(key, default)


HINDI_MIN, HINDI_DEFAULT = 0.90, 0.90  # owner (29 Nov, final): at least 90% Hindi, English max 2 per week


def hindi_share():
    try:
        s = float((gs.automation("video_language", {}) or {}).get("hindi_share", HINDI_DEFAULT))
    except (TypeError, ValueError):
        s = HINDI_DEFAULT
    return min(1.0, max(HINDI_MIN, s))


def english_week_cap():
    try:
        return max(0, int((gs.automation("video_language", {}) or {}).get("english_max_per_week", 2)))
    except (TypeError, ValueError):
        return 2


# ------------------------------------------------------------------ log

def load_log():
    d = gs.load_json(LOG, {})
    return d if isinstance(d, dict) and isinstance(d.get("events"), list) else {"events": []}


DRY = {"on": False}  # dry runs never write the log (it drives the language scheduler and 7-day skips)


def log_event(event, **info):
    if DRY["on"]:
        return
    d = load_log()
    d["_about"] = "Video pipeline events (generated, published, skipped + reason). Public-safe: no revenue data."
    d["events"].append({"at": vr.now(), "event": event, **info})
    d["events"] = d["events"][-3000:]
    gs.save_json(LOG, d)


# ------------------------------------------------------------------ language scheduler

def choose_language(events=None, share=None, window=None, now=None):
    """'en' only when (a) fewer than english_max_per_week English videos in the last 7 days and (b) one more English
    video keeps English within (1 - hindi_share) of the last `window` videos; otherwise 'hi' (the default)."""
    share = hindi_share() if share is None else share
    window = window or int((gs.automation("video_language", {}) or {}).get("window", 10) or 10)
    events = load_log()["events"] if events is None else events
    langs = [e for e in events if e.get("event") == "language"]
    week_ago = ((now or dt.datetime.now()) - dt.timedelta(days=7)).isoformat(timespec="seconds")
    if sum(1 for e in langs if e.get("language") == "en" and str(e.get("at", "")) >= week_ago) >= english_week_cap():
        return "hi"  # weekly English cap reached
    recent = [e.get("language") for e in langs][-window:]
    trial = (recent + ["en"])[-window:]
    return "en" if trial.count("en") / len(trial) <= (1 - share) + 1e-9 else "hi"


# ------------------------------------------------------------------ destination

def destination(p, platform, lang):
    """(site_url_with_utm, affiliate_url, problems). Site page must exist; affiliate link must carry our tag."""
    key = gs.product_key(p)
    problems = []
    if gs.product_page_file(key).exists():
        base = gs.product_page_url(key)
    else:
        page = gs.CATEGORY_PAGE.get(p.get("category"), "picks.html")
        page = page if gs.page_exists(page) else "picks.html"
        base = f"{gs.SITE_URL}/{page}"
        if not gs.page_exists(page):
            problems.append("no live page on our site for this product")
    campaign = f"{'hindi' if lang == 'hi' else 'english'}_video_{str(key).lower()}"
    url = f"{base}?utm_source={platform}&utm_medium=video&utm_campaign={campaign}"
    aff = gs.affiliate_link(p, platform)
    if not aff or not gs.is_our_link(aff, platform):
        problems.append("invalid affiliate URL (no tracking tag of ours)")
    elif p.get("store", "amazon") == "amazon":
        want = gs.tag_file().get(platform) or ""
        if not want:
            problems.append(f"no {platform} tracking ID in data/tracking-ids.json")
        elif f"tag={want}" not in aff and f"tag={gs.amazon_tag(platform)}" not in aff:
            problems.append(f"affiliate URL lacks the {platform} tracking ID")
    if not url.startswith(gs.SITE_URL):
        problems.append("destination is not our site")
    return url, aff, problems


def texts(p, platform, lang, lines, f, dest, aff, vis):
    """YouTube metadata / Instagram caption. Disclosure in both; Openverse attribution when used."""
    disc = vs.DISCLOSURE[lang]
    credit = ""
    if vis and not vis.get("exact"):
        credit = (f"{vs.SIMILAR['hi']} (similar product shown, not the exact item). " if lang == "hi" else
                  "Similar product shown, not the exact item. ") + (vis.get("attribution") or "")
    # Search-friendly metadata (YouTube reads title + first description lines + tags): Hindi product noun + what it is
    # for, the product's own listing title (English keywords people type), and where the link is. Links in a Shorts
    # description are NOT clickable (YouTube rule), so the first line always says where the clickable link is.
    profile = bool(gs.automation("youtube_profile_link_confirmed", False))
    noun_tag = re.sub(r"[^a-z0-9]", "", f["noun_en"].lower())
    cat_tag = re.sub(r"[^a-z0-9]", "", (p.get("category") or "").lower())
    listing = (p.get("title") or "").strip()[:120]
    # Shorts descriptions never have clickable links, so long tracking URLs are only clutter: show the profile-link
    # instruction and ONE short address a viewer can type. (The tracked links live on the site and in the manifest.)
    short_site = re.sub(r"^https?://", "", gs.SITE_URL).rstrip("/")
    if lang == "hi":
        why = f.get("why_hi") or f"{f['store_hi']} पर देखें"
        title = f"{f['noun_hi']} – {why} #shorts"
        if len(title) > 95:
            title = f"{f['noun_hi']} | {f['store_hi']} पर देखें #shorts"
        where = ("🔗 उत्पाद का लिंक: ऊपर चैनल के नाम पर टैप करें → प्रोफाइल में दिया लिंक खोलें।" if profile
                 else "🔗 उत्पाद के लिंक के लिए Telegram पर @goingsocial खोजें।")
        body = [where, f"या ब्राउज़र में लिखें: {short_site}", "🛍️ Formless Realm शॉप: wishlink.com/formless.realm",
                "#ad · affiliate link", "", lines[0]["text"], lines[1]["text"], "",
                f"उत्पाद: {listing}", "", credit,
                f"#ad #shorts #{noun_tag} #{cat_tag or 'deals'} #amazonfinds #hindi #goingsocialdeals"]
        tags = [f["noun_hi"], f["noun_en"], f["query"], p.get("category") or "", "amazon finds india", "hindi", "shorts",
                "going social deals"]
    else:
        title = f"{f['noun_en'].capitalize()} on {f['store_en']} #shorts"
        where = ("🔗 Clickable link: tap the channel name above, then the link on the profile." if profile
                 else "🔗 For the link, search @goingsocial on Telegram.")
        body = [where, f"Or type in your browser: {short_site}", "🛍️ Formless Realm shop: wishlink.com/formless.realm",
                "#ad · affiliate link", "", lines[0]["text"], lines[1]["text"], "",
                f"Product: {listing}", "", credit,
                f"#ad #shorts #{noun_tag} #{cat_tag or 'deals'} #amazonfinds #goingsocialdeals"]
        tags = [f["noun_en"], f["query"], p.get("category") or "", "amazon finds india", "shorts", "going social deals"]
    desc = "\n".join(x for x in body if x is not None).strip()
    caption = "\n".join(x for x in [lines[0]["text"], lines[-1]["text"], credit, "#ad #goingsocialdeals"] if x)
    tags = list(dict.fromkeys(t.strip()[:60] for t in tags if t and t.strip()))[:12]
    return {"title": title[:100], "description": desc[:4900], "tags": tags, "link": dest}, caption


# ------------------------------------------------------------------ generate one video

def manifest_path(mid):
    return vr.PREVIEWS / f"{mid}.json"


def save_manifest(m):
    vr.PREVIEWS.mkdir(parents=True, exist_ok=True)
    gs.save_json(manifest_path(m["id"]), m)
    return m


def generate(p, platform, lang, *, render=True, opener=None, search=None, engine=None, profile_confirmed=None, visual=None,
             hook=None, frame_check=None):
    """Render + validate one preview. Returns the manifest (status in vr.STATUSES; only READY publishes)."""
    key = gs.product_key(p)
    m = {"product": key, "title": p.get("title"), "category": p.get("category"), "platform": platform, "language": lang,
         "status": None, "reasons": [], "created_at": vr.now(), "render_version": vr.RENDER_VERSION}
    f = vs.facts(p)
    if not f:
        m.update(id=f"{key}-{platform}-{lang}-nofacts", status=vr.SKIPPED_FACTS, reasons=["insufficient product facts"])
        return m
    dest, aff, problems = destination(p, platform, lang)
    m.update(destination=dest, affiliate_url=aff)
    if problems:
        m.update(id=f"{key}-{platform}-{lang}-nopath", status=vr.B_PATH, reasons=problems)
        return save_manifest(m)
    if visual is None:
        vis, vprob = vr.pick_visual(p, f, opener, search or vr.openverse_search)
    else:
        vis, vprob = visual, []
    if not vis:
        if render:
            vr.record_visual(key, None, vr.B_VISUAL)
        m.update(id=f"{key}-{platform}-{lang}-novisual", status=vr.B_VISUAL,
                 reasons=["no image passed license + relevance + resolution checks"] + vprob[-4:])
        return save_manifest(m)
    similar = not vis["exact"]
    if similar and not cfg("allow_similar_visuals", True):
        # owner, 2 Dec 2026: "milta-julta photos bilkul ghatiya" - nobody buys from an unrelated stand-in photo
        m.update(id=f"{key}-{platform}-{lang}-similaroff", status=vr.B_VISUAL,
                 reasons=["similar photos are off (owner): only the real product's photo or the owner's own photo/clip"])
        return save_manifest(m)
    lines = vs.build(p, platform, lang, similar, profile_confirmed)
    if callable(hook):   # asked only now that a visual exists (no agent calls for products that get skipped)
        hook = hook(similar) if lang == "hi" and render else None
    hook = hook if lang == "hi" else None   # shorts_brain hook (viral pattern, fact-checked); None keeps the old line
    lines = sb.apply_hook(lines, hook)
    meta, caption = texts(p, platform, lang, lines, f, dest, aff, vis)
    seed = json.dumps([key, platform, lang, vis.get("sha256"), [l["text"] for l in lines], vr.RENDER_VERSION], ensure_ascii=False)
    mid = f"{key}-{platform}-{lang}-{hashlib.sha256(seed.encode()).hexdigest()[:10]}"
    m.update(id=mid, cta=lines[-1]["text"].rstrip("।."), script=lines, youtube_meta=meta, caption=caption, hook=hook,
             visual={k: v for k, v in vis.items() if k != "path"} | {"path": vis.get("path")}, similar=similar)
    if vis["source"] != "owner" and render:
        vr.record_visual(key, vis, vr.READY)
    if lang == "hi":
        why = vs.validate_hindi(lines)
        if why:
            m.update(status=vr.B_VIDEO, reasons=[f"script failed Hindi validation: {why}"])
            return save_manifest(m)
    if not render:
        m.update(status=vr.READY, reasons=["dry run: not rendered"], dry_run=True)
        return m
    (have, raqm) = vr.fonts_available()
    if not (have["deva"] and have["latin"] and raqm):
        m.update(status=vr.B_VIDEO, reasons=["Devanagari font or Pillow raqm text shaping not available"])
        return save_manifest(m)
    with tempfile.TemporaryDirectory() as td:
        try:
            voice, timings, eng = vr.synthesize(lines, lang, td, engine=engine)
            if timings[-1][1] + 0.9 > vr.MAX_SECS and hook:  # over 12 s: the short default hook instead, re-voiced once
                lines = vs.build(p, platform, lang, similar, profile_confirmed)
                hook = None
                meta, caption = texts(p, platform, lang, lines, f, dest, aff, vis)
                m.update(script=lines, hook=None, cta=lines[-1]["text"].rstrip("।."), youtube_meta=meta, caption=caption)
                voice, timings, eng = vr.synthesize(lines, lang, td, engine=eng)
        except Exception as e:  # noqa: BLE001  (TTS already retried twice per line) -> skip product
            m.update(status=vr.B_AUDIO, reasons=[f"voice failed after retries: {str(e)[:280]}"])
            log_event("generated", product=key, platform=platform, language=lang, id=mid, status=vr.B_AUDIO,
                      reasons=m["reasons"], visual_source=vis["source"], failure="voice")
            return save_manifest(m)
        m["voice"] = {k: eng.get(k) for k in ("engine", "name", "license", "commercial_ok")}
        voice_end = timings[-1][1]
        total = max(vr.MIN_SECS, round(voice_end + 0.9, 2))
        if total > vr.MAX_SECS:
            m.update(status=vr.B_VIDEO, reasons=[f"voice-over {voice_end:.1f}s is longer than {vr.MAX_SECS:.0f}s"])
            return save_manifest(m)
        bg, box = vr.layers(vis, td)
        vr.PREVIEWS.mkdir(parents=True, exist_ok=True)
        out = vr.PREVIEWS / f"{mid}.mp4"
        static, used = None, "ffmpeg"
        # Animated engine (owner's Content Agent, Remotion): photo stills only; any failure falls back to ffmpeg below
        if cfg("engine", "ffmpeg") == "remotion" and vis["kind"] != "clip" and not rr.available():
            gs.log(NAME, f"{key}: Remotion not installed (npm ci in video/remotion): ffmpeg renderer used")
        if cfg("engine", "ffmpeg") == "remotion" and vis["kind"] != "clip" and rr.available():
            ep = rr.episode(lines, timings, total, f, p, platform, lang, similar, n=int(mid[-2:], 16) % 4,
                            similar_label=vs.SIMILAR[lang], disclosure=vs.DISCLOSURE[lang])
            src = Path(td) / "src.png"
            vr.visual_frame(vis, td).save(src)
            card = rr.card_image(src, Path(td) / "card.png")
            ok_r, why_r = rr.render(ep, bg, card, voice, out)
            if ok_r:
                box = card   # frame 0 must show this whole-photo card in rr.CARD
                overlays, used = rr.overlays(lines, timings, total, lang, similar, vs.SIMILAR[lang], vs.DISCLOSURE[lang]), "remotion"
                gs.log(NAME, f"{key}: animated (Remotion) render ok for {platform}")
            else:
                gs.log(NAME, f"{key}: animated render failed, using ffmpeg: {why_r}")
        if used == "ffmpeg":
            static = Path(td) / "static.png"
            headline = f["noun_hi"] if lang == "hi" else f["noun_en"].capitalize()
            overlays = vr.static_overlay(static, headline, vs.SIMILAR[lang] if similar else None, vs.DISCLOSURE[lang])
            for o in overlays:
                o.update(start=0.0, end=total)
            subs = []
            for i, (ln, (s, _)) in enumerate(zip(lines, timings)):
                end = timings[i + 1][0] if i + 1 < len(timings) else total
                png = Path(td) / f"sub{i}.png"
                bbox, size = vr.subtitle_png(png, ln["text"])
                subs.append((png, s, end))
                overlays.append({"kind": "subtitle", "text": ln["text"], "bbox": bbox, "font_size": size, "start": s, "end": end})
            r = subprocess.run(vr.ffmpeg_cmd(vis, bg, box, static, subs, voice, out, total), capture_output=True, text=True)
            if r.returncode != 0 or not out.exists():
                m.update(status=vr.B_VIDEO, reasons=[f"ffmpeg failed: {(r.stderr or '')[-300:]}"])
                return save_manifest(m)
        m["engine"] = used
        info = vr.probe(out)
        vbad, vdet = vr.validate_video(out, info)
        frame_ok, diff = vr.first_frame_matches(out, box, td, box=rr.CARD if used == "remotion" else None)
        abad, adet = vr.validate_audio(out, info)
        dbad = vr.validate_disclosure(overlays, total, lang, caption, static)
        dbad = dbad or vr.validate_disclosure(overlays, total, lang, meta["description"])
    checks = {"video": {"ok": not vbad, "reason": vbad, **vdet}, "first_frame": {"ok": frame_ok, "diff": diff},
              "audio": {"ok": not abad and eng["commercial_ok"], "reason": abad, **adet},
              "disclosure": {"ok": not dbad, "reason": dbad}, "music": {"ok": True, "audio_sources": ["voice"]}}
    m.update(file=str(out), file_sha256=vr.sha256(out), seconds=total, overlays=overlays, checks=checks)
    reasons = []
    if vbad or not frame_ok:
        status = vr.B_VIDEO
        reasons.append(vbad or f"frame 0 does not show the product visual (diff {diff})")
    elif abad or not eng["commercial_ok"]:
        status = vr.B_AUDIO
        reasons.append(abad or f"voice '{eng['name']}' is not licensed for commercial use (local preview only)")
    elif dbad:
        status = vr.B_DISCLOSURE
        reasons.append(dbad)
    else:
        status = vr.READY
    if status == vr.READY and frame_check:   # Content Agent frame check: an AI looks at 6 frames before anything publishes
        try:
            fok, fdet = frame_check(out, lines, total, lang)
        except Exception as e:  # noqa: BLE001 - a broken check never blocks; only an explicit "not ok" does
            fok, fdet = None, f"frame check error: {str(e)[:120]}"
        checks["frames"] = {"ok": fok, "reason": fdet}
        if fok is False:
            status = vr.B_VIDEO
            reasons.append(f"frame check: {fdet}")
    m.update(status=status, reasons=reasons)
    log_event("generated", product=key, platform=platform, language=lang, id=mid, status=status, reasons=reasons,
              visual_source=vis["source"], mean_volume_db=adet.get("mean_volume_db"), seconds=total, engine=m.get("engine"),
              hook=(hook or {}).get("pattern"), frames=checks.get("frames", {}).get("ok"))
    return save_manifest(m)


# ------------------------------------------------------------------ publish gate

def gate(m, products, platform, history=None, events=None):
    """None when the video may be published on `platform`, else 'PUBLISH_BLOCKED: <reason>'. Only READY passes;
    there is no approval override. The YouTube profile-link flag only changes the CTA, never blocks."""
    st = m.get("status")

    def blocked(why):
        return f"PUBLISH_BLOCKED: {why}"
    if st != vr.READY:
        return blocked(f"status {st}: {'; '.join(m.get('reasons') or [])}")
    if m.get("platform") != platform:
        return blocked(f"rendered for {m.get('platform')}, not {platform}")
    live = next((p for p in products if gs.product_key(p) == m["product"]), None)
    ok, _ = gs.eligible_products([live] if live else [])
    if not live or not ok:
        return blocked("product not live/eligible any more")
    dest, aff, problems = destination(live, platform, m["language"])
    if problems:
        return blocked("; ".join(problems))
    vis = m.get("visual") or {}
    if vis.get("source") == "openverse" and (vis.get("license") not in vr.ALLOWED_LICENSES or not vis.get("confident")):
        return blocked("similar-product image license/relevance not validated")
    if vis.get("source") == "brand" and not vis.get("permission"):
        return blocked("brand image without permission")
    if vis.get("source") not in ("owner", "brand", "openverse"):
        return blocked("unknown visual source")
    c = m.get("checks") or {}
    for k in ("video", "first_frame", "audio", "disclosure"):
        if not (c.get(k) or {}).get("ok"):
            return blocked(f"{k} check failed")
    if m["language"] == "hi" and vs.validate_hindi(m.get("script") or []):
        return blocked("Hindi overlay/script invalid")
    if m.get("cta") != vs.cta_for(platform, m["language"]).rstrip("।."):
        return blocked("CTA does not match the platform rule")
    f = Path(m.get("file") or "")
    if not f.exists() or vr.sha256(f) != m.get("file_sha256"):
        return blocked("preview file missing or changed since validation")
    if platform == "youtube" and history is not None:
        if history.items.get(f"{m['product']}{HISTORY_SUFFIX}", {}).get("status") in DONE_STATES:
            return blocked("already published (duplicate)")
    if m["language"] == "en":
        lang_events = [e for e in (events if events is not None else load_log()["events"]) if e.get("event") == "language"]
        if lang_events and lang_events[-1].get("product") == m["product"] and lang_events[-1].get("language") == "en":
            lang_events = lang_events[:-1]  # this video's own scheduling entry
        if choose_language(lang_events) != "en":
            return blocked("English share above the configured limit")
    return None


DONE_STATES = {"published", "uploaded_unconfirmed", "locked_private"}


def with_retries(fn, attempts=3, base=2.0, sleep=time.sleep, retry_on=(urllib.error.URLError, TimeoutError, ConnectionError)):
    for i in range(attempts):
        try:
            return fn()
        except retry_on:
            if i == attempts - 1:
                raise
            sleep(base * (2 ** i))
        except RuntimeError as e:
            transient = any(code in str(e) for code in (" 500", " 502", " 503", " 504", " 429"))
            if not transient or i == attempts - 1:
                raise
            sleep(base * (2 ** i))


def publish_youtube(m, history, auth, uploader=None, sleep=time.sleep):
    """Upload (retrying transient errors) and record the result. Returns (status, url|reason)."""
    import auto_video_shorts as avs
    meta = m["youtube_meta"]
    why = avs.validate_meta(meta)
    if why:
        return "blocked", f"metadata: {why}"
    hkey = f"{m['product']}{HISTORY_SUFFIX}"
    try:
        if not auth:
            auth["token"] = avs.yt_access_token()
            auth["channel"] = avs.verify_channel(auth["token"])
        vid = with_retries(lambda: (uploader or avs.yt_upload)(Path(m["file"]), meta, token=auth["token"]), sleep=sleep)
    except Exception as e:  # noqa: BLE001
        history.record(hkey, status="failed", stage="upload", error=str(e)[:300], video=m["id"])
        return "failed", str(e)[:300]
    url = f"https://youtube.com/shorts/{vid}"
    want = gs.env("YT_PRIVACY", "private")
    st = avs.LAST_UPLOAD.get("status", {}) if avs.LAST_UPLOAD.get("id") == vid else {}
    actual = st.get("privacyStatus") or want
    status = "locked_private" if want == "public" and actual != "public" else "published"
    history.record(hkey, status=status, video_id=vid, url=url, privacy=actual, video=m["id"], language=m["language"],
                   title=meta["title"], channel=(auth.get("channel") or ["?"])[0])
    if status == "locked_private":
        gs.save_json(avs.BLOCK, {"at": vr.now(), "video_id": vid,
                                 "reason": f"YouTube kept {vid} {actual} although {want} was requested (API audit needed)"})
    return status, url


def instagram_package(m, today, history=None, publish=None):
    """data/media/instagram/<id>/ (video.mp4 + caption.txt + package.json). Published through meta_publish when
    ENABLE_META=1, META_PUBLISH=1 and the Meta token exist; otherwise generate-only."""
    d = INSTAGRAM / m["id"]
    d.mkdir(parents=True, exist_ok=True)
    shutil.copy2(m["file"], d / "video.mp4")
    (d / "caption.txt").write_text(m["caption"] + "\n")
    pkg = {"id": m["id"], "product": m["product"], "language": m["language"], "caption": m["caption"],
           "cta": m["cta"], "created_at": vr.now(), "visual_source": (m.get("visual") or {}).get("source")}
    gs.save_json(d / "package.json", pkg)
    import meta_publish as mp
    if not (mp.enabled() and mp.configured("instagram")[0] == gs.CONFIGURED):
        return "generated", str(d)
    media = gs.ROOT / "deals-site" / "media" / "reels"
    media.mkdir(parents=True, exist_ok=True)
    shutil.copy2(m["file"], media / f"{m['id']}.mp4")  # public after the next deploy; retried until live
    item = {"key": f"hv-{m['product']}", "video_url": f"{mp.media_base()}/reels/{m['id']}.mp4", "caption": m["caption"],
            "campaign": f"hindi_video_{m['product']}"}
    res = (publish or mp.publish_item)(item, "instagram", "reel", today, history or gs.History("meta"))
    return res.get("status"), res.get("url") or res.get("reason") or res.get("error")


def facebook_reel(m, key, today, publish=None):
    """The same Hindi video as a Facebook Page Reel (owner, 1 Dec 2026: Facebook is the main Tier 2/3 channel).
    Uploaded from the local file; only when ENABLE_META=1, META_PUBLISH=1 and the Page token exist."""
    import meta_publish as mp
    desc = "\n".join(x for x in [m["caption"].replace("#ad #goingsocialdeals", "").strip(), "",
                                 mp.amazon_lines([key], True), mp.telegram_line(True),
                                 f"🛍️ Formless Realm की शॉप: {mp.WISHLINK}", "", "#ad · affiliate link"] if x is not None)
    res = (publish or mp.publish_fb_reel)(f"hv-{key}", m["file"], desc.strip(), today)
    return res.get("status"), res.get("url") or res.get("reason") or res.get("error")


# ------------------------------------------------------------------ selection

def clicks_by_product():
    """Optional private per-product click/commission data (data/private/product-clicks.json {key: {clicks, commission}})."""
    d = gs.load_json(gs.private_path("product-clicks.json"), {})
    return d if isinstance(d, dict) else {}


SAME_KIND_DAYS = 7


def recent_kinds_published(hist, products, today):
    """Product kinds (English + Hindi noun) of the product videos published in the last SAME_KIND_DAYS days. The
    title's text before " – " / " | " is the Hindi noun, so products that left the catalogue still count."""
    by_key = {str(gs.product_key(p)): p for p in products}
    kinds = set()
    for k, v in hist.items():
        if not k.endswith(HISTORY_SUFFIX) or v.get("status") not in DONE_STATES:
            continue
        try:
            age = (today - dt.date.fromisoformat(str(v.get("at", ""))[:10])).days
        except ValueError:
            continue
        if not 0 <= age < SAME_KIND_DAYS:
            continue
        p = by_key.get(k[:-len(HISTORY_SUFFIX)])
        f = vs.facts(p) if p else None
        if f:
            kinds |= {str(f.get("noun_en") or "").lower(), str(f.get("noun_hi") or "")}
        title = str(v.get("title") or "")
        if title:
            kinds.add(re.split(r" – | \| ", title)[0].strip())
    kinds.discard("")
    return kinds


def select(products, events=None, today=None, history=None, can_upload=False):
    """(ranked eligible products, skipped[(key, reason)]). A product whose video was made but never reached YouTube
    (uploads were off, or the upload failed) is retried when this run can upload, instead of waiting 7 days."""
    today = today or dt.date.today()
    events = load_log()["events"] if events is None else events
    ok, rejected = gs.eligible_products(products)
    skipped = [(gs.product_key(p), why) for p, why in rejected]
    clicks = clicks_by_product()
    try:  # what worked yesterday (scripts/performance_learner.py)
        import performance_learner as pl
        learning = pl.load()
    except Exception:  # noqa: BLE001
        learning = {}
    boosts, weights = learning.get("product_boost") or {}, learning.get("category_weight") or {}
    hist = history.items if history else gs.History("youtube").items
    recent_kinds = recent_kinds_published(hist, products, today)
    recent_pub, recent_gen, recent_blocked, unpublished = set(), set(), set(), set()
    for e in events:
        try:
            age = (today - dt.date.fromisoformat(str(e.get("at", ""))[:10])).days
        except ValueError:
            continue
        if e.get("event") == "published" and age < 30:
            recent_pub.add(e.get("product"))
        if e.get("event") == "language" and age < 7:
            recent_gen.add(e.get("product"))
        if e.get("platform") == "youtube" and e.get("event") in ("prepared", "publish_blocked") and age < 7:
            unpublished.add(e.get("product"))
        if e.get("event") == "skipped" and e.get("status") == vr.B_VISUAL and age < 7:
            recent_blocked.add(e.get("product"))
    ranked = []
    for i, p in enumerate(ok):
        k = gs.product_key(p)
        owner = (vr.OWNER / str(k)).is_dir()
        if hist.get(f"{k}{HISTORY_SUFFIX}", {}).get("status") in DONE_STATES or k in recent_pub:
            skipped.append((k, "video already published recently"))
            continue
        if k in recent_gen and not (can_upload and k in unpublished):
            skipped.append((k, "video generated in the last 7 days"))
            continue
        if k in recent_blocked and not owner:
            skipped.append((k, "no valid visual found in the last 7 days; add owner photos to retry"))
            continue
        f = vs.facts(p)
        if not f:
            skipped.append((k, "insufficient product facts"))
            continue
        kind = {str(f.get("noun_en") or "").lower(), str(f.get("noun_hi") or "")} - {""}
        if not owner and kind & recent_kinds:
            # Two agarbatti Shorts in a row (30 Nov + 1 Dec) got the same title and script; YouTube shows repeats less.
            skipped.append((k, f"same kind of product ({f.get('noun_en')}) had a Short in the last {SAME_KIND_DAYS} days"))
            continue
        c = clicks.get(k) or {}
        score = (5 if owner else 0) + (2 if str(k) in gs.load_json(gs.DATA / "brand-images.json", {}) else 0) \
            + AUDIENCE.get(p.get("category"), 0) + min(float(c.get("clicks") or 0), 20) / 10 + (2 if c.get("commission") else 0) \
            + float(boosts.get(str(k), 0) or 0) + float(weights.get(gs.CATEGORY_PAGE.get(p.get("category"), ""), 0) or 0)
        ranked.append((-score, i, p))
    return [p for _, _, p in sorted(ranked, key=lambda x: (x[0], x[1]))], skipped


# ------------------------------------------------------------------ run

def published_today(history, today):
    return sum(1 for k, v in history.items.items() if k.endswith(HISTORY_SUFFIX) and v.get("status") in DONE_STATES
               and str(v.get("at", "")).startswith(str(today)))


def run(dry_run=False, upload=True, cap=None, max_attempts=None, today=None, opener=None, search=None, engine=None,
        uploader=None, ig_publish=None, sleep=time.sleep, products=None, fb_publish=None):
    today = today or dt.date.today()
    if not cfg("enabled", False):
        gs.log(NAME, "video pipeline disabled (data/automation.json video_pipeline.enabled); nothing done")
        return {"status": "disabled"}
    cap = cap if cap is not None else int(cfg("daily_cap", 1) or 1)
    max_attempts = max_attempts or int(cfg("max_products_per_run", 10) or 10)
    products = products if products is not None else gs.load_json(gs.DATA / "products.json", [])
    history = gs.History("youtube")
    done = published_today(history, today)
    if done >= cap:
        gs.log(NAME, f"daily cap reached ({done}/{cap}); nothing to do")
        return {"status": "cap", "published": done}
    DRY["on"] = bool(dry_run)
    try:
        return _run(dry_run, upload, cap, max_attempts, today, opener, search, engine, uploader, ig_publish, sleep, products, history, done,
                    fb_publish=fb_publish)
    finally:
        DRY["on"] = False


def _run(dry_run, upload, cap, max_attempts, today, opener, search, engine, uploader, ig_publish, sleep, products, history, done,
         fb_publish=None):
    lang = choose_language()
    can_upload = upload and not dry_run and gs.production_enabled("YOUTUBE_UPLOAD")
    import auto_video_shorts as avs
    if can_upload and avs.BLOCK.exists():
        gs.log(NAME, f"YouTube uploads blocked: {gs.load_json(avs.BLOCK, {}).get('reason', '')}")
        can_upload = False
    ranked, skipped = select(products, today=today, history=history, can_upload=can_upload)
    log_event("run", considered=len(products), eligible=len(ranked), language=lang, dry_run=dry_run, cap=cap)
    for k, why in skipped:
        log_event("skipped", product=k, reason=why, stage="selection")
    auth, results, made = {}, [], 0
    for p in ranked[:max_attempts]:
        if done + made >= cap:
            break
        key = gs.product_key(p)
        ms = {}
        hook, fcheck = None, None
        if BRAIN["on"] and not dry_run:
            fcheck = sb.frame_check
            cache = {}

            def hook(similar, p=p, key=key, cache=cache):   # one hook per product, shared by both platforms
                if "h" not in cache:
                    try:
                        cache["h"] = sb.hook_for(p, today, similar=similar)
                    except Exception as e:  # noqa: BLE001 - the old hook line is always a safe fallback
                        gs.log(NAME, f"{key}: hook agent failed: {str(e)[:160]}")
                        cache["h"] = None
                return cache["h"]
        for plat in PLATFORMS:
            m = generate(p, plat, lang, render=not dry_run, opener=opener, search=search, engine=engine, hook=hook,
                         frame_check=fcheck)
            ms[plat] = m
            if m["status"] not in PUBLISHABLE:
                break  # same visual/voice for both platforms: no point rendering the second
        bad = {pl: m for pl, m in ms.items() if gate(m, products, pl, history) and not m.get("dry_run")}
        if len(ms) < len(PLATFORMS) or bad:
            first = next(iter(bad.values()), None) or next(iter(ms.values()))
            why = gate(first, products, first["platform"], history) if bad else "not rendered for every platform"
            log_event("skipped", product=key, status=first["status"], reason=why, stage="gate")
            gs.log(NAME, f"{key}: skipped — {why}")
            results.append({"product": key, "status": first["status"], "reason": why})
            continue
        log_event("language", product=key, language=lang)
        if dry_run:
            gs.log(NAME, f"DRY RUN {key}: would render {lang} videos for {', '.join(PLATFORMS)}")
            results.append({"product": key, "status": "dry_run"})
            made += 1
            continue
        # all platforms validated before anything is published (no partial publishes of a broken asset)
        yt_status, yt_info = ("skipped", "upload disabled (dry run, --no-upload or YOUTUBE_UPLOAD!=1)")
        if can_upload:
            yt_status, yt_info = publish_youtube(ms["youtube"], history, auth, uploader=uploader, sleep=sleep)
            if yt_status in ("published", "locked_private") and ms["youtube"].get("hook"):
                sb.record_use(str(yt_info).rstrip("/").rsplit("/", 1)[-1], ms["youtube"]["hook"], key, today)
        ig_status, ig_info = instagram_package(ms["instagram"], today, publish=ig_publish)
        fb_status, fb_info = ("skipped", "upload disabled")
        if can_upload:
            try:
                fb_status, fb_info = facebook_reel(ms["instagram"], key, today, publish=fb_publish)
            except Exception as ex:  # noqa: BLE001 - Facebook must never stop the YouTube flow
                fb_status, fb_info = "failed", str(ex)[:200]
        for plat, st, info in (("youtube", yt_status, yt_info), ("instagram", ig_status, ig_info)):
            ev = "published" if st == "published" else "publish_blocked" if st in ("blocked", "failed") else "prepared"
            log_event(ev, product=key, platform=plat, language=lang, id=ms[plat]["id"], status=st, info=str(info)[:200])
        if fb_status == "published":
            log_event("published_facebook", product=key, platform="facebook", language=lang, status=fb_status, info=str(fb_info)[:200])
        gs.log(NAME, f"{key}: youtube {yt_status} ({yt_info}); instagram {ig_status} ({ig_info}); facebook {fb_status} ({fb_info})")
        results.append({"product": key, "language": lang, "youtube": yt_status, "instagram": ig_status, "facebook": fb_status,
                        "previews": [ms[pl]["file"] for pl in PLATFORMS]})
        made += 1
        if yt_status == "failed":
            break  # same failure would repeat; next run retries
    if not dry_run:
        write_report(today)
    return {"status": "ok", "language": lang, "results": results}


# ------------------------------------------------------------------ Hindi summary + dashboard data

REASON_HI = {"insufficient product facts": "उत्पाद की जानकारी कम", vr.SKIPPED_FACTS: "उत्पाद की जानकारी कम",
             vr.B_VISUAL: "सही इमेज नहीं मिली", vr.B_PATH: "लिंक/रास्ता सही नहीं", vr.B_AUDIO: "आवाज़ में समस्या",
             vr.B_DISCLOSURE: "#ad लेबल की समस्या", vr.B_VIDEO: "वीडियो जाँच फेल",
             "video already published recently": "हाल में प्रकाशित", "video generated in the last 7 days": "हाल में बना",
             "no valid visual found in the last 7 days; add owner photos to retry": "हाल में इमेज नहीं मिली"}
AUTH_RE = re.compile(r"\b(401|403)\b|invalid_grant|unauthori[sz]ed|token|NOT_CONFIGURED|missing YT_|credential", re.I)


def stats(today=None, days=1):
    """Monitoring numbers only (no approvals): processed, generated, published, skipped + reasons, failures."""
    today = today or dt.date.today()
    since = today - dt.timedelta(days=days - 1)
    ev = [e for e in load_log()["events"] if str(e.get("at", ""))[:10] >= since.isoformat()]
    runs = [e for e in ev if e["event"] == "run"]
    gen = [e for e in ev if e["event"] == "generated"]
    langs = [e for e in ev if e["event"] == "language"]
    pub = [e for e in ev if e["event"] == "published"]
    skips = [e for e in ev if e["event"] == "skipped"]
    pfail = [e for e in ev if e["event"] == "publish_blocked"]
    reasons = {}
    for e in skips:
        r = REASON_HI.get(e.get("status")) or REASON_HI.get(e.get("reason")) or str(e.get("reason"))[:60]
        reasons[r] = reasons.get(r, 0) + 1
    sources = {}
    for e in gen:
        if e.get("visual_source"):
            sources[e["visual_source"]] = sources.get(e["visual_source"], 0) + 1
    vols = [e.get("mean_volume_db") for e in gen if e.get("mean_volume_db") is not None]
    platform = {}
    for e in ev:
        if e["event"] in ("published", "publish_blocked", "prepared"):
            platform.setdefault(e.get("platform"), {}).setdefault(e.get("status"), 0)
            platform[e.get("platform")][e.get("status")] += 1
    clicks = clicks_by_product()
    return {"from": since.isoformat(), "to": today.isoformat(), "considered": sum(r.get("considered", 0) for r in runs),
            "processed": len({e.get("product") for e in gen} | {e.get("product") for e in skips if e.get("stage") == "gate"}),
            "videos": sum(1 for e in gen if e.get("status") == vr.READY),
            "hindi": sum(1 for e in langs if e.get("language") == "hi"), "english": sum(1 for e in langs if e.get("language") == "en"),
            "published": len(pub), "skipped": len(skips), "reasons": reasons, "sources": sources,
            "image_failures": sum(1 for e in skips if e.get("status") == vr.B_VISUAL),
            "voice_failures": sum(1 for e in gen if e.get("status") == vr.B_AUDIO),
            "publish_failures": len(pfail),
            "auth_problems": sorted({str(e.get("info", ""))[:100] for e in pfail if AUTH_RE.search(str(e.get("info", "")))}),
            "mean_volume": round(sum(vols) / len(vols), 1) if vols else None, "platform": platform,
            "clicks": sum(float((v or {}).get("clicks") or 0) for v in clicks.values()) if clicks else None,
            "commission": sum(float((v or {}).get("commission") or 0) for v in clicks.values()) if clicks else None}


SOURCE_HI = {"owner": "आपकी अपनी फोटो/वीडियो", "brand": "ब्रांड की अनुमति वाली इमेज", "openverse": "मिलती-जुलती इमेज (Openverse)"}


def summary_lines_hi(today=None, days=1):
    """Daily monitoring summary in Hindi (no actions needed from the owner)."""
    s = stats(today, days)
    src = ", ".join(f"{SOURCE_HI.get(k, k)}: {v}" for k, v in s["sources"].items()) or "—"
    rsn = "; ".join(f"{k}: {v}" for k, v in sorted(s["reasons"].items(), key=lambda x: -x[1])[:6]) or "—"
    plat = "; ".join(f"{k}: " + ", ".join(f"{a} {b}" for a, b in v.items()) for k, v in s["platform"].items()) or "—"
    money = (f"{s['clicks']:.0f} क्लिक, ₹{s['commission']:.0f} कमीशन" if s["clicks"] is not None else "डेटा अभी उपलब्ध नहीं")
    auth = "; ".join(s["auth_problems"]) or "कोई नहीं"
    return [f"## वीडियो रिपोर्ट ({s['to']})", "",
            f"- कुल उत्पाद खोजे गए: {s['considered']}", f"- प्रोसेस हुए उत्पाद: {s['processed']}", f"- वीडियो बने: {s['videos']}",
            f"- हिंदी वीडियो: {s['hindi']} · अंग्रेज़ी वीडियो: {s['english']} (कम से कम {int(hindi_share() * 100)}% हिंदी, "
            f"हफ़्ते में अधिकतम {english_week_cap()} अंग्रेज़ी)",
            f"- प्रकाशित: {s['published']}", f"- छोड़े गए: {s['skipped']} — कारण: {rsn}",
            f"- इमेज की समस्या: {s['image_failures']} · आवाज़ की समस्या: {s['voice_failures']} · प्रकाशन में विफल: {s['publish_failures']}",
            f"- बाहरी अनुमति (auth) की समस्या: {auth}", f"- इमेज स्रोत: {src}",
            f"- ऑडियो जाँच: औसत आवाज़ {s['mean_volume']} dB" if s["mean_volume"] is not None else "- ऑडियो जाँच: —",
            f"- प्लेटफ़ॉर्म स्थिति: {plat}", f"- क्लिक/कमीशन: {money}", ""]


def write_report(today=None):
    today = today or dt.date.today()
    REPORTS.mkdir(parents=True, exist_ok=True)
    out = REPORTS / f"{today}.md"
    out.write_text("\n".join(summary_lines_hi(today)))
    return out


# ------------------------------------------------------------------ CLI

def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--dry-run", action="store_true")
    r.add_argument("--no-upload", action="store_true")
    r.add_argument("--cap", type=int)
    g = sub.add_parser("render")
    g.add_argument("--product-id", required=True)
    g.add_argument("--platform", choices=PLATFORMS, default="instagram")
    g.add_argument("--lang", choices=("hi", "en"), default="hi")
    sub.add_parser("status")
    a = ap.parse_args(argv)
    if a.cmd == "run":
        BRAIN["on"] = bool((gs.automation("shorts_brain", {}) or {}).get("enabled", True))
        res = run(dry_run=a.dry_run, upload=not a.no_upload, cap=a.cap)
        print(json.dumps(res, ensure_ascii=False, indent=1))
        return 0
    if a.cmd == "render":
        products = gs.load_json(gs.DATA / "products.json", [])
        p = next((x for x in products if gs.product_key(x) == a.product_id), None)
        if not p:
            print(f"unknown product {a.product_id}")
            return 2
        m = generate(p, a.platform, a.lang)
        print(json.dumps({k: m.get(k) for k in ("id", "status", "reasons", "file", "voice", "checks")}, ensure_ascii=False, indent=1))
        return 0
    print("\n".join(summary_lines_hi()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
