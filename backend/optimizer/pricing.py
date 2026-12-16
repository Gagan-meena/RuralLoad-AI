"""Pricing: the solo-trip price every shipper is compared with, and cost sharing on shared trips.

One definition of "solo" everywhere (cap, saving shown to the shipper, breakdown, baselines, eval):
the shipment alone on the CHEAPEST compatible vehicle (weight fits; livestock only on livestock
vehicles with enough space units): home -> pickup -> drop(s) -> home, costed like any route
(km x rs_per_km + driving minutes x rs_per_min, values from settings.json).

Money: base (cost share; goes to the driver) x (1 + margin[role]) = price. The margin is the platform
fee - never a second fee on top.
"""
from .core import KG_PER_QTL, path_cost, route_stats


def solo_on_time(inst, v, k):
    """Can vehicle v carry shipment k alone within its time window and the vehicle's hours, using the
    same planned travel times as OR-Tools (average factor over its hours x buffer)?"""
    veh, s = inst.vehicles[v], inst.shipments[k]
    p, d = inst.pickup_node(k), inst.drop_node(k)
    to_p = inst.plan_minutes(v, v, p)
    t_pick = max(veh["available_from_min"] + to_p, s["ready_min"])
    t_drop = t_pick + inst.service_min(p) + inst.plan_minutes(v, p, d)
    back = t_drop + inst.service_min(d) + inst.plan_minutes(v, d, inst.end_node(v))
    return t_pick <= s["deadline_min"] and t_drop <= inst.drop_window(k)[1] and back <= veh["available_to_min"]


def solo_cheapest_price(inst, k, with_timing=False):
    """(cost_rs, vehicle index, nodes) for shipment k alone on its cheapest compatible vehicle that can
    do it on time, or (None, None, None) when no vehicle can carry it. If no vehicle makes the time
    window, the cheapest compatible one still sets the price (so the cap always exists); with_timing=True
    adds a 4th value, on_time. Cached per instance."""
    if k not in inst._solo:
        nodes = [inst.pickup_node(k), inst.drop_node(k)]
        cands = sorted((path_cost(inst, v, nodes), v) for v in range(inst.V) if inst.compatible(v, k))
        timely = [c for c in cands if solo_on_time(inst, c[1], k)]
        best = (timely or cands or [None])[0]
        inst._solo[k] = (*best, nodes, bool(timely)) if best else (None, None, None, False)
    out = inst._solo[k]
    return out if with_timing else out[:3]


def solo_quote(inst, k):
    """Price + breakdown for shipment k booked on its own (the simple app, S1: first come, first served,
    no pooling): price = solo price on the cheapest compatible vehicle, same breakdown fields as shared
    trips (fuel + driver time + wear = base; base + platform fee = price). The minimum fare is never
    applied above the solo price, so it does not change a solo booking. None if no vehicle fits."""
    cost, v, nodes = solo_cheapest_price(inst, k)
    if cost is None:
        return None
    km = route_stats(inst, v, nodes)["km"]
    return _breakdown(inst, k, cost, _cost_mix(inst, {"v": v, "km": km, "cost": cost}), cost, "solo",
                      {"solo_vehicle_id": inst.vehicles[v]["id"], "solo_km": round(km, 1)})


def return_loads_solo_cost(inst):
    """What the day's return loads would cost if each dealer booked its own trip."""
    return sum(c for k, s in enumerate(inst.shipments) if s["load_type"] == "goods"
               for c in [solo_cheapest_price(inst, k)[0]] if c is not None)


def margin(inst, k):
    """Platform margin for shipment k's shipper role (settings pricing.margin: farmer/fpo 5 %,
    merchant/input_dealer 15 %). The margin amount IS the platform fee; the driver gets the base."""
    return inst.margin.get(inst.shipments[k].get("shipper_role"), 0.0)


def _cost_mix(inst, route):
    """Fractions of a route's cost: fuel (km x fuel rate), wear (km x wear rate), driver time."""
    veh, cost = inst.vehicles[route["v"]], route["cost"] or 1.0
    fuel = route["km"] * veh.get("fuel_rs_per_km", 0.0)
    wear = route["km"] * veh.get("wear_rs_per_km", 0.0)
    return fuel / cost, wear / cost


