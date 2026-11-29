"""Admitad publisher API. Endpoints verified 29 Nov 2026 in Admitad's official SDK
(github.com/admitad/admitad-python-api: admitad/constants.py, transport.py, items/coupons.py, items/statistics.py);
the public docs site (developers.mitgo.com) blocks automated reading:
  POST https://api.admitad.com/token/   Basic base64(client_id:client_secret), form grant_type=client_credentials,
                                        client_id, scope="coupons_for_website statistics"
  GET  https://api.admitad.com/coupons/website/{website_id}/   (scope coupons_for_website), limit/offset paging
  GET  https://api.admitad.com/statistics/actions/            (scope statistics), date_start/date_end, limit/offset
Response FIELD NAMES are not shown in the SDK; the mapping below reads the commonly documented names defensively
and keeps the raw record, so the first real sync must be reviewed (docs/coupons.md). Imported offers are never
published automatically.
"""
import base64
import datetime as dt

from .base import Adapter, NotConfigured

API = "https://api.admitad.com/"
STATUS = {"pending": "pending", "open": "pending", "approved": "approved", "approved_but_stalled": "approved",
          "declined": "reversed", "rejected": "reversed"}


def _paise(v):
    if v in (None, ""):
        return None
    import coupons_lib as cl
    return cl.to_paise(str(v))


def _date(v):
    if not v:
        return None
    s = str(v)[:10]
    try:
        dt.date.fromisoformat(s)
        return s
    except ValueError:
        return None


class Admitad(Adapter):
    id, name = "admitad", "Admitad"
    env_keys = ("ADMITAD_CLIENT_ID", "ADMITAD_CLIENT_SECRET", "ADMITAD_WEBSITE_ID")
    _token = None

    def token(self):
        self.require()
        if self._token:
            return self._token
        cid, sec = self.env("ADMITAD_CLIENT_ID"), self.env("ADMITAD_CLIENT_SECRET")
        basic = base64.b64encode(f"{cid}:{sec}".encode()).decode()
        d = self.http("POST", API + "token/", headers={"Authorization": f"Basic {basic}",
                                                       "Content-Type": "application/x-www-form-urlencoded"}, timeout=60,
                      body={"grant_type": "client_credentials", "client_id": cid, "scope": "coupons_for_website statistics advcampaigns_for_website"})
        if not d.get("access_token"):
            raise NotConfigured("Admitad: token request returned no access_token (check credentials and scopes)")
        self._token = d["access_token"]
        return self._token

    def _get_all(self, path, params, page_size=100, max_pages=50):
        out = []
        for i in range(max_pages):
            q = "&".join(f"{k}={v}" for k, v in {**params, "limit": page_size, "offset": i * page_size}.items() if v not in (None, ""))
            d = self.http("GET", f"{API}{path}?{q}", headers={"Authorization": f"Bearer {self.token()}"}, timeout=60)
            rows = d.get("results", []) or []
            out.extend(rows)
            total = ((d.get("_meta") or {}).get("count"))
            if not rows or len(rows) < page_size or (total is not None and len(out) >= int(total)):
                break
        return out

    def get_campaigns(self):
        """Programs joined on our ad space (GET advcampaigns/website/{id}/, scope advcampaigns_for_website)."""
        rows = self._get_all(f"advcampaigns/website/{self.env('ADMITAD_WEBSITE_ID')}/", {})
        out = []
        for r in rows:
            tr = {t.get("id"): bool(t.get("enabled")) for t in r.get("traffics") or []}
            out.append({"external_id": str(r.get("id")), "name": r.get("name") or "", "site_url": r.get("site_url") or "",
                        "connected": (r.get("connection_status") or r.get("status")) == "active",
                        "coupon_traffic": tr.get(23, False), "messenger_traffic": tr.get(24, False),
                        "categories": [c.get("name") or "" for c in r.get("categories") or []],
                        "regions": [x.get("region") for x in r.get("regions") or [] if x.get("region")],
                        "logo_url": r.get("image") or None})
        return out

    def get_offers(self):
        rows = self._get_all(f"coupons/website/{self.env('ADMITAD_WEBSITE_ID')}/", {})
        out = []
        for r in rows:
            camp = r.get("campaign") or {}
            code = (r.get("promocode") or "").strip()
            if code.upper() in ("NOT REQUIRED", "НЕ НУЖЕН", "-"):
                code = ""
            out.append({"external_id": str(r.get("id")), "title": r.get("name") or "", "description": r.get("description") or "",
                        "terms": "", "code": code or None, "type": "code" if code else "deal",
                        "tracking_url": r.get("goto_link"), "start_date": _date(r.get("date_start")),
                        "expiry_date": _date(r.get("date_end")), "campaign_external_id": str(camp.get("id") or ""),
                        "campaign_name": camp.get("name") or "", "percent_off": None, "raw_status": r.get("status"),
                        "regions": [x.get("region") if isinstance(x, dict) else x for x in r.get("regions") or []]})
        return out

    def get_conversions(self, start_date=None, end_date=None):
        fmt = lambda d: dt.date.fromisoformat(d).strftime("%d.%m.%Y") if d else None  # SDK sanitize_date format
        rows = self._get_all("statistics/actions/", {"date_start": fmt(start_date), "date_end": fmt(end_date),
                                                    "website": self.env("ADMITAD_WEBSITE_ID")}, page_size=500)
        out = []
        for r in rows:
            paid = str(r.get("paid", "")).lower() in ("1", "true")
            st = STATUS.get(str(r.get("status") or "").lower(), "pending")
            out.append({"network": "admitad", "transaction_id": str(r.get("action_id") or r.get("id")),
                        "order_id": r.get("order_id"), "campaign_external_id": str(r.get("advcampaign_id") or ""),
                        "campaign_name": r.get("advcampaign_name") or "", "coupon_code": r.get("promocode") or None,
                        "sub_id": r.get("subid"), "order_value_paise": _paise(r.get("cart")),
                        "commission_paise": _paise(r.get("payment")), "currency": r.get("currency") or "INR",
                        "status": "paid" if paid and st == "approved" else st,
                        "transaction_date": _date(r.get("action_date")), "validation_date": _date(r.get("closing_date")),
                        "source": "admitad-api"})
        return out
