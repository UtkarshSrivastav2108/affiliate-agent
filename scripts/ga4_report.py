#!/usr/bin/env python3
"""GA4 Data API (read-only) for the weekly scorecard and the admin dashboard.

API: POST https://analyticsdata.googleapis.com/v1beta/properties/{property}:runReport  (Google Analytics Data API
v1beta; body {dateRanges, dimensions, metrics, dimensionFilter, limit}; response rows[].dimensionValues/metricValues).
Auth: OAuth refresh token GA4_REFRESH_TOKEN (scope analytics.readonly) for the same Desktop client as Search Console
(YT_CLIENT_ID/YT_CLIENT_SECRET or GA4_CLIENT_ID/GA4_CLIENT_SECRET). Property: GA4_PROPERTY_ID or data/analytics.json.
Setup once: python3 scripts/ga4_oauth_setup.py. When not connected, every function raises NotConnected with the
exact fix; callers show "GA4 not connected" — never invented numbers.

Note: GA4 only records visitors who accepted analytics in the consent bar, so counts are a lower bound.
"""
import datetime as dt
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gs_common as gs  # noqa: E402

API = "https://analyticsdata.googleapis.com/v1beta/properties/{pid}:runReport"
SCOPE = "https://www.googleapis.com/auth/analytics.readonly"
# GA4 names since 29 Nov 2026 (track.js maps the site's events) + the earlier names, so old data still counts.
OUTBOUND_EVENTS = ("affiliate_click", "affiliate_outbound_clicked")
OUR_EVENTS = OUTBOUND_EVENTS + ("coupon_get_deal", "coupon_copy", "product_card_clicked", "select_item", "view_item",
                                "view_category", "view_deal", "search", "ig_landing_view", "ig_category_click")
CHANNELS = ("Google organic", "Instagram", "Telegram", "Pinterest", "YouTube", "Reddit", "Quora", "Direct", "Other referral", "Other")


class NotConnected(RuntimeError):
    pass


def property_id(env=gs.env):
    pid = (env("GA4_PROPERTY_ID") or "").strip()
    if not pid:
        try:
            pid = str(json.loads((gs.DATA / "analytics.json").read_text()).get("ga4_property_id") or "")
        except (OSError, ValueError):
            pid = ""
    return pid


def access_token(http=gs.http_json, env=gs.env):
    cid = env("GA4_CLIENT_ID") or env("YT_CLIENT_ID")
    sec = env("GA4_CLIENT_SECRET") or env("YT_CLIENT_SECRET")
    rt = env("GA4_REFRESH_TOKEN")
    if not (cid and sec and rt):
        raise NotConnected("GA4 not connected: enable 'Google Analytics Data API' in the Google Cloud project, then run "
                           "python3 scripts/ga4_oauth_setup.py and bash scripts/cutover.sh secrets")
    tok = http("POST", "https://oauth2.googleapis.com/token", headers={"Content-Type": "application/x-www-form-urlencoded"},
               body={"client_id": cid, "client_secret": sec, "refresh_token": rt, "grant_type": "refresh_token"})
    if not tok.get("access_token"):
        raise NotConnected("GA4 token refresh failed: run python3 scripts/ga4_oauth_setup.py again")
    return tok["access_token"]


def run_report(token, start, end, dimensions, metrics, http=gs.http_json, env=gs.env, dimension_filter=None, limit=1000):
    pid = property_id(env)
    if not pid:
        raise NotConnected("GA4 property ID missing (GA4_PROPERTY_ID or data/analytics.json)")
    body = {"dateRanges": [{"startDate": str(start), "endDate": str(end)}],
            "dimensions": [{"name": d} for d in dimensions], "metrics": [{"name": m} for m in metrics], "limit": limit}
    if dimension_filter:
        body["dimensionFilter"] = dimension_filter
    d = http("POST", API.format(pid=pid), headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
             body=json.dumps(body).encode(), timeout=60)
    out = []
    for r in d.get("rows", []) or []:
        dims = [x.get("value", "") for x in r.get("dimensionValues", [])]
        mets = [x.get("value", "0") for x in r.get("metricValues", [])]
        row = dict(zip(dimensions, dims))
        for m, v in zip(metrics, mets):
            try:
                row[m] = int(float(v))
            except ValueError:
                row[m] = 0
        out.append(row)
    return out


