"""Fetch public cloud pricing and save a normalized daily snapshot.

Writes data/snapshots/YYYY-MM-DD.json and data/latest.json.
Standard library only. Optional read-only tokens:
  DIGITALOCEAN_TOKEN, HETZNER_TOKEN (environment variables).
"""
from __future__ import annotations

import datetime as dt
import json
import os
import re
import statistics
import sys
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
UA = "price-tracker/1.0 (+static site; daily fetch)"
TIMEOUT = 30

# GPU models to sample on the Vast.ai marketplace (one query each).
VAST_MODELS = [
    "RTX 3090", "RTX 4090", "RTX 5090", "RTX A6000", "RTX 6000Ada", "L40S", "L40",
    "A100 PCIE", "A100 SXM4", "H100 PCIE", "H100 SXM", "H200", "B200", "RTX PRO 6000 S",
]
# Per-GPU VRAM (GB) used to infer GPU count when a plan only lists total VRAM.
GPU_VRAM = {"A16": 16, "A40": 48, "A100": 80, "H100": 80, "H200": 141, "L40S": 48,
            "B200": 192, "MI300X": 192, "MI325X": 256, "MI355X": 288}
EUR_USD_FALLBACK = 1.08  # only used if the ECB rate can't be fetched


def get_json(url: str, headers: dict | None = None):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json", **(headers or {})})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
        if r.status != 200:
            raise RuntimeError(f"HTTP {r.status} for {url}")
        return json.loads(r.read().decode("utf-8"))


def num(x, default=None):
    try:
        if x is None:
            return default
        return float(x)
    except (TypeError, ValueError):
        return default


def rec(**kw):
    base = dict(provider="", plan_id="", kind="vps", name="", vcpus=None, ram_gb=None, disk_gb=None,
                transfer_tb=None, monthly_usd=None, hourly_usd=None, gpu_model=None, gpu_count=0,
                gpu_vram_gb=None, regions=None, gpu_count_inferred=False)
    base.update(kw)
    for k in ("monthly_usd", "hourly_usd"):
        if base[k] is not None:
            base[k] = round(base[k], 4)
    return base


# ------------------------------------------------------------------ providers
def fetch_vultr():
    data = get_json("https://api.vultr.com/v2/plans?per_page=500")
    out = []
    for p in data.get("plans", []):
        monthly = num(p.get("monthly_cost"))
        if not monthly or monthly <= 0:
            continue
        gpu = (p.get("gpu_brand") or "none").lower() != "none"
        gtype = (p.get("gpu_type") or "").replace("NVIDIA_", "").replace("AMD_", "").replace("_", " ")
        gcount = int(num(p.get("gpu_count"), 0) or 0)
        vram_total = num(p.get("gpu_vram_gb"))
        inferred = False
        if gpu and not gtype:
            # e.g. vcg-a100-12c-120g-80vram: model in the id, total VRAM at the end
            parts = str(p["id"]).split("-")
            gtype = parts[1].upper() if len(parts) > 1 else ""
            per = GPU_VRAM.get(gtype)
            total = num(p.get("gpu_vram_gb"))
            if not total:
                m = re.search(r"(\d+)vram", str(p["id"]))
                total = float(m.group(1)) if m else None
            vram_total = total
            if not gcount and per and total:
                gcount = max(1, round(total / per))
                inferred = True
        out.append(rec(
            provider="Vultr", plan_id=str(p["id"]), kind="gpu" if gpu else "vps",
            name=str(p["id"]), vcpus=num(p.get("vcpu_count")), ram_gb=round(num(p.get("ram"), 0) / 1024, 2),
            disk_gb=num(p.get("disk")), transfer_tb=round(num(p.get("bandwidth"), 0) / 1024, 2),
            monthly_usd=monthly, hourly_usd=num(p.get("hourly_cost")),
            gpu_model=gtype or None, gpu_count=gcount,
            gpu_vram_gb=vram_total, regions=len(p.get("locations") or []), gpu_count_inferred=inferred,
        ))
    return out


