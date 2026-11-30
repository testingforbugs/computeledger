"""Build the static site into public/ from data/ snapshots."""
from __future__ import annotations

import datetime as dt
import html
import json
import os
import shutil
import urllib.parse
from collections import defaultdict
from pathlib import Path

from changes import all_changes, load_snapshots, price_of

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
OUT = ROOT / "public"
CFG = json.loads((ROOT / "config.json").read_text())
SITE = CFG["site_name"]
# The deploy workflow passes the real site URL; config.json is the fallback for local builds.
BASE = (os.environ.get("SITE_BASE_URL") or CFG["base_url"]).rstrip("/")
PREFIX = urllib.parse.urlparse(BASE).path.rstrip("/")  # e.g. "/repo" on a GitHub Pages project site


def rebase(page: str) -> str:
    """Point root-relative links at the site's sub-path when it isn't served from the domain root."""
    if not PREFIX:
        return page
    return page.replace(' href="/', f' href="{PREFIX}/').replace(' src="/', f' src="{PREFIX}/')

TIERS = [(1, 1), (1, 2), (2, 4), (4, 8), (8, 16), (16, 32)]


def esc(x) -> str:
    return html.escape("" if x is None else str(x), quote=True)


def money(v, unit=None, digits=None) -> str:
    if v is None:
        return "–"
    if digits is None:
        digits = 2 if v < 100 else 0
    s = f"${v:,.{digits}f}"
    return f"{s}/{unit}" if unit else s


def num(v, suffix="") -> str:
    if v is None:
        return "–"
    v = float(v)
    s = f"{v:,.0f}" if v >= 10 or v == int(v) else f"{v:g}"
    return s + suffix


def plink(provider: str, text: str | None = None, cls: str = "") -> str:
    """Link to a provider: affiliate link when configured, else the public pricing page."""
    p = CFG["providers"].get(provider, {})
    aff = (p.get("affiliate_url") or "").strip()
    url = aff or p.get("pricing_url") or "#"
    rel = "sponsored noopener" if aff else "noopener"
    c = f' class="{cls}"' if cls else ""
    return f'<a{c} href="{esc(url)}" rel="{rel}" target="_blank">{esc(text or provider)}</a>'


def layout(path: str, title: str, desc: str, body: str, updated: str) -> str:
    full_title = f"{title} · {SITE}" if title != SITE else f"{SITE}: {CFG['tagline']}"
    nav = "".join(
        f'<a href="/{href}"{" aria-current=page" if href == path else ""}>{esc(t)}</a>'
        for href, t in (("", "VPS"), ("gpu.html", "GPU"), ("changes.html", "Price changes"),
                        ("reports/", "Weekly reports"), ("about.html", "About")))
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; object-src 'none'; base-uri 'self'; form-action 'none'">
<meta name="referrer" content="strict-origin-when-cross-origin">
<title>{esc(full_title)}</title>
<meta name="description" content="{esc(desc)}">
<link rel="canonical" href="{esc(BASE + '/' + path)}">
<meta property="og:title" content="{esc(full_title)}">
<meta property="og:description" content="{esc(desc)}">
<meta property="og:type" content="website">
<meta property="og:url" content="{esc(BASE + '/' + path)}">
<meta property="og:site_name" content="{esc(SITE)}">
<meta property="og:image" content="{esc(BASE + '/og-image.png')}">
<meta property="og:image:width" content="1200">
<meta property="og:image:height" content="630">
<meta property="og:image:alt" content="{esc(SITE)}: VPS and GPU cloud prices, checked every day">
<meta name="twitter:card" content="summary_large_image">
<meta name="twitter:image" content="{esc(BASE + '/og-image.png')}">
<link rel="alternate" type="application/rss+xml" title="{esc(SITE)} price changes" href="/feed.xml">
<link rel="stylesheet" href="/style.css">
<script src="/app.js" defer></script>
</head>
<body>
<header class="top"><div class="wrap">
<a class="brand" href="/">{esc(SITE)}</a>
<nav>{nav}</nav>
</div></header>
<main class="wrap">
{body}
</main>
<footer class="wrap foot">
<p><strong>Disclosure:</strong> some provider links on this site are affiliate links. If you sign up through one,
we may earn a commission at no extra cost to you. It never changes the order or the numbers: tables are sorted
by price, straight from each provider's public pricing data.</p>
<p>Prices last checked {esc(updated)} (UTC). Always confirm on the provider's site before buying.
<a href="/about.html">Methodology</a> · <a href="/data/latest.json">Raw data (JSON)</a> · <a href="/feed.xml">RSS</a></p>
</footer>
</body>
</html>
"""


# ------------------------------------------------------------------ pages
def vps_page(snap) -> str:
    plans = [p for p in snap["plans"] if p["kind"] == "vps"]
    avail = [p for p in plans if p.get("regions") != 0]
    cards = []
    for cpu, ram in TIERS:
        fit = [p for p in avail if (p["vcpus"] or 0) >= cpu and (p["ram_gb"] or 0) >= ram * 0.95]
        if not fit:
            continue
        best = min(fit, key=lambda p: p["monthly_usd"])
        cards.append(f"""<div class="card"><div class="tier">{cpu} vCPU · {ram} GB+</div>
