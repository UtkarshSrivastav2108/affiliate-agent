"""Affiliate network adapter interface (docs/coupons.md). One adapter per network; secrets only from env.

Adapters return normalized dicts; they never publish anything. Offers become coupons with status "unverified" and
published=False (verification is an explicit admin action). Conversions go to data/private/ (never committed).
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import gs_common as gs  # noqa: E402


class NotConfigured(RuntimeError):
    """Credentials missing, or the capability is not available/verified for this network (use CSV import)."""


class Adapter:
    id = ""
    name = ""
    env_keys = ()

    def __init__(self, http=None, env=None):
        self.http = http or gs.http_json
        self.env = env or gs.env

    def configured(self):
        return all(self.env(k) for k in self.env_keys)

    def require(self):
        if not self.configured():
            raise NotConfigured(f"{self.name}: missing {', '.join(k for k in self.env_keys if not self.env(k))}")

    # normalized offer: {external_id, title, description, terms, code, type (code|deal), tracking_url,
    #                    start_date, expiry_date, campaign_external_id, campaign_name, percent_off, raw_status}
    def get_offers(self):
        raise NotConfigured(f"{self.name}: offer import not available")

    def get_campaigns(self):
        raise NotConfigured(f"{self.name}: campaign import not available")

    # normalized conversion: {network, transaction_id, order_id, campaign_external_id, campaign_name, coupon_code,
    #   sub_id, order_value_paise, commission_paise, currency, status (pending|approved|reversed|paid),
    #   transaction_date, validation_date, source}
    def get_conversions(self, start_date=None, end_date=None):
        raise NotConfigured(f"{self.name}: conversion import not available")

    def tracking_url(self, offer):
        """The network's own tracking link from its API/dashboard. Never constructed by hand."""
        url = offer.get("tracking_url")
        if not url:
            raise NotConfigured(f"{self.name}: no tracking URL supplied by the network for this offer")
        return url


def paginate(fetch, max_pages=50):
    """fetch(page) -> (items, has_next). Stops on empty page or after max_pages (rate-limit friendly)."""
    out = []
    for page in range(1, max_pages + 1):
        items, has_next = fetch(page)
        out.extend(items)
        if not items or not has_next:
            break
    return out
