"""Unpool: split a shared trip that costs more than its shippers' solo trips added up.

The solver minimises the cost of the whole fleet, so it can put loads together on one vehicle even
when that trip costs more than each shipper booking the cheapest vehicle alone (the vehicle is
cheap for the day, not for that trip). Every shipper is capped at solo, so the platform pays the
gap (platform_subsidy_rs). After solving:

1. For each trip with 2+ shippers: trip cost vs the sum of its shippers' solo costs on the cheapest
   vehicle (pricing.solo_cheapest_price). Worst excess first.
2. If the trip costs more, give each shipper its own trip on the cheapest compatible FREE vehicle
   that meets its time window (free = no trip today; the trip's own vehicle becomes free).
3. Keep the trip as it is if any shipper gets no free vehicle, or if the solo trips actually
   available would not cost less than the trip (a busy cheapest vehicle can make them dearer).

Locked vehicles (accepted trips) are never touched. Pricing is not changed here: the caller prices
the new routes with the same cost_shares rules (cap, minimum fare, shortfall).
"""
from .core import path_cost, stops_from_nodes, summarize
from .pricing import solo_cheapest_price, solo_on_time


def unpool(inst, routes, unserved, locked=(), method="ortools", banned=None):
    """Returns (routes, unserved, metrics, report). `report` lists one entry per trip looked at that
    cost more than its solos: {"vehicle_id", "shipment_ids", "trip_cost_rs", "solo_sum_rs",
    "split": bool, "why" (when kept), "new_cost_rs" (when split)}."""
    used = {r["v"] for r in routes}
    free = [v for v in range(inst.V) if v not in used]
    over = []
    for r in routes:
        if len(r["shipments"]) < 2 or r["v"] in locked:
            continue
        solos = [solo_cheapest_price(inst, k)[0] for k in r["shipments"]]
        if any(c is None for c in solos):
            continue
        trip = path_cost(inst, r["v"], r["nodes"])
        if trip > sum(solos) + 0.5:
            over.append((trip - sum(solos), trip, sum(solos), r))
    out, report = list(routes), []
    for _, trip, solo_sum, r in sorted(over, key=lambda x: -x[0]):
        entry = {"vehicle_id": inst.vehicles[r["v"]]["id"],
                 "shipment_ids": [inst.shipments[k]["id"] for k in r["shipments"]],
                 "trip_cost_rs": round(trip), "solo_sum_rs": round(solo_sum)}
        pool = free + [r["v"]]
        plan, why = [], None
        # dearest solo first, so the load that needs the most gets the first pick
        for k in sorted(r["shipments"], key=lambda k: -solo_cheapest_price(inst, k)[0]):
            nodes = [inst.pickup_node(k), inst.drop_node(k)]
            cands = [(path_cost(inst, v, nodes), v) for v in pool
                     if inst.compatible(v, k) and solo_on_time(inst, v, k) and v not in (banned or {}).get(k, ())]
            if not cands:
                why = f"no free vehicle for {inst.shipments[k]['id']}"
                break
            cost, v = min(cands)
            plan.append((k, v, nodes, cost))
            pool.remove(v)
        if why is None and sum(c for *_, c in plan) >= trip - 0.5:
            why = "free vehicles' solo trips cost no less than the shared trip"
        if why:
            report.append(entry | {"split": False, "why": why})
            continue
        out.remove(r)
        out += [{"v": v, "nodes": nodes, "shipments": [k], "stops": stops_from_nodes(inst, nodes, v=v), "unpooled": True}
                for k, v, nodes, _ in plan]
        free = pool                      # what is left, incl. the trip's own vehicle if unused
        report.append(entry | {"split": True, "new_cost_rs": round(sum(c for *_, c in plan))})
    out.sort(key=lambda r: r["v"])
    return out, unserved, summarize(inst, out, unserved, method), report