def _breakdown(inst, k, base, mix, solo, mode, extra=None):
    """Per-shipper money fields that add up: fuel + driver_time + wear = base; base + platform_fee = price."""
    s, m = inst.shipments[k], margin(inst, k)
    base_rs = round(base)
    price = round(base * (1 + m))           # rounded once, so base == solo gives price == solo price
    fee_rs = price - base_rs
    fuel_rs, wear_rs = round(base * mix[0]), round(base * mix[1])
    solo_price = round(solo * (1 + m)) if solo is not None else None
    return {
        "pricing_mode": mode,
        "order_id": s["order_id"],
        "shipper_role": s.get("shipper_role"),
        "quantity_qtl": s["quantity_qtl"],
        "fuel_rs": fuel_rs, "driver_time_rs": base_rs - fuel_rs - wear_rs, "wear_rs": wear_rs,
        "base_rs": base_rs,
        "share_rs": base_rs,                    # = base: the driver's part (kept for older readers)
        "margin_pct": round(m * 100, 1),
        "platform_fee_rs": fee_rs,
        "price_rs": price,                      # what the shipper pays
        "solo_trip_cost_rs": round(solo) if solo is not None else None,
        "solo_price_rs": solo_price,            # solo trip on the cheapest vehicle x (1 + same margin)
        "solo_rule": "cheapest compatible vehicle",
        "saving_vs_solo_rs": solo_price - price if solo_price is not None else None,
    } | (extra or {}) | _drops(inst, k)


def _floor(inst, k):
    """Minimum fare applies to the price, so on the base it is min_fare / (1 + margin)."""
    return inst.min_fare / (1 + margin(inst, k))


def cost_shares(inst, route, method="distance_weighted", solo=None):
    """Split a route's cost among its shipments. Returns {shipment_id: breakdown}.
    base: distance-weighted (quantity x direct km, summed over drops), each base within
    [min fare / (1 + margin), solo]; a capped shipper's shortfall goes to the uncapped ones on the same
    trip, each still within their own cap (cap_at_solo). price = base x (1 + margin[role]), so the cap
    on the price is solo x (1 + margin) - the same margin on both sides. The margin is the platform
    fee; the driver gets the full trip cost: what the capped shippers can't cover comes out of the
    trip's platform fees, and platform_subsidy_rs reports any gap the fees can't fill.
    `solo` = {k: rupees} overrides the solo prices."""
    ks = route["shipments"]
    trip = route["cost"]
    if not ks:
        return {}
    qty_km = _qty_km(inst, ks)
    if method == "equal":
        weights = {k: 1.0 for k in ks}
    elif method == "marginal":
        weights = {}
        for k in ks:
            without = [n for n in route["nodes"] if inst.node_shipment(n)[0] != k]
            weights[k] = max(trip - route_stats(inst, route["v"], without)["cost"], 1e-6)
    else:  # distance_weighted
        weights = qty_km
    total_w = sum(weights.values()) or 1.0
    solo = {k: solo[k] for k in ks} if solo is not None else {k: solo_cheapest_price(inst, k)[0] for k in ks}
    raw = {k: trip * weights[k] / total_w for k in ks}
    base, gap = cap_at_solo(trip, weights, solo, floor={k: _floor(inst, k) for k in ks})
    mix = _cost_mix(inst, route)
    out = {k: _breakdown(inst, k, base[k], mix, solo[k], "shared_trip", {
        "method": method,
        "direct_km": round(qty_km[k] / inst.shipments[k]["quantity_qtl"], 1) if inst.shipments[k]["quantity_qtl"] else 0.0,
        "weight": round(weights[k], 2),
        "share_pct": round(100 * weights[k] / total_w, 1),
        "share_before_cap_rs": round(raw[k]),
        "capped_at_solo": solo[k] is not None and base[k] >= solo[k] - 0.5 and base[k] < raw[k] - 0.5,
        "min_fare_applied": base[k] > raw[k] + 0.5 and base[k] <= min(_floor(inst, k), solo[k] or 1e12) + 0.5,
    }) for k in ks}
    fees = sum(b["platform_fee_rs"] for b in out.values())
    uncovered = max(round(gap), 0)
    trip_fields = {
        "trip_cost_rs": round(trip),
        "trip_uncovered_rs": uncovered,                       # capped shippers can't cover this much
        "trip_overcollected_rs": max(-round(gap), 0),         # only if the minimum fares alone exceed the trip
        "trip_platform_fee_rs": fees,
        "trip_fee_to_driver_rs": min(uncovered, fees),        # fee used so the driver gets the full trip cost
        "trip_platform_fee_kept_rs": fees - min(uncovered, fees),
        "platform_subsidy_rs": max(uncovered - fees, 0),      # platform pays this on top of its fees
        # the full trip cost (rounding of the bases is absorbed by the platform); more only if over-collected
        "driver_gets_rs": max(round(trip), sum(b["base_rs"] for b in out.values()) + uncovered),
    }
    return {inst.shipments[k]["id"]: b | trip_fields for k, b in out.items()}


def trip_money(shares):
    """Trip-level money from any shipper breakdown of cost_shares (they all carry the same values)."""
    b = next(iter(shares.values()), None)
    keys = ("trip_cost_rs", "trip_uncovered_rs", "trip_platform_fee_rs", "trip_fee_to_driver_rs",
            "trip_platform_fee_kept_rs", "platform_subsidy_rs", "driver_gets_rs")
    if b is None:
        return {k: 0 for k in keys}
    if b["pricing_mode"] == "d1_extra_cost":
        fees = sum(x["platform_fee_rs"] for x in shares.values())
        return {"trip_cost_rs": b["trip_cost_rs"], "trip_uncovered_rs": 0, "trip_platform_fee_rs": fees,
                "trip_fee_to_driver_rs": 0, "trip_platform_fee_kept_rs": fees, "platform_subsidy_rs": 0,
                "driver_gets_rs": sum(x["base_rs"] for x in shares.values())}
    return {k: b[k] for k in keys}


