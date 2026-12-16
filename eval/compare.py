"""Compare solo booking, FCFS and OR-Tools over several days of data pack v2.1.

Usage (from the repo root):
    uv run python eval/compare.py --days 5 --time-limit 10 [--pack data/pack]
Writes eval/results.csv. Bookings are SYNTHETIC (demo data) on real PMGSY locations; costs use
settings.json (diesel / mileage + wear per km + driver time).
"""
import argparse
import csv
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.pack import load_pack  # noqa: E402
from optimizer import baselines, pdptw  # noqa: E402
from optimizer.core import build_instance  # noqa: E402
from optimizer.pricing import cost_shares, return_loads_solo_cost, trip_money  # noqa: E402

FIELDS = ["day", "method", "requests", "served", "unserved", "late", "fulfillment_rate", "vehicles_used", "total_km",
          "empty_km", "empty_share", "utilization", "driving_hours", "total_cost_rs", "cost_per_quintal_rs",
          "return_loads_requested", "return_loads_served", "livestock_requested", "livestock_served",
          "multi_drop_requested", "multi_drop_served"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pack", default=str(ROOT / "data/pack"))
    ap.add_argument("--days", type=int, default=5)
    ap.add_argument("--time-limit", type=int, default=10)
    ap.add_argument("--results", default=str(ROOT / "eval/results.csv"), help="CSV output (one per parallel run)")
    a = ap.parse_args()
    sc = load_pack(Path(a.pack))
    days = sorted({s["day"] for s in sc["shipments"]})[: a.days]
    rows, paid_more, effects, money = [], 0, [], {}
    for day in days:
        inst = build_instance(sc, day)
        for name, fn in [("solo", baselines.solo), ("solo_nearest", baselines.solo_nearest), ("fcfs", baselines.fcfs),
                         ("ortools", lambda i: pdptw.solve(i, time_limit_s=a.time_limit))]:
            routes, _, m = fn(inst)
            rows.append({k: m[k] for k in FIELDS})
            print({k: m[k] for k in ("day", "method", "served", "unserved", "vehicles_used", "total_cost_rs",
                                      "cost_per_quintal_rs", "empty_share", "utilization")})
            if name == "ortools":
                for r in routes:
                    shares = cost_shares(inst, r)
                    paid_more += sum(1 for b in shares.values()
                                     if b["saving_vs_solo_rs"] is not None and b["saving_vs_solo_rs"] < 0)
                    t = trip_money(shares)
                    money[day] = [x + y for x, y in zip(money.get(day, [0] * 6), (
                        t["trip_platform_fee_rs"], t["trip_uncovered_rs"], t["trip_fee_to_driver_rs"],
                        t["platform_subsidy_rs"], int(any(b["capped_at_solo"] for b in shares.values())),
                        int(all(b["capped_at_solo"] for b in shares.values()))))]
                produce = {s["id"] for s in sc["shipments"] if s["day"] == day and s["load_type"] != "goods"}
                _, _, m0 = pdptw.solve(build_instance(sc, day, shipment_ids=produce), time_limit_s=a.time_limit)
                rows.append({k: m0[k] for k in FIELDS} | {"method": "ortools_no_return_loads"})
                effects.append((day, m0["empty_km"] - m["empty_km"], m["total_km"] - m0["total_km"],
                                m["return_loads_served"], m["return_loads_requested"],
                                m["total_cost_rs"] - m0["total_cost_rs"], return_loads_solo_cost(inst)))
    out = Path(a.results)
    with open(out, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(rows)
    print(f"\nWrote {out}  (synthetic bookings on real PMGSY locations)")
    by = {}
    for r in rows:
        by.setdefault(r["method"], []).append(r)
    print(f"\nTraffic: {sc['routing']['traffic_mode']} (fallback; with demo the planner uses each vehicle's average factor over its working hours + {sc["routing"]["buffer_pct"]} % buffer)")
    print("Range over the days (method: Rs/qtl, utilization, empty share, vehicles, unserved, late = served after deadline):")
    for meth in ("solo", "solo_nearest", "fcfs", "ortools"):
        rs = by[meth]
        rng = lambda k: f"{min(x[k] for x in rs)}–{max(x[k] for x in rs)}"  # noqa: E731
        print(f"  {meth:8s} Rs {rng('cost_per_quintal_rs')}/qtl, util {rng('utilization')}, "
              f"empty {rng('empty_share')}, vehicles {rng('vehicles_used')}, unserved {sum(x['unserved'] for x in rs)}, "
              f"late {sum(x['late'] for x in rs)}")
    for base, label in (("solo", "cheapest vehicle (solo price used everywhere)"), ("solo_nearest", "nearest vehicle (reference only)")):
        saving = [1 - o["cost_per_quintal_rs"] / b["cost_per_quintal_rs"] for o, b in zip(by["ortools"], by[base])]
        print(f"  OR-Tools vs solo on the {label}: cost per quintal {min(saving):.0%}–{max(saving):.0%} lower")
    print(f"Shippers whose shared price exceeded their solo cost: {paid_more}")
    print("\nPlatform money (OR-Tools; margin = platform fee; driver gets the full trip cost):")
    for day, (fee, unc, to_drv, sub, capped, all_capped) in money.items():
        print(f"  {day}: fees Rs {fee:,}, trips with a capped shipper {capped}, every shipper capped {all_capped}, "
              f"uncovered Rs {unc:,} -> from fees Rs {to_drv:,}, platform_subsidy_rs {sub:,}, "
              f"net platform money Rs {fee - to_drv - sub:,}")
    print(f"  total platform_subsidy_rs over {len(money)} days: Rs {sum(v[3] for v in money.values()):,}; "
          f"fees kept Rs {sum(v[0] - v[2] for v in money.values()):,}")
    print("\nReturn loads (OR-Tools with vs without them):")
    for day, saved, extra, served, req, extra_rs, solo_rs in effects:
        print(f"  {day}: served {served}/{req}; empty km {saved:+.1f} saved; total km {extra:+.1f}; "
              f"pooled cost Rs {extra_rs:,} vs separate trips Rs {solo_rs:,.0f}")


if __name__ == "__main__":
    main()
