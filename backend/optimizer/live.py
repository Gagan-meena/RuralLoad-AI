"""Live D3 (N3c): new loads for a trip that is already on the road.

The truck is heading to its next stop; a new load is inserted only AFTER that stop, so the leg it is on
does not change. The agreed stops keep their order and are never moved earlier; each may become later
only within its time window (never later than its deadline, or than its agreed ETA if that was already
past the deadline). A new load's pickup and drop run go in the cheapest positions that:
  - fit the free space all the way from its pickup to its drop (free = capacity - on board), and the
    load is not bigger than the free space now (what the driver sees);
  - keep livestock and other loads apart (never mixed);
  - keep the whole route within `cap_km` (driver-mode trips: A -> B + max detour; plan trips: the agreed
    route + max detour);
  - meet the new load's own window and the vehicle's working hours.
Price: like D1 - the driver goes anyway, so the load pays the extra cost it causes plus a split of its
saving against its solo price (cheapest vehicle), capped at solo, at least the minimum fare. The prices
of loads already on the trip never change.
"""
from .core import KG_PER_QTL, SERVICE_MIN, build_instance
from .pricing import _breakdown, _cost_mix, d1_base, margin, solo_cheapest_price


def _route_km(inst, start_id, locs, end_id):
    pts = [start_id, *locs, end_id]
    return sum(inst.lkm(a, b) for a, b in zip(pts, pts[1:]))


def _drive_min(inst, start_id, locs, end_id):
    pts = [start_id, *locs, end_id]
    return sum(inst.lmin(a, b) for a, b in zip(pts, pts[1:]))


def _walk(inst, seq, nxt, next_clock, end_id, until_min):
    """Arrival minutes for seq[nxt+1:] from the next stop (reached at next_clock): drive, 15 min per stop,
    wait for `lb`; None if a stop is after its `hi` or the vehicle gets home after its working hours."""
    c, etas = next_clock, [None] * len(seq)
    etas[nxt] = next_clock
    for j in range(nxt + 1, len(seq)):
        c = max(c + SERVICE_MIN + inst.lmin(seq[j - 1]["location_id"], seq[j]["location_id"]), seq[j]["lb"])
        if c > seq[j]["hi"] + 1e-6:
            return None
        etas[j] = c
    if c + SERVICE_MIN + inst.lmin(seq[-1]["location_id"], end_id) > until_min + 1e-6:
        return None
    return etas