<div class="price">{money(best['monthly_usd'], 'mo')}</div>
<div class="who">{plink(best['provider'])} · {esc(best['name'])}</div>
<div class="spec">{num(best['vcpus'])} vCPU · {num(best['ram_gb'])} GB RAM · {num(best['disk_gb'])} GB disk</div></div>""")
    providers = sorted({p["provider"] for p in plans})
    rows = []
    for p in plans:
        per_gb = p["monthly_usd"] / p["ram_gb"] if p["ram_gb"] else None
        rows.append(
            f'<tr data-provider="{esc(p["provider"])}" data-cpu="{p["vcpus"] or 0}" data-ram="{p["ram_gb"] or 0}" '
            f'data-price="{p["monthly_usd"]}" data-avail="{0 if p.get("regions") == 0 else 1}"'
            f'{" hidden" if p.get("regions") == 0 else ""}>'
            f'<td>{plink(p["provider"])}</td><td>{esc(p["name"])}</td>'
            f'<td class="n" data-v="{p["vcpus"] or 0}">{num(p["vcpus"])}</td>'
            f'<td class="n" data-v="{p["ram_gb"] or 0}">{num(p["ram_gb"])} GB</td>'
            f'<td class="n" data-v="{p["disk_gb"] or 0}">{num(p["disk_gb"])} GB</td>'
            f'<td class="n" data-v="{p["transfer_tb"] or 0}">{num(p["transfer_tb"])} TB</td>'
            f'<td class="n" data-v="{p["monthly_usd"]}"><strong>{money(p["monthly_usd"])}</strong></td>'
            f'<td class="n" data-v="{per_gb or 0}">{money(per_gb)}</td>'
            f'<td class="n">{"sold out" if p.get("regions") == 0 else (num(p["regions"]) if p.get("regions") else "–")}</td></tr>')
    opts = "".join(f'<label><input type="checkbox" name="provider" value="{esc(x)}" checked> {esc(x)}</label>' for x in providers)
    return f"""<h1>Cheapest VPS by size, updated daily</h1>
