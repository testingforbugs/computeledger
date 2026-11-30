"""Detect price changes between daily snapshots."""
from __future__ import annotations

import json
from pathlib import Path

PRICE_EPS = 0.005        # ignore relative moves under 0.5% (rounding noise)
MARKET_MOVE = 0.10       # marketplace medians must move 10%+ to count
MARKET_MIN_OFFERS = 8    # ...and have enough offers on both days


def key(p):
    return (p["provider"], p["plan_id"])


def price_of(p):
    return p["monthly_usd"] if p.get("monthly_usd") else p.get("hourly_usd")


def diff(prev: dict, cur: dict) -> list[dict]:
    """Return change events between two snapshots."""
    ok_prev = {k for k, v in prev.get("status", {}).items() if v.startswith("ok")}
    ok_cur = {k for k, v in cur.get("status", {}).items() if v.startswith("ok")}
    both_ok = ok_prev & ok_cur
    a = {key(p): p for p in prev["plans"] if p["provider"] in both_ok}
    b = {key(p): p for p in cur["plans"] if p["provider"] in both_ok}
    events = []
    for k in sorted(b.keys() - a.keys()):
        p = b[k]
        events.append(dict(date=cur["date"], type="new", provider=p["provider"], plan_id=p["plan_id"],
                           name=p["name"], kind=p["kind"], new=price_of(p), unit=unit(p)))
    for k in sorted(a.keys() - b.keys()):
        p = a[k]
        events.append(dict(date=cur["date"], type="removed", provider=p["provider"], plan_id=p["plan_id"],
                           name=p["name"], kind=p["kind"], old=price_of(p), unit=unit(p)))
    for k in sorted(a.keys() & b.keys()):
        old, new = a[k], b[k]
        if old.get("regions") and new.get("regions") == 0:
            events.append(dict(date=cur["date"], type="soldout", provider=new["provider"], plan_id=new["plan_id"],
                               name=new["name"], kind=new["kind"], new=price_of(new), unit=unit(new)))
        elif old.get("regions") == 0 and new.get("regions"):
            events.append(dict(date=cur["date"], type="restocked", provider=new["provider"], plan_id=new["plan_id"],
                               name=new["name"], kind=new["kind"], new=price_of(new), unit=unit(new)))
        po, pn = price_of(old), price_of(new)
        if not po or not pn:
            continue
        rel = (pn - po) / po
        if new["kind"] == "gpu-market":
            enough = min(old.get("extra", {}).get("offers", 0), new.get("extra", {}).get("offers", 0)) >= MARKET_MIN_OFFERS
            if not enough or abs(rel) < MARKET_MOVE:
                continue
        elif abs(rel) < PRICE_EPS:
            continue
        events.append(dict(date=cur["date"], type="price", provider=new["provider"], plan_id=new["plan_id"],
                           name=new["name"], kind=new["kind"], old=po, new=pn, pct=round(rel * 100, 1),
                           unit=unit(new)))
    return events


def unit(p):
    return "mo" if p.get("monthly_usd") else "hr"


def load_snapshots(folder: Path) -> list[dict]:
    snaps = []
    for f in sorted(folder.glob("*.json")):
        try:
            snaps.append(json.loads(f.read_text()))
        except json.JSONDecodeError:
            continue
    return snaps


def all_changes(snaps: list[dict]) -> list[dict]:
    out = []
    for prev, cur in zip(snaps, snaps[1:]):
        out.extend(diff(prev, cur))
    return out