def channel_of(source, medium, group=""):
    """Our channel names from GA4 session source/medium (utm tags we use: instagram, telegram, pinterest...)."""
    s, m, g = (source or "").lower(), (medium or "").lower(), (group or "").lower()
    for key, name in (("instagram", "Instagram"), ("t.me", "Telegram"), ("telegram", "Telegram"), ("pinterest", "Pinterest"),
                      ("youtube", "YouTube"), ("reddit", "Reddit"), ("quora", "Quora")):
        if key in s:
            return name
    if m == "organic" or g == "organic search":
        return "Google organic" if "google" in s or g == "organic search" else "Other"
    if s in ("(direct)", "direct") or g == "direct":
        return "Direct"
    if m == "referral" or g == "referral":
        return "Other referral"
    return "Other"


def week_data(start, end, http=gs.http_json, env=gs.env):
    """Everything the scorecard needs for one date range. Raises NotConnected."""
    tok = access_token(http, env)
    rr = lambda dims, mets, f=None: run_report(tok, start, end, dims, mets, http=http, env=env, dimension_filter=f)
    sessions = rr(["sessionSource", "sessionMedium", "sessionDefaultChannelGroup"], ["sessions", "activeUsers", "screenPageViews"])
    landing = rr(["landingPage"], ["sessions"])
    pages = rr(["pagePath"], ["screenPageViews"])
    ev_filter = {"filter": {"fieldName": "eventName", "inListFilter": {"values": list(OUR_EVENTS)}}}
    events = rr(["eventName", "pagePath", "sessionSource", "sessionMedium"], ["eventCount"], ev_filter)
    campaigns = rr(["sessionCampaignName", "sessionSource"], ["sessions"])
    by_ch = {c: {"sessions": 0, "users": 0, "views": 0, "outbound": 0, "deal_clicks": 0} for c in CHANNELS}
    for r in sessions:
        c = channel_of(r["sessionSource"], r["sessionMedium"], r["sessionDefaultChannelGroup"])
        by_ch[c]["sessions"] += r["sessions"]
        by_ch[c]["users"] += r["activeUsers"]
        by_ch[c]["views"] += r["screenPageViews"]
    page_ev = {}
    for r in events:
        c = channel_of(r["sessionSource"], r["sessionMedium"])
        if r["eventName"] in OUTBOUND_EVENTS:
            by_ch[c]["outbound"] += r["eventCount"]
        if r["eventName"] == "coupon_get_deal":
            by_ch[c]["deal_clicks"] += r["eventCount"]
        pe = page_ev.setdefault(r["pagePath"], {})
        pe[r["eventName"]] = pe.get(r["eventName"], 0) + r["eventCount"]
    return {"start": str(start), "end": str(end), "channels": by_ch,
            "landing": sorted(landing, key=lambda x: -x["sessions"])[:25],
            "pages": sorted(pages, key=lambda x: -x["screenPageViews"])[:50],
            "page_events": page_ev, "campaigns": sorted(campaigns, key=lambda x: -x["sessions"])[:20],
            "totals": {k: sum(v[k] for v in by_ch.values()) for k in ("sessions", "users", "views", "outbound", "deal_clicks")}}


def last_two_weeks(today=None):
    """Last completed 7 days (ending yesterday) and the 7 days before."""
    today = today or dt.date.today()
    end = today - dt.timedelta(days=1)
    start = end - dt.timedelta(days=6)
    return (start, end), (start - dt.timedelta(days=7), start - dt.timedelta(days=1))


if __name__ == "__main__":
    (s, e), _ = last_two_weeks()
    try:
        d = week_data(s, e)
        print(json.dumps(d["totals"]), "channels:", {k: v["sessions"] for k, v in d["channels"].items() if v["sessions"]})
    except NotConnected as ex:
        print(ex)