<p class="lede">{len(avail)} plans from {len(providers)} providers, pulled from their public pricing APIs every day.
Pick the smallest size that fits your workload; the cheapest current plan for each size is below.</p>
<div class="cards">{''.join(cards)}</div>
<h2>All VPS plans</h2>
<form class="filters" data-table="vps">
<label>Min vCPU <input type="number" name="cpu" min="0" step="1" value="0"></label>
<label>Min RAM (GB) <input type="number" name="ram" min="0" step="0.5" value="0"></label>
<label>Max $/month <input type="number" name="price" min="0" step="1" value=""></label>
<fieldset>{opts}</fieldset>
<label><input type="checkbox" name="soldout"> Show sold-out plans</label>
</form>
<div class="scroll"><table class="sortable" id="vps">
<thead><tr><th>Provider</th><th>Plan</th><th class="n">vCPU</th><th class="n">RAM</th><th class="n">Disk</th>
<th class="n">Transfer</th><th class="n" aria-sort="ascending">$/month</th><th class="n">$ per GB RAM</th><th class="n">Regions</th></tr></thead>
<tbody>{''.join(rows)}</tbody></table></div>
<p class="note">vCPU types differ (shared vs. dedicated, CPU generation), so the cheapest plan isn't always the fastest.
"Regions" is how many data centers currently offer the plan.</p>"""


def gpu_page(snap, snaps) -> str:
    fixed = [p for p in snap["plans"] if p["kind"] == "gpu"]
    market = [p for p in snap["plans"] if p["kind"] == "gpu-market"]
    # cheapest per GPU-hour by model across fixed clouds and marketplace
    best = {}
    for p in fixed:
        if not p["gpu_count"] or not p["hourly_usd"] or p.get("regions") == 0:
            continue
        per = p["hourly_usd"] / p["gpu_count"]
        m = norm_model(p["gpu_model"])
        if m not in best or per < best[m]["per"]:
            spot = "spot" in p["plan_id"].lower()
            best[m] = dict(per=per, provider=p["provider"], name=p["name"],
                           how="spot (can be interrupted)" if spot else "on-demand cloud")
    for p in market:
        m = norm_model(p["gpu_model"])
        per = p["extra"]["p25_hourly"]
        if m not in best or per < best[m]["per"]:
            best[m] = dict(per=per, provider=p["provider"], name=offers_txt(p),
                           how="marketplace, 25th percentile")
    summary = "".join(
        f'<tr><td>{esc(m)}</td><td class="n"><strong>{money(b["per"], "hr")}</strong></td><td>{plink(b["provider"])}</td>'
        f'<td>{esc(b["name"])}</td><td>{esc(b["how"])}</td></tr>'
        for m, b in sorted(best.items(), key=lambda kv: kv[1]["per"]))
    week_ago = {}
    cutoff = (dt.date.fromisoformat(snap["date"]) - dt.timedelta(days=7)).isoformat()
    for s in snaps:
        if s["date"] <= cutoff:
            week_ago = {p["plan_id"]: p for p in s["plans"] if p["kind"] == "gpu-market"}
    mrows = []
    for p in sorted(market, key=lambda p: p["hourly_usd"]):
        old = week_ago.get(p["plan_id"])
        chg = "–"
        if old and old["hourly_usd"]:
            pct = (p["hourly_usd"] - old["hourly_usd"]) / old["hourly_usd"] * 100
            chg = f'<span class="{"up" if pct > 0 else "down"}">{pct:+.0f}%</span>'
        mrows.append(f'<tr><td>{esc(p["gpu_model"])}</td><td class="n">{num(p["gpu_vram_gb"])} GB</td>'
                     f'<td class="n">{money(p["extra"]["min_hourly"], "hr")}</td>'
                     f'<td class="n">{money(p["extra"]["p25_hourly"], "hr")}</td>'
                     f'<td class="n"><strong>{money(p["hourly_usd"], "hr")}</strong></td>'
                     f'<td class="n">{offers_txt(p, short=True)}</td><td class="n">{chg}</td></tr>')
    frows = []
    for p in fixed:
        per = p["hourly_usd"] / p["gpu_count"] if p["gpu_count"] and p["hourly_usd"] else None
        cnt = f'{"~" if p.get("gpu_count_inferred") else ""}{p["gpu_count"]}'
        frows.append(
            f'<tr{" class=dim" if p.get("regions") == 0 else ""}><td>{plink(p["provider"])}</td><td>{esc(p["name"])}</td>'
            f'<td>{esc(p["gpu_model"])}</td><td class="n" data-v="{p["gpu_count"]}">{cnt}</td>'
            f'<td class="n" data-v="{p["gpu_vram_gb"] or 0}">{num(p["gpu_vram_gb"])} GB</td>'
            f'<td class="n" data-v="{p["hourly_usd"] or 0}">{money(p["hourly_usd"], "hr")}</td>'
            f'<td class="n" data-v="{per or 0}"><strong>{money(per, "hr")}</strong></td>'
            f'<td class="n">{"sold out" if p.get("regions") == 0 else (num(p["regions"]) if p.get("regions") else "–")}</td></tr>')
    return f"""<h1>GPU cloud prices per hour, updated daily</h1>
