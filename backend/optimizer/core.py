"""Shared building blocks: a day's problem instance, route metrics and cost sharing.

Node layout of an Instance (K shipments):
    0 .. V-1             start node per vehicle (its home)
    V + 2k, V + 2k + 1   pickup and drop node of shipment k
    V + 2K + v           end node of vehicle v: its `end_id` (D1/D3: the driver's destination), else home

S1 multi-drop: the drop node of a shipment with several destinations is a *drop run*: the vehicle
visits the destinations back to back in the shortest order from the pickup. Its internal travel is
added to the node's outgoing arcs, its unloading time to its service time, and its time window ends
early enough for the last drop to meet the deadline. The pack has no per-drop quantity, so the load
is split equally over the destinations unless `drop_quantities_qtl` is given.

Loads inside the solver are integer kilograms (1 qtl = 100 kg); livestock space is integer
centi-units (1 cow = 100). Running cost of a vehicle = km x rs_per_km + driving minutes x rs_per_min,
with both rates derived from settings.json when the data pack is loaded.
"""
import re
from dataclasses import dataclass, field
from itertools import permutations

from .distances import matrices

SERVICE_MIN = 15  # loading or unloading time at each stop
KG_PER_QTL = 100


@dataclass
class Instance:
    day: str
    vehicles: list
    shipments: list
    locations: dict
    loc_ids: list = field(default_factory=list)     # unique locations used today
    loc_km: list = field(default_factory=list)      # matrices between those locations
    loc_min: list = field(default_factory=list)
    drops: list = field(default_factory=list)       # per shipment: [(location_id, kg), ...] in visiting order
    km: list = field(default_factory=list)          # node matrices used by the solver
    minutes: list = field(default_factory=list)
    time_source: str = "straight_line"             # "osrm" when the matrices came from OSRM
    hour_factor: dict = field(default_factory=dict)  # real Delhivery actual/OSRM factor by start hour
    traffic_mode: str = "off"                        # fallback only: "demo" or "off" (settings.json)
    demo_factors: dict = field(default_factory=dict)  # settings.json traffic_demo_factors
    buffer: float = 0.0                              # traffic_buffer_pct / 100, planner only
    _solo: dict = field(default_factory=dict, repr=False)
    _pf: dict = field(default_factory=dict, repr=False)
    min_fare: float = 0.0                            # settings pricing.min_fare_rs
    margin: dict = field(default_factory=dict)       # settings pricing.margin by shipper role

    @property
    def timed(self):
        """Is a time-of-day factor in force? One source per ETA, never stacked: the real Delhivery
        start-hour factor on OSRM times, or the demo factors on the straight-line fallback."""
        if self.time_source == "osrm":
            return bool(self.hour_factor)
        return self.traffic_mode == "demo" and bool(self.demo_factors)

    def _is_mandi(self, loc_id):
        return loc_id is not None and self.locations.get(loc_id, {}).get("type") == "mandi"

    def leg_factor(self, start_min, a=None, b=None):
        """Travel-time factor for a leg a -> b starting at `start_min` (1.0 when none applies)."""
        if not self.timed:
            return 1.0
        h = int(start_min // 60) % 24
        if self.time_source == "osrm":
            return self.hour_factor[h]
        out = self.demo_factors.get("other", 1.0)
        for key, f in self.demo_factors.items():
            m = re.fullmatch(r"(near_mandi_)?(\d\d)-(\d\d)", key)
            if m and int(m[2]) <= h < int(m[3]) and (not m[1] or self._is_mandi(a) or self._is_mandi(b)):
                out = max(out, f)
        return out

    def plan_factors(self, v):
        """(plain, touching a mandi) factor the solver uses for vehicle v on every arc: the average
        factor over its working hours (available_from .. available_to, 15-min steps) x (1 + buffer).
        Real ETAs (timed_walk) use each leg's own start hour, so a leg in the peak can run late."""
        if v not in self._pf:
            if not self.timed:
                self._pf[v] = (1.0, 1.0)
            else:
                veh, buf = self.vehicles[v], 1 + self.buffer
                ts = range(int(veh["available_from_min"]), max(int(veh["available_to_min"]), int(veh["available_from_min"]) + 1), 15)
                mandi = next((l for l in self.loc_ids if self._is_mandi(l)), None)
                avg = lambda b: sum(self.leg_factor(t, None, b) for t in ts) / len(ts)  # noqa: E731
                self._pf[v] = (avg(None) * buf, avg(mandi) * buf)
        return self._pf[v]

    def plan_minutes(self, v, i, j):
        """Planned travel minutes node i -> node j for vehicle v."""
        plain, mandi = self.plan_factors(v)
        touch = self._is_mandi(self.node_exit(i)) or self._is_mandi(self.node_location(j))
        return self.minutes[i][j] * (mandi if touch else plain)

    @property
    def K(self):
        return len(self.shipments)

    def end_node(self, v):
        return self.V + 2 * self.K + v

    def end_location(self, v):
        veh = self.vehicles[v]
        return veh.get("end_id") or veh["home_id"]

    @property
    def V(self):
        return len(self.vehicles)

    def pickup_node(self, k):
        return self.V + 2 * k

    def drop_node(self, k):
        return self.V + 2 * k + 1

    def node_shipment(self, node):
        """(shipment index, +1 pickup / -1 drop) or (None, 0) for a start or end node."""
        if node < self.V or node >= self.V + 2 * self.K:
            return None, 0
        k, is_drop = divmod(node - self.V, 2)
        return k, (-1 if is_drop else 1)

    def node_location(self, node):
        """Where the vehicle arrives at this node (first destination for a drop run)."""
        k, sign = self.node_shipment(node)
        if k is None:
            return self.vehicles[node]["home_id"] if node < self.V else self.end_location(node - self.V - 2 * self.K)
        return self.shipments[k]["pickup_id"] if sign > 0 else self.drops[k][0][0]

    def node_exit(self, node):
        """Where the vehicle leaves this node from (last destination for a drop run)."""
        k, sign = self.node_shipment(node)
        return self.drops[k][-1][0] if sign < 0 else self.node_location(node)

    def lkm(self, a, b):
        return self.loc_km[self._li[a]][self._li[b]]

    def lmin(self, a, b):
        return self.loc_min[self._li[a]][self._li[b]]

    def compatible(self, v, k):
        """Fits the vehicle by weight; livestock only on livestock vehicles with enough space units."""
        veh, s = self.vehicles[v], self.shipments[k]
        if s["quantity_qtl"] > veh["capacity_qtl"] + 1e-9:
            return False
        if s["load_type"] == "livestock":
            return veh["allows_livestock"] and s["livestock_units"] <= veh["max_livestock_units"] + 1e-9
        return True

    def service_min(self, node):
        """Time spent at a node before driving on: loading, or unloading at every drop of a run."""
        k, sign = self.node_shipment(node)
        if k is None:
            return 0
        return SERVICE_MIN * (len(self.drops[k]) if sign < 0 else 1)

    def run_inside(self, k):
        """(km, driving minutes) between the first and last destination of shipment k's drop run."""
        seq = [d for d, _ in self.drops[k]]
        return (sum(self.lkm(a, b) for a, b in zip(seq, seq[1:])),
                sum(self.lmin(a, b) for a, b in zip(seq, seq[1:])))

    def drop_window(self, k):
        """Arrival window at the first drop so the last drop still meets the deadline."""
        s = self.shipments[k]
        _, inside_min = self.run_inside(k)
        worst = max((max(self.plan_factors(v)) for v in range(self.V)), default=1.0)
        return s["ready_min"], int(s["deadline_min"] - SERVICE_MIN * (len(self.drops[k]) - 1) - inside_min * worst)


def _drop_plan(s, start, lkm):
    """Destinations in the shortest order from `start`, each with its kilograms."""
    total_kg = round(s["quantity_qtl"] * KG_PER_QTL)
    dests = s["destinations"]
    if s.get("drop_quantities_qtl"):
        kg = dict(zip(dests, (round(q * KG_PER_QTL) for q in s["drop_quantities_qtl"])))
    else:
        base, extra = divmod(total_kg, len(dests))
        kg = {d: base + (1 if i < extra else 0) for i, d in enumerate(dests)}
    if len(dests) > 1:
        dests = min(permutations(dests), key=lambda o: sum(lkm(a, b) for a, b in zip((start, *o), o)))
    return [(d, kg[d]) for d in dests]


def build_instance(scenario, day, vehicle_ids=None, shipment_ids=None, extra_locations=()):
    locs = {l["id"]: l for l in scenario["locations"]}
    vehicles = [v for v in scenario["vehicles"] if vehicle_ids is None or v["id"] in vehicle_ids]
    shipments = [s for s in scenario["shipments"] if s["day"] == day
                 and (shipment_ids is None or s["id"] in shipment_ids)]
    inst = Instance(day, vehicles, shipments, locs)
    used = [v["home_id"] for v in vehicles] + [v["end_id"] for v in vehicles if v.get("end_id")] \
        + [x for s in shipments for x in (s["pickup_id"], *s["destinations"])] + list(extra_locations)
    inst.loc_ids = list(dict.fromkeys(used))
    inst._li = {lid: i for i, lid in enumerate(inst.loc_ids)}
    inst.loc_km, inst.loc_min, inst.time_source = matrices(
        [(locs[i]["lat"], locs[i]["lon"]) for i in inst.loc_ids], scenario["routing"])
    inst.hour_factor = scenario["routing"].get("osrm_hour_factor", {})
    inst.traffic_mode = scenario["routing"].get("traffic_mode", "off")
    inst.demo_factors = scenario["routing"].get("demo_factors", {})
    inst.buffer = scenario["routing"].get("buffer_pct", 0) / 100
    inst.min_fare = scenario.get("pricing", {}).get("min_fare_rs", 0)
    inst.margin = scenario.get("pricing", {}).get("margin", {})
    inst.drops = [_drop_plan(s, s["pickup_id"], inst.lkm) for s in shipments]

    n = 2 * inst.V + 2 * len(shipments)
    inside = [inst.run_inside(k) for k in range(len(shipments))]
    entry = [inst.node_location(i) for i in range(n)]
    exit_ = [inst.node_exit(i) for i in range(n)]
    extra = [inside[inst.node_shipment(i)[0]] if inst.node_shipment(i)[1] < 0 else (0.0, 0.0) for i in range(n)]
    inst.km = [[0.0 if i == j else inst.lkm(exit_[i], entry[j]) + extra[i][0] for j in range(n)] for i in range(n)]
    inst.minutes = [[0.0 if i == j else inst.lmin(exit_[i], entry[j]) + extra[i][1] for j in range(n)]
                    for i in range(n)]
    return inst


def _physical_stops(inst, nodes):
    """One stop per pickup and per destination of a drop run, with the quantity handled there."""
    out = []
    for i, n in enumerate(nodes):
        k, sign = inst.node_shipment(n)
        s = inst.shipments[k]
        if sign > 0:
            out.append({"k": k, "node_i": i, "shipment_id": s["id"], "action": "pickup",
                        "location_id": s["pickup_id"], "quantity_qtl": s["quantity_qtl"]})
            continue
        for loc, kg in inst.drops[k]:
            out.append({"k": k, "node_i": i, "shipment_id": s["id"], "action": "drop",
                        "location_id": loc, "quantity_qtl": kg / KG_PER_QTL})
    return out


def timed_walk(inst, v, nodes):
    """Drive the route with each leg's start-hour factor. Leaves home just in time for the first
    pickup (not before the vehicle is available; exactly at available_from_min when the vehicle has
    `fixed_start`, as in driver modes), waits for ready times, 15 min service per stop.
    Returns (stops with eta_min, driving minutes per leg including the run to the end)."""
    veh, home = inst.vehicles[v], inst.vehicles[v]["home_id"]
    stops = _physical_stops(inst, nodes)
    first = stops[0]
    ready = inst.shipments[first["k"]]["ready_min"]
    base = inst.lmin(home, first["location_id"])
    t = veh["available_from_min"] if veh.get("fixed_start") else \
        max(veh["available_from_min"], ready - base * inst.leg_factor(max(ready - base, 0), home, first["location_id"]))
    prev, legs = home, []
    for st in stops:
        m = inst.lmin(prev, st["location_id"]) * inst.leg_factor(t, prev, st["location_id"])
        legs.append(m)
        t += m
        if st["action"] == "pickup":
            t = max(t, inst.shipments[st["k"]]["ready_min"])
        st["eta_min"] = round(t)
        t += SERVICE_MIN
        prev = st["location_id"]
    legs.append(inst.lmin(prev, inst.end_location(v)) * inst.leg_factor(t, prev, inst.end_location(v)))
    return stops, legs


def stops_from_nodes(inst, nodes, etas=None, v=None):
    """Physical stops for a route given as node indices: a drop run becomes one stop per destination.
    Each stop carries the quantity loaded or unloaded there and its ETA when known. With OSRM times
    (and the vehicle given) ETAs come from timed_walk, i.e. with the start-hour factor per leg; without
    ETAs from the caller (solo baseline) they come from timed_walk too."""
    if v is not None and nodes and (inst.timed or etas is None):   # walk the route with the hourly factor
        stops = timed_walk(inst, v, nodes)[0]
    else:
        stops = _physical_stops(inst, nodes)
        prev_i, prev_loc, t = None, None, None
        for st in stops:
            if st["node_i"] != prev_i:      # first stop of a node: the solver's / caller's ETA
                t = etas[st["node_i"]] if etas else None
            elif t is not None:             # next destination of the same drop run
                t = round(t + SERVICE_MIN + inst.lmin(prev_loc, st["location_id"]))
            st["eta_min"] = t
            prev_i, prev_loc = st["node_i"], st["location_id"]
    return [{k: st[k] for k in ("shipment_id", "action", "location_id", "quantity_qtl", "eta_min")} for st in stops]


def route_stats(inst, v, nodes):
    """Distance, driving time, cost and load profile of one vehicle route. `nodes` excludes home.
    Driving time includes the start-hour factor on OSRM times (timed_walk)."""
    veh = inst.vehicles[v]
    home = veh["home_id"]
    phys = _physical_stops(inst, nodes)
    path = [(home, 0)]
    for st in phys:
        kg = round(st["quantity_qtl"] * KG_PER_QTL)
        path.append((st["location_id"], kg if st["action"] == "pickup" else -kg))
    path.append((inst.end_location(v), 0))
    timed = timed_walk(inst, v, nodes)[1] if inst.timed and nodes else None
    if inst.timed and not nodes:   # straight from start to end (driver modes: the trip without loads)
        timed = [inst.lmin(home, inst.end_location(v))
                 * inst.leg_factor(veh["available_from_min"], home, inst.end_location(v))]
    load_kg, km, drive_min, empty_km, load_km = 0, 0.0, 0.0, 0.0, 0.0
    for i, ((a, delta), (b, _)) in enumerate(zip(path, path[1:])):
        load_kg += delta
        d = inst.lkm(a, b)
        km += d
        drive_min += timed[i] if timed else inst.lmin(a, b)
        load_km += load_kg / KG_PER_QTL * d
        if load_kg == 0:
            empty_km += d
    return {"vehicle_id": veh["id"], "km": km, "drive_min": drive_min, "empty_km": empty_km,
            "load_km": load_km, "capacity_km": veh["capacity_qtl"] * km,
            "cost": km * veh["rs_per_km"] + drive_min * veh["rs_per_min"]}


def summarize(inst, routes, unserved, method):
    """routes: list of {"v": vehicle index, "nodes": [...], "shipments": [k, ...], ...}."""
    totals = {"km": 0.0, "empty_km": 0.0, "load_km": 0.0, "capacity_km": 0.0, "cost": 0.0, "drive_min": 0.0}
    for r in routes:
        st = route_stats(inst, r["v"], r["nodes"])
        r.update(st)
        for key in totals:
            totals[key] += st[key]
    served = [k for r in routes for k in r["shipments"]]
    qtl = sum(inst.shipments[k]["quantity_qtl"] for k in served)
    deadline = {s["id"]: s["deadline_min"] for s in inst.shipments}
    late = {st["shipment_id"] for r in routes for st in r.get("stops", [])
            if st.get("eta_min") is not None and st["eta_min"] > deadline[st["shipment_id"]] + 1}

    def count(ks, load_type):
        return sum(1 for k in ks if inst.shipments[k]["load_type"] == load_type)
    every = range(len(inst.shipments))
    return {
        "method": method,
        "day": inst.day,
        "requests": len(inst.shipments),
        "served": len(served),
        "unserved": len(unserved),
        "late": len(late),   # served, but a stop's real ETA is after the deadline
        "fulfillment_rate": round(len(served) / max(len(inst.shipments), 1), 3),
        "vehicles_used": sum(1 for r in routes if r["nodes"]),
        "total_km": round(totals["km"], 1),
        "empty_km": round(totals["empty_km"], 1),
        "empty_share": round(totals["empty_km"] / totals["km"], 3) if totals["km"] else 0.0,
        "utilization": round(totals["load_km"] / totals["capacity_km"], 3) if totals["capacity_km"] else 0.0,
        "driving_hours": round(totals["drive_min"] / 60, 1),
        "total_cost_rs": round(totals["cost"]),
        "quintals_moved": round(qtl, 1),
        "return_loads_requested": count(every, "goods"),
        "return_loads_served": count(served, "goods"),
        "livestock_requested": count(every, "livestock"),
        "livestock_served": count(served, "livestock"),
        "multi_drop_requested": sum(1 for s in inst.shipments if len(s["destinations"]) > 1),
        "multi_drop_served": sum(1 for k in served if len(inst.shipments[k]["destinations"]) > 1),
        "cost_per_quintal_rs": round(totals["cost"] / qtl, 2) if qtl else None,
    }


def path_cost(inst, v, nodes):
    """Cost of start -> nodes -> end for vehicle v."""
    return route_stats(inst, v, nodes)["cost"]