def fetch_linode():
    data = get_json("https://api.linode.com/v4/linode/types")
    out = []
    for t in data.get("data", []):
        price = t.get("price") or {}
        hourly, monthly = num(price.get("hourly")), num(price.get("monthly"))
        if monthly is None and hourly is not None:
            monthly = hourly * 730
        if not monthly:
            continue
        gpu = int(t.get("gpus") or 0) > 0
        label = str(t.get("label") or t["id"])
        model = None
        if gpu:
            m = re.search(r"RTX\s?(?:PRO\s?)?\d{4}(?:\s?Ada)?", label, re.I)
            model = re.sub(r"RTX\s?", "RTX ", m.group(0)) if m else "GPU"
        out.append(rec(
            provider="Akamai (Linode)", plan_id=str(t["id"]), kind="gpu" if gpu else "vps", name=label,
            vcpus=num(t.get("vcpus")), ram_gb=round(num(t.get("memory"), 0) / 1024, 2),
            disk_gb=round(num(t.get("disk"), 0) / 1024, 1), transfer_tb=round(num(t.get("transfer"), 0) / 1000, 2),
            monthly_usd=monthly, hourly_usd=hourly, gpu_model=model, gpu_count=int(t.get("gpus") or 0),
        ))
    return out


def do_gpu_model(m):
    """'nvidia_rtx4000_ada' -> 'RTX 4000 ADA', 'nvidia_h100' -> 'H100'."""
    if not m:
        return None
    s = str(m).lower()
    for v in ("nvidia_", "amd_"):
        s = s.replace(v, "")
    s = re.sub(r"^rtx(\d)", r"rtx \1", s).replace("_", " ")
    return s.upper()


def fetch_digitalocean():
    token = os.environ.get("DIGITALOCEAN_TOKEN", "").strip()
    if not token:
        return None  # optional provider
    out = []
    url = "https://api.digitalocean.com/v2/sizes?per_page=200"
    pages = 0
    while url and pages < 20:
        pages += 1
        data = get_json(url, {"Authorization": f"Bearer {token}"})
        for s in data.get("sizes", []):
            if not s.get("available", True):
                continue
            gi = s.get("gpu_info") or {}
            gpu = bool(gi)
            regions = len(s.get("regions") or [])
            out.append(rec(
                provider="DigitalOcean", plan_id=str(s["slug"]), kind="gpu" if gpu else "vps",
                name=str(s["slug"]), vcpus=num(s.get("vcpus")),
                ram_gb=round(num(s.get("memory"), 0) / 1024, 2), disk_gb=num(s.get("disk")),
                transfer_tb=num(s.get("transfer")), monthly_usd=num(s.get("price_monthly")),
                hourly_usd=num(s.get("price_hourly")), gpu_model=do_gpu_model(gi.get("model")),
                gpu_count=int(num(gi.get("count"), 0) or 0),
                gpu_vram_gb=num((gi.get("vram") or {}).get("amount")),
                # "available" is already true here; an empty region list means "not listed", not sold out
                regions=regions or None,
            ))
        nxt = ((data.get("links") or {}).get("pages") or {}).get("next")
        # only follow pagination links back to the same API host
        url = nxt if isinstance(nxt, str) and nxt.startswith("https://api.digitalocean.com/") else None
    return out