<p class="lede">What it costs to rent each GPU today, comparing on-demand clouds with the Vast.ai marketplace.
Prices are per GPU per hour.</p>
<h2>Cheapest place to rent each GPU right now</h2>
<div class="scroll"><table class="sortable"><thead><tr><th>GPU</th><th class="n" aria-sort="ascending">$/GPU-hour</th><th>Where</th><th>Plan</th><th>Basis</th></tr></thead>
<tbody>{summary}</tbody></table></div>
<p class="note">Marketplace prices use the 25th percentile of verified on-demand offers, not the single cheapest listing, so one odd host
doesn't skew the figure. Marketplace hosts vary in reliability and network speed; fixed clouds cost more but are more predictable.</p>
<h2>GPU marketplace (Vast.ai), verified on-demand offers</h2>
<div class="scroll"><table class="sortable"><thead><tr><th>GPU</th><th class="n">VRAM</th><th class="n">Lowest</th><th class="n">25th pct</th>
<th class="n" aria-sort="ascending">Median</th><th class="n">Offers</th><th class="n">vs. 7 days ago</th></tr></thead>
<tbody>{''.join(mrows)}</tbody></table></div>
<h2>On-demand cloud GPU plans</h2>
<div class="scroll"><table class="sortable"><thead><tr><th>Provider</th><th>Plan</th><th>GPU</th><th class="n">GPUs</th><th class="n">VRAM</th>
<th class="n">$/hour</th><th class="n">$/GPU-hour</th><th class="n">Regions</th></tr></thead>
<tbody>{''.join(frows)}</tbody></table></div>
<p class="note">"~" means the GPU count was worked out from the plan's total VRAM because the provider doesn't list it.
Plans with "spot" in the name are cheaper but can be interrupted when the provider needs the capacity back.</p>"""


def offers_txt(p, short=False):
    n = p["extra"]["offers"]
    s = f"{n}+" if p["extra"].get("capped") else str(n)
    return s if short else f"{s} offers"


def norm_model(m):
    m = (m or "GPU").upper().replace("RTX ", "RTX ").strip()
    for a, b in (("A100 PCIE", "A100"), ("A100 SXM4", "A100 SXM"), ("RTX 6000ADA", "RTX 6000 ADA")):
        if m == a:
            m = b
    return m


def change_li(e) -> str:
    who = f'{plink(e["provider"])} <span class="plan">{esc(e["name"])}</span>'
    if e["type"] == "price":
        cls = "up" if e["pct"] > 0 else "down"
        return (f'<li><span class="tag {cls}">{e["pct"]:+.1f}%</span> {who}: '
                f'{money(e["old"], e["unit"])} → <strong>{money(e["new"], e["unit"])}</strong></li>')
    label = {"new": "New", "removed": "Removed", "soldout": "Sold out", "restocked": "Back"}[e["type"]]
    price = e.get("new") if e["type"] != "removed" else e.get("old")
    return f'<li><span class="tag {e["type"]}">{label}</span> {who} {money(price, e["unit"])}</li>'


def changes_page(events) -> str:
    if not events:
        return """<h1>Price changes</h1><p class="lede">Every price change, new plan and removed plan we detect, newest first.</p>
<p>No changes recorded yet. This page fills in as daily snapshots build up.</p>"""
    by_day = defaultdict(list)
    for e in events:
        by_day[e["date"]].append(e)
    parts = []
    for day in sorted(by_day, reverse=True)[:120]:
        items = by_day[day]
        parts.append(f'<section><h2>{esc(nice_date(day))}</h2><ul class="changes">{"".join(change_li(e) for e in items)}</ul></section>')
    return f"""<h1>Price changes</h1><p class="lede">Every price change, new plan and removed plan we detect, newest first.
