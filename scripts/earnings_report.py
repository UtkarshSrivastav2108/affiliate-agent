#!/usr/bin/env python3
"""Summarise data/earnings-log.csv: EPC and conversion by month, network and channel tag.

Fill the CSV by hand from each network's report (Amazon Associates: Reports → by tracking ID).
Keeps gross sales, pending, approved and paid commission separate: only "paid" is cash.
Usage: python3 scripts/earnings_report.py
"""
import csv
from collections import defaultdict
from pathlib import Path

_root = Path(__file__).resolve().parent.parent
_p = _root / "data" / "private" / "earnings-log.csv"
rows = list(csv.DictReader(open(_p if _p.exists() else _root / "data" / "earnings-log.csv")))
num = lambda r, k: float(r.get(k) or 0)
tot = defaultdict(lambda: defaultdict(float))
print(f"{'month':8} {'network':9} {'tag':18} {'clicks':>7} {'orders':>6} {'conv%':>6} {'pending':>8} {'approved':>8} {'paid':>7} {'EPC':>6}")
for r in rows:
    clicks, orders = num(r, "clicks"), num(r, "orders")
    earned = num(r, "commission_pending_inr") + num(r, "commission_approved_inr") + num(r, "commission_paid_inr")
    conv = (orders / clicks * 100) if clicks else 0
    epc = (earned / clicks) if clicks else 0
    print(f"{r['month']:8} {r['network']:9} {r['channel_tag'][:18]:18} {clicks:7.0f} {orders:6.0f} {conv:6.2f} "
          f"{num(r,'commission_pending_inr'):8.0f} {num(r,'commission_approved_inr'):8.0f} {num(r,'commission_paid_inr'):7.0f} {epc:6.2f}")
    for k in ("clicks", "orders", "commission_pending_inr", "commission_approved_inr", "commission_paid_inr"):
        tot[r["month"]][k] += num(r, k)
camp = defaultdict(lambda: defaultdict(float))
for r in rows:
    if (r.get("campaign") or "").strip():
        for k in ("clicks", "orders", "commission_pending_inr", "commission_approved_inr", "commission_paid_inr"):
            camp[r["campaign"].strip()][k] += num(r, k)
if camp:
    print("\nby campaign (only rows that carry a campaign, from real reports):")
    for c, t in sorted(camp.items()):
        earned = t["commission_pending_inr"] + t["commission_approved_inr"] + t["commission_paid_inr"]
        print(f"  {c}: clicks {t['clicks']:.0f}, orders {t['orders']:.0f}, conversion "
              f"{(t['orders'] / t['clicks'] * 100) if t['clicks'] else 0:.2f}%, EPC ₹{(earned / t['clicks']) if t['clicks'] else 0:.2f}")
print("\nmonth totals (paid = cash received):")
for m, t in sorted(tot.items()):
    print(f"  {m}: clicks {t['clicks']:.0f}, orders {t['orders']:.0f}, pending ₹{t['commission_pending_inr']:.0f}, "
          f"approved ₹{t['commission_approved_inr']:.0f}, paid ₹{t['commission_paid_inr']:.0f}")
