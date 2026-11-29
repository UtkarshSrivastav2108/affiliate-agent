"""Cuelinks publisher API v3. Verified 29 Nov 2026 at https://developers.cuelinks.com/docs/reference:
  base https://developers.cuelinks.com/pub_api/v3, header "Authorization: Token <key>"
  GET /offers        params q, campaign_id, offer_type (coupon|deal), valid_on, sort, order, page, per_page (<=500)
                     fields id, title, description, terms, coupon_code, offer_type, campaign_id, campaign_name,
                     categories, tracking_url, status, start_date, end_date, percent_off, ...; meta.next_page
  GET /transactions  params start_date, end_date, updated_since, status (pending|validated|payable|invoice_raised|
                     paid|rejected), campaign_id, sub_id, page, per_page; fields id, campaign_id, campaign_name,
                     transaction_date, status, sale_amount, user_commission (strings, 2 dp, may be null), currency,
                     order_id, sub_id, updated_at
"""
import urllib.parse

from .base import Adapter, paginate

BASE = "https://developers.cuelinks.com/pub_api/v3"
STATUS = {"pending": "pending", "validated": "approved", "payable": "approved", "invoice_raised": "approved",
          "paid": "paid", "rejected": "reversed"}


def _paise(s):
    if s in (None, ""):
        return None
    import coupons_lib as cl
    return cl.to_paise(str(s))


class Cuelinks(Adapter):
    id, name, env_keys = "cuelinks", "Cuelinks", ("CUELINKS_API_KEY",)

    def _get(self, path, params):
        self.require()
        url = f"{BASE}{path}?{urllib.parse.urlencode({k: v for k, v in params.items() if v not in (None, '')})}"
        return self.http("GET", url, headers={"Authorization": f"Token {self.env('CUELINKS_API_KEY')}",
                                              "Accept": "application/json"})

    def get_offers(self):
        def fetch(page):
            d = self._get("/offers", {"page": page, "per_page": 200})
            return d.get("data", []) or [], bool((d.get("meta") or {}).get("next_page"))
        out = []
        for o in paginate(fetch):
            out.append({"external_id": str(o.get("id")), "title": o.get("title") or "", "description": o.get("description") or "",
                        "terms": o.get("terms") or "", "code": (o.get("coupon_code") or "").strip() or None,
                        "type": "code" if (o.get("coupon_code") or "").strip() else "deal",
                        "tracking_url": o.get("tracking_url"), "start_date": (o.get("start_date") or "")[:10] or None,
                        "expiry_date": (o.get("end_date") or "")[:10] or None,
                        "campaign_external_id": str(o.get("campaign_id") or ""), "campaign_name": o.get("campaign_name") or "",
                        "percent_off": o.get("percent_off"), "raw_status": o.get("status")})
        return out

    def get_conversions(self, start_date=None, end_date=None, updated_since=None):
        def fetch(page):
            d = self._get("/transactions", {"start_date": start_date, "end_date": end_date, "updated_since": updated_since,
                                            "page": page, "per_page": 500})
            return d.get("data", []) or [], bool((d.get("meta") or {}).get("next_page"))
        out = []
        for t in paginate(fetch):
            out.append({"network": "cuelinks", "transaction_id": str(t.get("id")), "order_id": t.get("order_id"),
                        "campaign_external_id": str(t.get("campaign_id") or ""), "campaign_name": t.get("campaign_name") or "",
                        "coupon_code": None, "sub_id": t.get("sub_id"), "order_value_paise": _paise(t.get("sale_amount")),
                        "commission_paise": _paise(t.get("user_commission")), "currency": t.get("currency") or "INR",
                        "status": STATUS.get(str(t.get("status") or "").lower(), "pending"),
                        "transaction_date": (t.get("transaction_date") or "")[:10] or None,
                        "validation_date": None, "source": "cuelinks-api"})
        return out