Marketplace GPU prices only show up here when the median moves 10% or more.</p>{''.join(parts)}"""


def plural(n: int, word: str) -> str:
    return f"{n} {word}{'' if n == 1 else 's'}"


def nice_date(d: str) -> str:
    x = dt.date.fromisoformat(d)
    return x.strftime("%B %-d, %Y")


def weekly_reports(snaps, events):
    """One report per complete ISO week (Mon-Sun) that has at least 3 snapshots."""
    if not snaps:
        return []
    by_week = defaultdict(list)
    for s in snaps:
        d = dt.date.fromisoformat(s["date"])
        by_week[d.isocalendar()[:2]].append(s)
    last = dt.date.fromisoformat(snaps[-1]["date"])
    reports = []
    for (y, w), ss in sorted(by_week.items()):
        start = dt.date.fromisocalendar(y, w, 1)
        end = start + dt.timedelta(days=6)
        if end >= last or len(ss) < 3:
            continue
        ev = [e for e in events if start.isoformat() <= e["date"] <= end.isoformat()]
        first, final = ss[0], ss[-1]
        reports.append(dict(slug=f"{y}-w{w:02d}", start=start, end=end, events=ev, first=first, final=final))
    return reports


def report_page(r) -> str:
    ev = r["events"]
    price = [e for e in ev if e["type"] == "price"]
    cuts = sorted([e for e in price if e["pct"] < 0], key=lambda e: e["pct"])
    rises = sorted([e for e in price if e["pct"] > 0], key=lambda e: -e["pct"])
    new = [e for e in ev if e["type"] == "new"]
    gone = [e for e in ev if e["type"] == "removed"]
    title = f"Cloud price report: {r['start'].strftime('%b %-d')} to {r['end'].strftime('%b %-d, %Y')}"
    lines = [f"<h1>{esc(title)}</h1>"]
    lines.append(f'<p class="lede">{plural(len(cuts), "price cut")}, {plural(len(rises), "price increase")}, '
                 f'{plural(len(new), "new plan")} and {plural(len(gone), "removed plan")} '
                 f'across the providers we track this week.</p>')
    for head, items in (("Price cuts", cuts), ("Price increases", rises), ("New plans", new), ("Removed plans", gone)):
        if items:
            lines.append(f'<h2>{head}</h2><ul class="changes">{"".join(change_li(e) for e in items[:40])}</ul>')
            if len(items) > 40:
                lines.append(f'<p class="note">…and {len(items) - 40} more on the <a href="/changes.html">changes page</a>.</p>')
    a = {p["plan_id"]: p for p in r["first"]["plans"] if p["kind"] == "gpu-market"}
    rows = []
    for p in sorted((p for p in r["final"]["plans"] if p["kind"] == "gpu-market"), key=lambda p: p["hourly_usd"]):
        o = a.get(p["plan_id"])
        if not o:
            continue
        pct = (p["hourly_usd"] - o["hourly_usd"]) / o["hourly_usd"] * 100
        rows.append(f'<tr><td>{esc(p["gpu_model"])}</td><td class="n">{money(o["hourly_usd"], "hr")}</td>'
                    f'<td class="n"><strong>{money(p["hourly_usd"], "hr")}</strong></td>'
                    f'<td class="n"><span class="{"up" if pct > 0 else "down"}">{pct:+.0f}%</span></td></tr>')
    if rows:
        lines.append('<h2>GPU marketplace: median price per GPU-hour, start vs. end of week</h2>'
                     '<div class="scroll"><table><thead><tr><th>GPU</th><th class="n">Start</th><th class="n">End</th><th class="n">Change</th></tr></thead>'
                     f'<tbody>{"".join(rows)}</tbody></table></div>')
    vps = [p for p in r["final"]["plans"] if p["kind"] == "vps" and p.get("regions") != 0]
    trows = []
    for cpu, ram in TIERS:
        fit = [p for p in vps if (p["vcpus"] or 0) >= cpu and (p["ram_gb"] or 0) >= ram * 0.95]
        if fit:
            b = min(fit, key=lambda p: p["monthly_usd"])
            trows.append(f'<tr><td>{cpu} vCPU · {ram} GB</td><td class="n"><strong>{money(b["monthly_usd"], "mo")}</strong></td>'
                         f'<td>{plink(b["provider"])}</td><td>{esc(b["name"])}</td></tr>')
    if trows:
        lines.append('<h2>Cheapest VPS by size at week end</h2><div class="scroll"><table><thead><tr><th>Size</th>'
                     f'<th class="n">Price</th><th>Provider</th><th>Plan</th></tr></thead><tbody>{"".join(trows)}</tbody></table></div>')
    if not ev:
        lines.append("<p>No list-price changes this week. Fixed cloud prices tend to move rarely, while marketplace prices move daily.</p>")
    return title, "\n".join(lines)


# ------------------------------------------------------------------ feeds etc.
def rss(events, reports) -> str:
    items = []
    for r in reversed(reports[-20:]):
        url = f"{BASE}/reports/{r['slug']}.html"
        items.append(f"<item><title>{esc('Weekly cloud price report: ' + r['start'].isoformat())}</title><link>{esc(url)}</link>"
                     f"<guid>{esc(url)}</guid><pubDate>{dt.datetime.combine(r['end'], dt.time(23, 59)).strftime('%a, %d %b %Y %H:%M:%S +0000')}</pubDate></item>")
    for e in list(reversed(events))[:50]:
        if e["type"] == "price":
            t = f"{e['provider']} {e['name']}: {money(e['old'], e['unit'])} → {money(e['new'], e['unit'])} ({e['pct']:+.1f}%)"
        else:
            t = f"{e['provider']} {e['name']}: {e['type']}"
        guid = f"{BASE}/changes.html#{e['date']}-{e['provider']}-{e['plan_id']}-{e['type']}"
        items.append(f"<item><title>{esc(t)}</title><link>{esc(BASE + '/changes.html')}</link>"
                     f"<guid isPermaLink=\"false\">{esc(guid)}</guid>"
                     f"<pubDate>{dt.datetime.fromisoformat(e['date']).strftime('%a, %d %b %Y 12:00:00 +0000')}</pubDate></item>")
    return ('<?xml version="1.0" encoding="UTF-8"?>\n<rss version="2.0"><channel>'
            f"<title>{esc(SITE)}: cloud price changes</title><link>{esc(BASE)}/</link>"
            f"<description>{esc(CFG['tagline'])}</description>{''.join(items)}</channel></rss>\n")


def about_page(snap) -> str:
    status = "".join(f"<li>{esc(k)}: {esc(v)}</li>" for k, v in sorted(snap["status"].items()))
    srcs = "".join(f'<li>{plink(k)}: <a href="{esc(v["pricing_url"])}" rel="noopener" target="_blank">official pricing page</a></li>'
                   for k, v in CFG["providers"].items())
    return f"""<h1>About and methodology</h1>
