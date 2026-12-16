"""Driver modes (SCOPE_V2 §1).

D1 "I'm going to B, don't go empty"  route_loads(..., used_capacity_qtl=0)
D3 "I'm loaded but have space"       route_loads(..., used_capacity_qtl>0): only the free space counts,
                                      and no livestock (whatever is on board is not livestock-safe)
D2 "Just find me loads"              nearby_loads(...): open loads near the vehicle by earnings per km

route_loads keeps a load only if its own detour (A -> pickup -> drop(s) -> B minus A -> B) is within
max_detour_km, it fits the free capacity and the vehicle may carry it (livestock only on livestock
vehicles, never mixed - enforced by the solver). It then solves a one-vehicle PDPTW from A that ends at
B, with the whole route at most A -> B + max_detour_km (several loads that are each on the way could
otherwise add up to a long back-and-forth); each load's unserved penalty is its solo price, so a load
is taken only when it pays more than the extra cost it causes. Prices: pricing.d1_prices - the driver
goes anyway, so each load pays its share of the extra cost plus half its saving vs solo (cheapest
vehicle of the whole fleet), capped at solo, at least the minimum fare. Margins and fee come with V3.
"""
from . import pdptw
from .core import build_instance, route_stats
from .pricing import d1_base, d1_prices, margin, solo_cheapest_price


def _fleet(scenario, day, open_ids, extra):
    return build_instance(scenario, day, shipment_ids=set(open_ids), extra_locations=extra)


def _detour_km(inst, k, a, b):
    s = inst.shipments[k]
    inside_km, _ = inst.run_inside(k)
    first, last = inst.drops[k][0][0], inst.drops[k][-1][0]
    via = inst.lkm(a, s["pickup_id"]) + inst.lkm(s["pickup_id"], first) + inside_km + inst.lkm(last, b)
    return via - inst.lkm(a, b)


def route_loads(scenario, day, vehicle_id, from_id, to_id, depart_min, open_ids,
                used_capacity_qtl=0.0, max_detour_km=15.0, time_limit_s=3, accepted=None):
    """`accepted` = the vehicle's accepted trip on this same A -> B ({shipment_ids, price_shares, cost_rs}):
    its loads stay on the route (forced), keep their agreed prices, and use space and time; new loads
    are priced on the extra cost over that trip."""
    must = list(accepted["shipment_ids"]) if accepted else []
    fleet = _fleet(scenario, day, list(open_ids) + must, (from_id, to_id))
    v = next(i for i, x in enumerate(fleet.vehicles) if x["id"] == vehicle_id)
    veh = fleet.vehicles[v]
    must_qtl = sum(s["quantity_qtl"] for s in fleet.shipments if s["id"] in must)
    free = round(veh["capacity_qtl"] - used_capacity_qtl - must_qtl, 2)   # left for new loads (conservative)
    must_livestock = any(s["load_type"] == "livestock" for s in fleet.shipments if s["id"] in must)
    solo = {s["id"]: solo_cheapest_price(fleet, k)[0] for k, s in enumerate(fleet.shipments)}

    cands, excluded = {}, []
    for k, s in enumerate(fleet.shipments):
        why = None
        if s["id"] in must:
            cands[s["id"]] = round(_detour_km(fleet, k, from_id, to_id), 1)
            continue
        if not fleet.compatible(v, k):
            why = "livestock needs a livestock vehicle with space" if s["load_type"] == "livestock" \
                else "heavier than the vehicle"
        elif (used_capacity_qtl > 0 or (must and not must_livestock)) and s["load_type"] == "livestock":
            why = "vehicle already loaded; livestock is never mixed with other loads"
        elif s["quantity_qtl"] > free + 1e-9:
            why = f"needs {s['quantity_qtl']} qtl, only {free} qtl free"
        else:
            detour = _detour_km(fleet, k, from_id, to_id)
            if detour > max_detour_km:
                why = f"detour {detour:.1f} km > {max_detour_km} km"
            else:
                cands[s["id"]] = round(detour, 1)
        if why:
            excluded.append({"shipment_id": s["id"], "reason": why})

    one = veh | {"home_id": from_id, "end_id": to_id, "capacity_qtl": round(veh["capacity_qtl"] - used_capacity_qtl, 2),
                 "available_from_min": depart_min,
                 "fixed_start": True}
    one_sc = scenario | {"vehicles": [one]}
    inst = build_instance(one_sc, day, shipment_ids=set(cands), extra_locations=(from_id, to_id))
    empty = route_stats(inst, 0, [])
    route, chosen = None, []
    if inst.shipments:
        routes, _, _ = pdptw.solve(inst, time_limit_s=time_limit_s,
                                   penalty_rs={k: 10_000_000 if s["id"] in must else solo[s["id"]] or 0
                                               for k, s in enumerate(inst.shipments)},
                                   max_route_km={0: empty["km"] + max_detour_km})
        route = routes[0] if routes else None
    if route:
        chosen = [inst.shipments[k]["id"] for k in route["shipments"]]
        new_ks = [k for k in route["shipments"] if inst.shipments[k]["id"] not in must]
        base_cost = accepted["cost_rs"] if accepted else empty["cost"]   # new loads pay the extra over this
        shares = d1_prices(inst, route | {"shipments": new_ks}, base_cost,
                           {k: solo[inst.shipments[k]["id"]] for k in new_ks}, scenario["pricing"]["d1_saving_split"])
        if accepted:   # agreed prices never change
            shares = {sid: accepted["price_shares"][sid] for sid in must} | shares
        stops, km, cost = route["stops"], route["km"], route["cost"]
        drive_min = route["drive_min"]
    else:
        shares, stops, km, cost, drive_min = {}, [], empty["km"], empty["cost"], empty["drive_min"]

    by_id = {s["id"]: s for s in fleet.shipments}
    locs = fleet.locations
    points = [from_id] + [st["location_id"] for st in stops] + [to_id]
    earnings = sum(b["base_rs"] for b in shares.values())          # the driver gets the bases
    return {
        "mode": "D3" if used_capacity_qtl > 0 else "D1",
        "vehicle_id": vehicle_id, "from_id": from_id, "to_id": to_id, "depart_min": depart_min,
        "free_capacity_qtl": free, "max_detour_km": max_detour_km,
        "accepted_trip_id": accepted["id"] if accepted else None,
        "accepted_qtl": must_qtl,
        "loads": [{"shipment_id": sid, "order_id": by_id[sid]["order_id"], "load_type": by_id[sid]["load_type"],
                   "commodity": by_id[sid]["commodity"], "quantity_qtl": by_id[sid]["quantity_qtl"],
                   "pickup_id": by_id[sid]["pickup_id"], "destinations": by_id[sid]["destinations"],
                   "deadline_min": by_id[sid]["deadline_min"],
                   "detour_km": cands[sid], "accepted": sid in must, "base_rs": shares[sid]["base_rs"],
                   "platform_fee_rs": shares[sid]["platform_fee_rs"], "price_rs": shares[sid]["price_rs"],
                   "solo_trip_cost_rs": shares[sid]["solo_trip_cost_rs"],
                   "solo_price_rs": shares[sid]["solo_price_rs"]} for sid in chosen],
        "alternatives": sorted(({"shipment_id": sid, "commodity": by_id[sid]["commodity"],
                                 "quantity_qtl": by_id[sid]["quantity_qtl"], "detour_km": d,
                                 "solo_price_rs": round(solo[sid]) if solo[sid] is not None else None,
                                 "reason": "fits, but not in the best set (time windows or it pays less than it costs)"}
                                for sid, d in cands.items() if sid not in chosen), key=lambda x: x["detour_km"]),
        "excluded": excluded,
        "stops": stops,
        "polyline": [[locs[p]["lat"], locs[p]["lon"]] for p in points],
        "km": round(km, 1), "direct_km": round(empty["km"], 1), "extra_km": round(km - empty["km"], 1),
        "driving_min": round(drive_min), "trip_cost_rs": round(cost),
        "cost_without_loads_rs": round(empty["cost"]),
        "earnings_rs": earnings, "net_gain_rs": round(earnings - (cost - empty["cost"])),
        "shippers_pay_rs": sum(b["price_rs"] for b in shares.values()),
        "platform_fee_rs": sum(b["platform_fee_rs"] for b in shares.values()),
        "price_shares": shares,
        "extra_cost_rs": round(cost - empty["cost"]),
        "pricing_mode": "d1_extra_cost",
        "note": "The driver goes from A to B anyway: each load pays its share of the extra cost it causes plus "
                "half of what it saves against its solo price (cheapest vehicle), capped at solo, at least the "
                "minimum fare. Before V3 margins and platform fee. Straight lines between stops.",
    }


