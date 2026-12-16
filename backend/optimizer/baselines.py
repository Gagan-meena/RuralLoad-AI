"""Baselines to compare the optimizer against.

solo: every shipment books its own trip on the cheapest compatible vehicle that meets its time
      window (home -> pickup -> drop(s) -> home), fleet size ignored. Same definition as the price cap.
solo_nearest: reference only - the nearest compatible vehicle (often a tractor-trolley).
fcfs: first come, first served; requests in order of ready time go to the first
      vehicle (by id) that can still do them one at a time; no pooling.
"""
from .core import stops_from_nodes, summarize
from .pricing import solo_cheapest_price, solo_on_time


def solo(inst):
    """Every shipment alone on its cheapest compatible vehicle that meets its time window with the
    same planned travel times as OR-Tools (pricing.solo_cheapest_price); unserved if none can."""
    routes, unserved = [], []
    for k in range(len(inst.shipments)):
        _, v, nodes, on_time = solo_cheapest_price(inst, k, with_timing=True)
        if v is None or not on_time:
            unserved.append(k)
            continue
        routes.append({"v": v, "nodes": nodes, "shipments": [k], "stops": stops_from_nodes(inst, nodes, v=v)})
    return routes, unserved, summarize(inst, routes, unserved, "solo")


def solo_nearest(inst):
    """Reference only (eval): every shipment alone on the NEAREST compatible vehicle that meets its
    time window (often a tractor-trolley). Not used for any price, cap or saving."""
    routes, unserved = [], []
    for k in range(len(inst.shipments)):
        nodes = [inst.pickup_node(k), inst.drop_node(k)]
        cands = [v for v in range(inst.V) if inst.compatible(v, k) and solo_on_time(inst, v, k)]
        if not cands:
            unserved.append(k)
            continue
        v = min(cands, key=lambda v: inst.km[v][nodes[0]])
        routes.append({"v": v, "nodes": nodes, "shipments": [k], "stops": stops_from_nodes(inst, nodes, v=v)})
    return routes, unserved, summarize(inst, routes, unserved, "solo_nearest")


def fcfs(inst):
    V = inst.V
    pos = list(range(V))  # current node of each vehicle
    clock = [veh["available_from_min"] for veh in inst.vehicles]
    plan = {v: [] for v in range(V)}
    etas = {v: [] for v in range(V)}
    order = {v: [] for v in range(V)}
    unserved = []
    for k in sorted(range(len(inst.shipments)), key=lambda k: inst.shipments[k]["ready_min"]):
        s = inst.shipments[k]
        p, d = inst.pickup_node(k), inst.drop_node(k)
        for v in range(V):
            if not inst.compatible(v, k):
                continue
            t_pick = max(clock[v] + inst.plan_minutes(v, pos[v], p), s["ready_min"])
            t_drop = t_pick + inst.service_min(p) + inst.plan_minutes(v, p, d)
            back = t_drop + inst.service_min(d) + inst.plan_minutes(v, d, inst.end_node(v))
            if t_pick <= s["deadline_min"] and t_drop <= inst.drop_window(k)[1] \
                    and back <= inst.vehicles[v]["available_to_min"]:
                plan[v] += [p, d]
                etas[v] += [round(t_pick), round(t_drop)]
                order[v].append(k)
                pos[v], clock[v] = d, t_drop + inst.service_min(d)
                break
        else:
            unserved.append(k)
    routes = [{"v": v, "nodes": nodes, "shipments": order[v], "stops": stops_from_nodes(inst, nodes, etas[v], v=v)}
              for v, nodes in plan.items() if nodes]
    return routes, unserved, summarize(inst, routes, unserved, "fcfs")