<p>{esc(SITE)} pulls list prices from each provider's public pricing API once a day, saves a dated snapshot,
and compares it with the previous day to find changes. Nothing here is entered by hand.</p>
<h2>How the numbers work</h2>
<ul>
<li><strong>VPS prices</strong> are each provider's standard monthly list price in USD before tax (some regions cost more).
Hetzner prices are converted from EUR at the European Central Bank's daily rate.</li>
<li><strong>GPU cloud prices</strong> are on-demand hourly list prices, also shown per GPU so different-sized plans can be compared.</li>
<li><strong>Marketplace GPU prices</strong> (Vast.ai) summarize verified, on-demand offers for each GPU model. We store only
aggregates (lowest, 25th percentile, median, number of offers), never individual hosts. Each GPU model is
sampled from up to 64 offers a day; \"64+\" means more were available.</li>
<li><strong>Sold out</strong> means the provider currently lists no region where the plan can be deployed.</li>
</ul>
<p>Discounts, reserved pricing, free credits, bandwidth overage and storage add-ons aren't included. Always confirm on the provider's
site before buying.</p>
<h2>Affiliate disclosure</h2>
<p>Some provider links are affiliate links: if you sign up through them we may earn a commission, at no cost to you. Affiliate
relationships never affect sorting, which is always by price, or which providers are listed.</p>
<h2>Sources</h2><ul>{srcs}</ul>
<h2>Latest fetch status</h2><ul>{status}</ul>
<p>The full dataset for the latest day is at <a href="/data/latest.json">/data/latest.json</a>.</p>"""


def main():
    snaps = load_snapshots(DATA / "snapshots")
    if not snaps:
        raise SystemExit("no snapshots; run fetch.py first")
    snap = snaps[-1]
    events = all_changes(snaps)
    updated = snap["fetched_at"].replace("T", " ")[:16]
    if OUT.exists():
        shutil.rmtree(OUT)
    (OUT / "reports").mkdir(parents=True)
    (OUT / "data").mkdir()
    for f in (ROOT / "static").iterdir():
        shutil.copy(f, OUT / f.name)
    shutil.copy(DATA / "latest.json", OUT / "data" / "latest.json")

    pages = {}
    pages[""] = ("index.html", layout("", SITE, "Compare VPS prices from major cloud providers, updated daily. Find the cheapest server for each size.", vps_page(snap), updated))
    pages["gpu.html"] = ("gpu.html", layout("gpu.html", "GPU cloud prices per hour", "Daily GPU rental prices: cheapest place to rent an RTX 4090, A100, H100 and more, cloud vs. marketplace.", gpu_page(snap, snaps), updated))
    pages["changes.html"] = ("changes.html", layout("changes.html", "Cloud price changes", "A daily log of VPS and GPU cloud price changes, new plans and removed plans.", changes_page(events), updated))
    pages["about.html"] = ("about.html", layout("about.html", "About and methodology", f"How {SITE} collects and compares cloud prices.", about_page(snap), updated))

    reports = weekly_reports(snaps, events)
    links = []
    for r in reversed(reports):
        title, body = report_page(r)
        pages[f"reports/{r['slug']}.html"] = (f"reports/{r['slug']}.html", layout(f"reports/{r['slug']}.html", title, f"What changed in VPS and GPU cloud pricing, week of {r['start'].isoformat()}.", body, updated))
        links.append(f'<li><a href="/reports/{r["slug"]}.html">{esc(title)}</a></li>')
    rindex = ('<h1>Weekly price reports</h1><p class="lede">Every Monday: what got cheaper, what got pricier and what\'s new.</p>'
              + (f'<ul class="reports">{"".join(links)}</ul>' if links else "<p>The first report appears after the first full week of data.</p>"))
    pages["reports/"] = ("reports/index.html", layout("reports/", "Weekly price reports", "Weekly summaries of cloud VPS and GPU price changes.", rindex, updated))

    for _, (fname, content) in pages.items():
        (OUT / fname).write_text(rebase(content))
    (OUT / "feed.xml").write_text(rss(events, reports))
    urls = "".join(f"<url><loc>{esc(BASE + '/' + k)}</loc><lastmod>{snap['date']}</lastmod></url>" for k in pages)
    (OUT / "sitemap.xml").write_text(f'<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{urls}</urlset>\n')
    (OUT / "robots.txt").write_text(f"User-agent: *\nAllow: /\nSitemap: {BASE}/sitemap.xml\n")
    (OUT / "404.html").write_text(rebase(layout("404.html", "Not found", "Page not found", '<h1>Page not found</h1><p><a href="/">Back to prices</a></p>', updated)))
    print(f"built {len(pages)} pages, {len(events)} change events, {len(reports)} weekly reports")


if __name__ == "__main__":
    main()