def nearby_loads(scenario, day, vehicle_id, radius_km, open_ids, from_id=None):
    """D2: open loads this vehicle may carry, pickup within radius_km of where it is now (`from_id`,
    default its home), best earnings per km first. D1-style price: extra cost = this vehicle's run
    from its position to the pickup and on to the drop(s) (it stays there - no return leg); the driver
    earns base = extra cost + saving split x (solo - extra cost), capped at solo, at least the minimum
    fare; the shipper pays base x (1 + margin)."""
    fleet = _fleet(scenario, day, open_ids, (from_id,) if from_id else ())
    v = next(i for i, x in enumerate(fleet.vehicles) if x["id"] == vehicle_id)
    veh = fleet.vehicles[v]
    here = from_id or veh["home_id"]
    split = scenario["pricing"]["d1_saving_split"]
    out = []
    for k, s in enumerate(fleet.shipments):
        if not fleet.compatible(v, k):
            continue
        pickup_km = fleet.lkm(here, s["pickup_id"])
        if pickup_km > radius_km:
            continue
        one = veh | {"home_id": here, "end_id": s["destinations"][-1] if len(s["destinations"]) == 1
                     else fleet.drops[k][-1][0]}
        inst = build_instance(scenario | {"vehicles": [one]}, day, shipment_ids={s["id"]})
        trip = route_stats(inst, 0, [inst.pickup_node(0), inst.drop_node(0)])
        solo = solo_cheapest_price(fleet, k)[0]
        m = margin(fleet, k)
        base, _, floored = d1_base(trip["cost"], solo, split, fleet.min_fare / (1 + m))
        out.append({"shipment_id": s["id"], "order_id": s["order_id"], "load_type": s["load_type"],
                    "commodity": s["commodity"], "quantity_qtl": s["quantity_qtl"], "heads": s["heads"],
                    "pickup_id": s["pickup_id"], "destinations": s["destinations"],
                    "ready_min": s["ready_min"], "deadline_min": s["deadline_min"],
                    "from_id": here, "pickup_km": round(pickup_km, 1), "trip_km": round(trip["km"], 1),
                    "extra_cost_rs": round(trip["cost"]),
                    "earnings_rs": round(base),                       # driver: the base
                    "price_rs": round(base * (1 + m)),                # shipper: base + platform fee
                    "platform_fee_rs": round(base * (1 + m)) - round(base),
                    "solo_trip_cost_rs": round(solo) if solo is not None else None,
                    "min_fare_applied": floored,
                    "earnings_per_km_rs": round(base / trip["km"], 2) if trip["km"] else None,
                    "net_rs": round(base - trip["cost"]),
                    "pricing_mode": "d1_extra_cost"})
    out.sort(key=lambda x: -(x["earnings_per_km_rs"] or 0))
    return out
