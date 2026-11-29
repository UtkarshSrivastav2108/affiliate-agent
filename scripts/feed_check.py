#!/usr/bin/env python3
"""Pinterest RSS feed validation: local deals-site/feed.xml and the live URL.

Checks: valid RSS 2.0, item count, unique guids, links + images on the claimed domain, and (live)
HTTP 200 + XML content type for the feed and a sample of images. GETs only our own site.
Writes the result to data/state.json["feed"]. Usage: python3 scripts/feed_check.py [--no-live]
"""
import argparse
import datetime as dt
import sys
import urllib.parse
import urllib.error
import urllib.request
import xml.dom.minidom
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gs_common as gs  # noqa: E402

DOMAIN = "goingsocial-deals.netlify.app"
LIVE = f"https://{DOMAIN}/feed.xml"


def parse(xml_bytes):
    doc = xml.dom.minidom.parseString(xml_bytes)
    if doc.documentElement.tagName != "rss" or doc.documentElement.getAttribute("version") != "2.0":
        raise ValueError("not an RSS 2.0 document")
    items, problems, guids = [], [], set()
    for it in doc.getElementsByTagName("item"):
        g = lambda t: (it.getElementsByTagName(t)[0].firstChild.data if it.getElementsByTagName(t) and it.getElementsByTagName(t)[0].firstChild else "")
        enc = it.getElementsByTagName("enclosure")
        img = enc[0].getAttribute("url") if enc else ""
        link, guid = g("link"), g("guid")
        if urllib.parse.urlparse(link).netloc != DOMAIN:
            problems.append(f"link off-domain: {link}")
        if urllib.parse.urlparse(img).netloc != DOMAIN:
            problems.append(f"image off-domain/missing: {img}")
        if guid in guids:
            problems.append(f"duplicate guid {guid}")
        guids.add(guid)
        items.append({"title": g("title"), "link": link, "image": img})
    return items, problems


def fetch(url, opener=None, attempts=3, sleep=None):
    """GET with retries: a transient network error (e.g. 'connection reset' right after the Mac wakes)
    must not fail the job; a real HTTP error still surfaces after the last attempt."""
    import time as _time
    sleep = sleep or _time.sleep
    req = urllib.request.Request(url, headers={"User-Agent": "GoingSocial-feed-check/1.0"})
    for i in range(attempts):
        try:
            with (opener or urllib.request.urlopen)(req, timeout=30) as r:
                return r.status, r.headers.get("Content-Type", ""), r.read()
        except urllib.error.HTTPError:
            raise
        except (urllib.error.URLError, OSError):
            if i == attempts - 1:
                raise
            sleep(10 * (i + 1))


def main(argv=None, opener=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-live", action="store_true")
    a = ap.parse_args(argv)
    result = {"checked_at": dt.datetime.now().isoformat(timespec="seconds")}
    local = gs.ROOT / "deals-site" / "feed.xml"
    try:
        items, problems = parse(local.read_bytes())
        result["local"] = {"valid": not problems, "items": len(items), "problems": problems[:10]}
    except Exception as e:
        result["local"] = {"valid": False, "error": str(e)[:200]}
    if not a.no_live:
        try:
            status, ctype, body = fetch(LIVE, opener)
            items, problems = parse(body)
            img_ok = 0
            for it in items[:3]:
                s, ct, _ = fetch(it["image"], opener)
                img_ok += int(s == 200 and ct.startswith("image/"))
            result["live"] = {"url": LIVE, "status": status, "content_type": ctype, "valid": not problems and "xml" in ctype,
                              "items": len(items), "sample_images_ok": f"{img_ok}/{min(3, len(items))}", "problems": problems[:10]}
        except Exception as e:
            result["live"] = {"url": LIVE, "valid": False, "error": str(e)[:200]}
    state = gs.load_json(gs.DATA / "state.json", {})
    state["feed"] = result
    gs.save_json(gs.DATA / "state.json", state)
    print(result)
    return 0 if result["local"].get("valid") and result.get("live", {"valid": True}).get("valid") else 1


if __name__ == "__main__":
    sys.exit(main())
