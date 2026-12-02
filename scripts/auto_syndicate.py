#!/usr/bin/env python3
"""Syndicate short summaries of new Going Social guides, linking back to the original.

Queue: data/syndication-queue.json (new guides are queued by daily_run's content step or with
--guide-path). History: data/history/syndication.json (idempotent per guide + platform).

Platforms
- Blogger: official Blogger API v3, POST /blogger/v3/blogs/{blogId}/posts with an OAuth 2.0 access
  token obtained from a refresh token. Env: BLOGGER_BLOG_ID, BLOGGER_CLIENT_ID, BLOGGER_CLIENT_SECRET,
  BLOGGER_REFRESH_TOKEN, BLOGGER_PUBLISH=1. Blogger's API has no canonical-URL field, so we do NOT
  claim a canonical tag; the post carries a visible "Originally published at" link instead.
- Medium: Medium's public API is no longer open to new integrations (as far as we can verify), so the
  adapter reports NOT_CONFIGURED unless MEDIUM_TOKEN and MEDIUM_USER_ID exist; items stay queued.
  (Medium's API historically accepted canonicalUrl; it is sent only if the adapter is configured.)

The summary is short (intro + quick-answer list + link), never a full copy of the guide.
Usage: python3 scripts/auto_syndicate.py [--dry-run] [--guide-path deals-site/guides/x.html]
"""
import argparse
import html
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gs_common as gs  # noqa: E402

NAME = "syndicate"
QUEUE = gs.DATA / "syndication-queue.json"


def summarize(guide_file):
    text = Path(guide_file).read_text(encoding="utf-8")
    title = html.unescape(re.search(r"<title>(.*?)</title>", text, re.S).group(1)).split("|")[0].strip()
    desc = re.search(r'<meta name="description" content="([^"]*)"', text)
    rel = Path(guide_file).resolve().relative_to((gs.ROOT / "deals-site").resolve()).as_posix()
    url = f"{gs.SITE_URL}/{rel}"
    body_rows = "".join(re.findall(r"<tbody>(.*?)</tbody>", text, re.S)) or text
    rows = re.findall(r"<tr>\s*<t[hd][^>]*>(.*?)</t[hd]>\s*<td[^>]*>(.*?)</td>", body_rows, re.S)  # product | best for
    items = [f"<li><strong>{re.sub('<[^>]+>', '', a).strip()}</strong>: {re.sub('<[^>]+>', '', b).strip()}</li>"
             for a, b in rows[:6]]
    hi = bool(re.search(r"[\u0900-\u097F]", title))  # Hindi guide -> Hindi labels (2 Dec 2026)
    main = re.search(r"<article\b.*?</article>|<main\b.*?</main>", text, re.S)
    main = main.group(0) if main else text
    strip = lambda x: html.unescape(re.sub(r"\s+", " ", re.sub("<[^>]+>", "", x))).strip()
    paras = [strip(x) for x in re.findall(r"<p[^>]*>(.*?)</p>", main, re.S)]
    intro = next((x for x in paras if len(x) > 80), "")[:420]
    t = {"picks": "झटपट चुनें:", "full": "पूरी गाइड (खरीदने के टिप्स और सवाल-जवाब)", "orig": "मूल लेख",
         "aff": "मूल पेज के लिंक affiliate links हैं (#ad)."} if hi else {
         "picks": "Quick picks:", "full": "Full guide with buying tips and FAQs", "orig": "Originally published at",
         "aff": "Links on the original page are affiliate links (#ad)."}
    body = (f"<p>{html.escape(html.unescape(desc.group(1))) if desc else ''}</p>"
            + (f"<p>{html.escape(intro)}</p>" if intro else "")
            + (f"<p>{t['picks']}</p><ul>{''.join(items)}</ul>" if items else "")
            + f'<p>{t["full"]}: <a href="{url}">{html.escape(title)}</a></p>'
            + f'<p><em>{t["orig"]} <a href="{url}">Going Social Deals</a>. {t["aff"]}</em></p>')
    return {"title": title, "url": url, "html": body, "hi": hi}


def oauth_token(prefix, opener=None):
    tok = gs.http_json("POST", "https://oauth2.googleapis.com/token",
                       headers={"Content-Type": "application/x-www-form-urlencoded"},
                       body={"client_id": gs.env(f"{prefix}_CLIENT_ID"), "client_secret": gs.env(f"{prefix}_CLIENT_SECRET"),
                             "refresh_token": gs.env(f"{prefix}_REFRESH_TOKEN"), "grant_type": "refresh_token"},
                       opener=opener)
    return tok["access_token"]


def post_blogger(s, opener=None):
    token = oauth_token("BLOGGER", opener)
    res = gs.http_json("POST", f"https://www.googleapis.com/blogger/v3/blogs/{gs.env('BLOGGER_BLOG_ID')}/posts/",
                       headers={"Authorization": f"Bearer {token}"},
                       body={"kind": "blogger#post", "title": s["title"], "content": s["html"]}, opener=opener)
    return res.get("url")


def post_medium(s, opener=None):
    res = gs.http_json("POST", f"https://api.medium.com/v1/users/{gs.env('MEDIUM_USER_ID')}/posts",
                       headers={"Authorization": f"Bearer {gs.env('MEDIUM_TOKEN')}"},
                       body={"title": s["title"], "contentFormat": "html", "content": s["html"],
                             "canonicalUrl": s["url"], "publishStatus": "public"}, opener=opener)
    return res.get("data", {}).get("url")


PLATFORMS = {
    "blogger": (("BLOGGER_BLOG_ID", "BLOGGER_CLIENT_ID", "BLOGGER_CLIENT_SECRET", "BLOGGER_REFRESH_TOKEN"), "BLOGGER_PUBLISH", post_blogger),
    "medium": (("MEDIUM_TOKEN", "MEDIUM_USER_ID"), "MEDIUM_PUBLISH", post_medium),
}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--guide-path")
    ap.add_argument("--max", type=int, default=1, help="guides published per run (default 1: one a day, never a burst)")
    a = ap.parse_args(argv)
    published = 0
    queue = gs.load_json(QUEUE, [])
    if a.guide_path and a.guide_path not in queue:
        queue.append(a.guide_path)
    history = gs.History("syndication")
    for g in list(queue):
        if published >= a.max:
            break
        if not (gs.ROOT / g).exists():
            gs.log(NAME, f"skip missing guide {g}")
            continue
        s = summarize(gs.ROOT / g)
        all_done = True
        for name, (keys, flag, fn) in PLATFORMS.items():
            key = f"{g}::{name}"
            if history.done(key):
                continue
            status, missing = gs.integration_status(*keys)
            if status != gs.CONFIGURED:
                gs.log(NAME, f"{name} {gs.NOT_CONFIGURED} (missing {', '.join(missing)}); {g} stays queued")
                all_done = False
                continue
            if a.dry_run or not gs.production_enabled(flag):
                gs.log(NAME, f"DRY RUN {name}: '{s['title']}' -> backlink {s['url']}")
                all_done = False
                continue
            try:
                url = fn(s)
                history.record(key, status="published", remote_url=url, source=s["url"])
                published += 1
                gs.log(NAME, f"{name}: published {url}")
            except Exception as e:
                history.record(key, status="failed", error=str(e)[:300])
                gs.log(NAME, f"{name}: failed {e}")
                all_done = False
        if all_done:
            queue.remove(g)
    if not a.dry_run:
        gs.save_json(QUEUE, queue)
    gs.log(NAME, f"done: {len(queue)} guide(s) still queued")
    return 0


if __name__ == "__main__":
    sys.exit(main())