def more_loads(scenario, day, vehicle_id, stops, nxt, next_clock, start_id, end_id, open_ids, cap_km,
               solo_split):
    """Loads that can join the trip now. `stops` = the trip's stops (agreed order), `nxt` = index of the stop
    the truck is heading to (None: no stop left -> nothing offered), `next_clock` = its arrival (minutes
    after midnight). Returns on-board / free space, offered loads (cheapest insertion, price, new stops)
    and excluded loads with a reason."""
    trip_ids = {st["shipment_id"] for st in stops}
    inst = build_instance(scenario, day, shipment_ids=set(open_ids) | trip_ids, extra_locations=(start_id, end_id))
    v = next(i for i, x in enumerate(inst.vehicles) if x["id"] == vehicle_id)
    veh = inst.vehicles[v]
    by_id = {s["id"]: s for s in inst.shipments}
    kidx = {s["id"]: k for k, s in enumerate(inst.shipments)}
    cap = veh["capacity_qtl"]

    done = stops[:nxt] if nxt is not None else stops
    on_board = round(sum(st["quantity_qtl"] * (1 if st["action"] == "pickup" else -1) for st in done), 2)
    free = round(cap - on_board, 2)
    load_after, run = [], 0.0                      # qtl on board after each agreed stop
    for st in stops:
        run += st["quantity_qtl"] * (1 if st["action"] == "pickup" else -1)
        load_after.append(run)
    livestock_trip = any(by_id[sid]["load_type"] == "livestock" for sid in trip_ids if sid in by_id)
    old_locs = [st["location_id"] for st in stops]
    old_km = _route_km(inst, start_id, old_locs, end_id)
    old_min = _drive_min(inst, start_id, old_locs, end_id)
    agreed = [st | {"lb": st["eta_min"] if st.get("eta_min") is not None else 0,
                    "hi": max(by_id[st["shipment_id"]]["deadline_min"] if st["shipment_id"] in by_id else 1e9,
                              st.get("eta_min") or 0)} for st in stops]
    out = {"capacity_qtl": cap, "on_board_qtl": on_board, "free_capacity_qtl": free,
           "route_km": round(old_km, 1), "cap_km": round(cap_km, 1), "loads": [], "excluded": []}
    if nxt is None:
        out["note"] = "No stop left before the end of the trip"
        return out

    for sid in open_ids:
        if sid in trip_ids or sid not in kidx:
            continue
        k, s = kidx[sid], by_id[sid]
        why = None
        if not inst.compatible(v, k):
            why = "livestock needs a livestock vehicle with space" if s["load_type"] == "livestock" \
                else "heavier than the vehicle"
        elif (s["load_type"] == "livestock") != livestock_trip and trip_ids:
            why = "livestock is never mixed with other loads"
        elif s["quantity_qtl"] > free + 1e-9:
            why = f"needs {s['quantity_qtl']} qtl, only {free} qtl free"
        if why:
            out["excluded"].append({"shipment_id": sid, "reason": why})
            continue
        pick = {"shipment_id": sid, "action": "pickup", "location_id": s["pickup_id"],
                "quantity_qtl": s["quantity_qtl"], "lb": s["ready_min"], "hi": s["deadline_min"]}
        drops = [{"shipment_id": sid, "action": "drop", "location_id": loc, "quantity_qtl": kg / KG_PER_QTL,
                  "lb": s["ready_min"], "hi": s["deadline_min"]} for loc, kg in inst.drops[k]]
        best = None
        for p in range(nxt + 1, len(stops) + 1):
            for q in range(p, len(stops) + 1):
                if any(load_after[i] + s["quantity_qtl"] > cap + 1e-9 for i in range(p - 1, q)):
                    break                          # q further only adds more stops with this load on board
                seq = agreed[:p] + [pick] + agreed[p:q] + drops + agreed[q:]
                locs = [x["location_id"] for x in seq]
                km = _route_km(inst, start_id, locs, end_id)
                if km > cap_km + 1e-6:
                    continue
                etas = _walk(inst, seq, nxt, next_clock, end_id, veh["available_to_min"])
                if etas is None:
                    continue
                dkm, dmin = km - old_km, _drive_min(inst, start_id, locs, end_id) - old_min
                cost = dkm * veh["rs_per_km"] + dmin * veh["rs_per_min"]
                if best is None or cost < best[0]:
                    best = (cost, dkm, dmin, seq, etas, km)
        if best is None:
            out["excluded"].append({"shipment_id": sid, "reason": "no place on the remaining route "
                                                                   "(time windows or the detour limit)"})
            continue
        cost, dkm, dmin, seq, etas, km = best
        solo = solo_cheapest_price(inst, k)[0]
        base, _, floored = d1_base(max(cost, 0.0), solo, solo_split, inst.min_fare / (1 + margin(inst, k)))
        share = _breakdown(inst, k, base, _cost_mix(inst, {"v": v, "km": max(dkm, 0.0), "cost": max(cost, 1.0)}),
                           solo, "d1_extra_cost", {"extra_cost_rs": round(cost), "extra_km": round(dkm, 1),
                                                   "added_during_ride": True, "min_fare_applied": floored})
        new_stops = [{f: x[f] for f in ("shipment_id", "action", "location_id", "quantity_qtl")}
                     | {"eta_min": round(etas[i]) if etas[i] is not None and i > nxt else x.get("eta_min")}
                     for i, x in enumerate(seq)]
        out["loads"].append({
            "shipment_id": sid, "order_id": s["order_id"], "load_type": s["load_type"], "commodity": s["commodity"],
            "quantity_qtl": s["quantity_qtl"], "pickup_id": s["pickup_id"], "destinations": s["destinations"],
            "ready_min": s["ready_min"], "deadline_min": s["deadline_min"],
            "extra_km": round(dkm, 1), "extra_min": round(dmin), "extra_cost_rs": round(cost),
            "route_km_after": round(km, 1),
            "earnings_rs": share["base_rs"], "price_rs": share["price_rs"],
            "platform_fee_rs": share["platform_fee_rs"], "solo_price_rs": share["solo_price_rs"],
            "share": share, "stops": new_stops})
    out["loads"].sort(key=lambda x: -(x["earnings_rs"] - x["extra_cost_rs"]))
    return out