def eur_usd():
    try:
        req = urllib.request.Request(
            "https://www.ecb.europa.eu/stats/eurofxref/eurofxref-daily.xml", headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            body = r.read().decode("utf-8")
        i = body.index("currency='USD' rate='") + len("currency='USD' rate='")
        return float(body[i:body.index("'", i)])
    except Exception:
        return EUR_USD_FALLBACK


def fetch_hetzner():
    token = os.environ.get("HETZNER_TOKEN", "").strip()
    if not token:
        return None
    rate = eur_usd()
    data = get_json("https://api.hetzner.cloud/v1/server_types?per_page=50", {"Authorization": f"Bearer {token}"})
    out = []
    for s in data.get("server_types", []):
        if s.get("deprecation"):
            continue
        prices = s.get("prices") or []
        monthly = [num((p.get("price_monthly") or {}).get("gross")) for p in prices]
        hourly = [num((p.get("price_hourly") or {}).get("gross")) for p in prices]
        monthly = [m for m in monthly if m]
        hourly = [h for h in hourly if h]
        if not monthly:
            continue
        out.append(rec(
            provider="Hetzner", plan_id=str(s["name"]), kind="vps", name=str(s["name"]).upper(),
            vcpus=num(s.get("cores")), ram_gb=num(s.get("memory")), disk_gb=num(s.get("disk")),
            monthly_usd=min(monthly) * rate, hourly_usd=(min(hourly) * rate) if hourly else None,
            regions=len(prices),
        ))
    return out


def fetch_vast():
    """Aggregate marketplace offers per GPU model. Individual hosts are never stored."""
    out = []
    for model in VAST_MODELS:
        q = {"rentable": {"eq": True}, "verified": {"eq": True}, "external": {"eq": False},
             "gpu_name": {"eq": model}, "type": "on-demand"}
        url = "https://console.vast.ai/api/v0/bundles/?" + urllib.parse.urlencode({"q": json.dumps(q)})
        try:
            offers = get_json(url).get("offers", [])
        except Exception as e:  # one model failing shouldn't sink the rest
            print(f"  vast {model}: {e}", file=sys.stderr)
            continue
        per_gpu = sorted(o["dph_total"] / o["num_gpus"] for o in offers
                         if num(o.get("dph_total")) and int(o.get("num_gpus") or 0) > 0)
        if len(per_gpu) < 3:
            continue
        vram = statistics.median(num(o.get("gpu_ram"), 0) for o in offers) / 1024
        out.append(rec(
            provider="Vast.ai (marketplace)", plan_id=f"vast-{model}", kind="gpu-market", name=model,
            gpu_model=model, gpu_count=1, gpu_vram_gb=round(vram), hourly_usd=statistics.median(per_gpu),
            monthly_usd=None, regions=len(per_gpu),
            extra={"min_hourly": round(per_gpu[0], 4), "p25_hourly": round(per_gpu[len(per_gpu) // 4], 4),
                   "offers": len(per_gpu), "capped": len(offers) >= 64},
        ))
    return out


PROVIDERS = {
    "Vultr": fetch_vultr,
    "Akamai (Linode)": fetch_linode,
    "DigitalOcean": fetch_digitalocean,
    "Hetzner": fetch_hetzner,
    "Vast.ai (marketplace)": fetch_vast,
}


def main():
    today = os.environ.get("SNAPSHOT_DATE") or dt.datetime.now(dt.timezone.utc).date().isoformat()
    plans, status = [], {}
    for name, fn in PROVIDERS.items():
        try:
            got = fn()
        except Exception as e:
            print(f"{name}: FAILED {e}", file=sys.stderr)
            status[name] = "error"
            continue
        if got is None:
            status[name] = "skipped (no token)"
            continue
        status[name] = f"ok ({len(got)})"
        plans.extend(got)
        print(f"{name}: {len(got)} plans")
    if not plans:
        print("No data fetched; refusing to write an empty snapshot.", file=sys.stderr)
        sys.exit(1)
    plans.sort(key=lambda p: (p["kind"], p["provider"], p["monthly_usd"] or 0, p["hourly_usd"] or 0))
    snap = {"date": today, "fetched_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
            "status": status, "plans": plans}
    (DATA / "snapshots").mkdir(parents=True, exist_ok=True)
    body = json.dumps(snap, separators=(",", ":"), sort_keys=True)
    (DATA / "snapshots" / f"{today}.json").write_text(body)
    (DATA / "latest.json").write_text(body)
    print(f"saved snapshot {today}: {len(plans)} plans")
    # exit non-zero if a keyless provider broke, so the workflow flags it (data is still saved)
    if any(status.get(p) == "error" for p in ("Vultr", "Akamai (Linode)", "Vast.ai (marketplace)")):
        sys.exit(2)


if __name__ == "__main__":
    main()