def _qty_km(inst, ks):
    """Distance-weighted weight per shipment: quantity x direct km, summed over its drops."""
    pick = lambda k: inst.shipments[k]["pickup_id"]  # noqa: E731
    return {k: sum(kg / KG_PER_QTL * inst.lkm(pick(k), loc) for loc, kg in inst.drops[k]) for k in ks}


def _drops(inst, k):
    s = inst.shipments[k]
    if len(s["destinations"]) <= 1:
        return {}
    return {"drops": [{"location_id": loc, "quantity_qtl": kg / KG_PER_QTL,
                       "direct_km": round(inst.lkm(s["pickup_id"], loc), 1)} for loc, kg in inst.drops[k]],
            "split_mode": s.get("split_mode", "equal_default")}


def d1_base(extra_share, solo, saving_split, floor):
    """D1-style base: extra-cost share + saving_split x (solo - share), capped at solo, at least the
    floor (never above solo). Returns (base, capped, floored)."""
    raw = extra_share + saving_split * (solo - extra_share) if solo is not None else extra_share
    capped = min(raw, solo) if solo is not None else raw
    base = max(capped, floor)
    base = min(base, solo) if solo is not None else base
    return base, capped < raw - 0.5, base > capped + 0.5


def d1_prices(inst, route, cost_without_loads, solo, saving_split):
    """D1/D3: the driver goes from A to B anyway, so his own trip is not charged.
    extra_cost = cost(route with the loads) - cost(direct A -> B), split by quantity x direct km;
    base = extra_cost_share + saving_split x (solo - extra_cost_share), capped at solo, at least the
    minimum fare; price = base x (1 + margin[role]). The driver gets the bases."""
    ks = route["shipments"]
    if not ks:
        return {}
    extra = max(route["cost"] - cost_without_loads, 0.0)
    w = _qty_km(inst, ks)
    total_w = sum(w.values())
    mix = _cost_mix(inst, route)
    out = {}
    for k in ks:
        share = extra * w[k] / total_w if total_w else extra / len(ks)
        base, capped, floored = d1_base(share, solo[k], saving_split, _floor(inst, k))
        q = inst.shipments[k]["quantity_qtl"]
        out[inst.shipments[k]["id"]] = _breakdown(inst, k, base, mix, solo[k], "d1_extra_cost", {
            "direct_km": round(w[k] / q, 1) if q else 0.0,
            "weight": round(w[k], 2),
            "share_pct": round(100 * w[k] / total_w, 1) if total_w else round(100 / len(ks), 1),
            "trip_cost_rs": round(route["cost"]),
            "cost_without_loads_rs": round(cost_without_loads),
            "extra_cost_rs": round(extra),
            "extra_cost_share_rs": round(share),
            "saving_split": saving_split,
            "capped_at_solo": capped,
            "min_fare_applied": floored,
            "driver_margin_rs": round(base - share),   # over the extra cost this load causes
        })
    return out


def cap_at_solo(trip, weights, solo, floor=0.0):
    """Split `trip` by weight with bounds per shipper: nobody pays more than their solo trip, and
    nobody pays less than `floor` (a number or {k: number}; the minimum fare; never above their solo). Shippers pushed to a
    bound pay exactly it; the rest is split over the others by weight, repeated until nobody is out
    of bounds - so the shares add up to the trip cost.
    Returns ({k: share}, uncovered): uncovered > 0 when even everyone's solo can't pay the trip,
    < 0 when the minimum fares alone already exceed it (then the excess is over-collected)."""
    fl = floor if isinstance(floor, dict) else {k: floor for k in weights}
    hi = {k: solo[k] for k in weights}
    lo = {k: min(fl[k], solo[k]) if solo[k] is not None else fl[k] for k in weights}
    shares, free, remaining = {}, set(weights), trip

    def split():
        w_free = sum(weights[k] for k in free) or 1.0
        return {k: remaining * weights[k] / w_free for k in free}

    while free:                       # 1) caps first: fixing a capped shipper only raises the others
        now = split()
        over = {k for k in free if hi[k] is not None and now[k] > hi[k]}
        if not over:
            break
        for k in over:
            shares[k] = hi[k]
            remaining -= hi[k]
        free -= over
    while free:                       # 2) then floors: fixing one only lowers the others (no new caps)
        now = split()
        under = {k for k in free if now[k] < lo[k]}
        if not under:
            shares |= now
            return shares, 0.0
        for k in under:
            shares[k] = lo[k]
            remaining -= lo[k]
        free -= under
    return shares, remaining
