"""Affiliate network adapters: get(network_id) -> Adapter. Add a network = add a module + register it here."""
from .admitad import Admitad
from .base import Adapter, NotConfigured
from .cuelinks import Cuelinks

ADAPTERS = {"admitad": Admitad, "cuelinks": Cuelinks}


def get(network_id, **kw):
    if network_id not in ADAPTERS:
        raise NotConfigured(f"no adapter for network {network_id!r}")
    return ADAPTERS[network_id](**kw)


__all__ = ["ADAPTERS", "Adapter", "NotConfigured", "get"]
