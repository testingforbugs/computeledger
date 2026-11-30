import copy
import datetime as dt
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import build  # noqa: E402
from changes import diff  # noqa: E402


def plan(pid, monthly=5.0, hourly=None, kind="vps", provider="Vultr", regions=3, **extra):
    p = dict(provider=provider, plan_id=pid, kind=kind, name=pid, vcpus=1, ram_gb=1, disk_gb=25,
             transfer_tb=1, monthly_usd=monthly, hourly_usd=hourly, gpu_model=None, gpu_count=0,
             gpu_vram_gb=None, regions=regions, gpu_count_inferred=False)
    p.update(extra)
    return p


def snap(date, plans, status=None):
    return {"date": date, "fetched_at": date + "T06:00:00+00:00",
            "status": status or {"Vultr": "ok", "Vast.ai (marketplace)": "ok"}, "plans": plans}


class DiffTests(unittest.TestCase):
    def test_price_change_detected(self):
        a = snap("2026-12-01", [plan("x", 10)])
        b = snap("2026-12-02", [plan("x", 12)])
        ev = diff(a, b)
        self.assertEqual(len(ev), 1)
        self.assertEqual(ev[0]["type"], "price")
        self.assertEqual(ev[0]["pct"], 20.0)

    def test_rounding_noise_ignored(self):
        ev = diff(snap("d1", [plan("x", 10.0)]), snap("d2", [plan("x", 10.004)]))
        self.assertEqual(ev, [])

    def test_new_and_removed(self):
        ev = diff(snap("d1", [plan("old")]), snap("d2", [plan("new")]))
        self.assertEqual(sorted(e["type"] for e in ev), ["new", "removed"])

    def test_failed_provider_does_not_look_like_removal(self):
        a = snap("d1", [plan("x")])
        b = snap("d2", [], status={"Vultr": "error"})
        self.assertEqual(diff(a, b), [])

    def test_soldout_and_restock(self):
        ev = diff(snap("d1", [plan("x", regions=4)]), snap("d2", [plan("x", regions=0)]))
        self.assertEqual([e["type"] for e in ev], ["soldout"])
        ev = diff(snap("d1", [plan("x", regions=0)]), snap("d2", [plan("x", regions=2)]))
        self.assertEqual([e["type"] for e in ev], ["restocked"])

    def test_market_needs_big_move_and_enough_offers(self):
        def m(price, offers):
            return plan("vast-4090", None, price, kind="gpu-market", provider="Vast.ai (marketplace)",
                        extra={"offers": offers, "min_hourly": price, "p25_hourly": price})
        self.assertEqual(diff(snap("d1", [m(0.50, 20)]), snap("d2", [m(0.53, 20)])), [])   # 6%: noise
        self.assertEqual(len(diff(snap("d1", [m(0.50, 20)]), snap("d2", [m(0.60, 20)]))), 1)  # 20%
        self.assertEqual(diff(snap("d1", [m(0.50, 3)]), snap("d2", [m(0.80, 3)])), [])    # too few offers


class BuildTests(unittest.TestCase):
    def test_external_text_is_escaped(self):
        p = plan('<script>alert(1)</script>', 5)
        page = build.vps_page(snap("2026-12-01", [p]))
        self.assertNotIn("<script>alert", page)
        self.assertIn("&lt;script&gt;", page)

    def test_affiliate_link_marked_sponsored(self):
        old = copy.deepcopy(build.CFG)
        try:
            build.CFG["providers"]["Vultr"]["affiliate_url"] = "https://example.com/?ref=abc"
            self.assertIn('rel="sponsored noopener"', build.plink("Vultr"))
            build.CFG["providers"]["Vultr"]["affiliate_url"] = ""
            self.assertNotIn("sponsored", build.plink("Vultr"))
        finally:
            build.CFG.clear()
            build.CFG.update(old)

    def test_weekly_report_only_for_complete_weeks(self):
        start = dt.date(2026, 11, 30)  # a Monday
        snaps = [snap((start + dt.timedelta(days=i)).isoformat(), [plan("x", 10 + (i == 3))]) for i in range(9)]
        reps = build.weekly_reports(snaps, [])
        self.assertEqual([r["slug"] for r in reps], ["2026-w49"])

    def test_cheapest_tier_skips_sold_out(self):
        page = build.vps_page(snap("d", [plan("cheap", 3, regions=0), plan("ok", 6)]))
        card = page.split('class="cards"')[1].split("</div></div>")[0]
        self.assertIn("$6.00", card)
        self.assertNotIn("$3.00", card)


if __name__ == "__main__":
    unittest.main()
