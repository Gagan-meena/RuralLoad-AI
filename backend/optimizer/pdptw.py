"""Pickup and delivery with time windows (PDPTW) in Google OR-Tools.

Each shipment is a pickup/drop pair on one vehicle, pickup first; the drop of a multi-drop shipment
is a drop run (see core.py). Constraints: vehicle capacity (kg), time
windows (minutes after midnight), compatibility (weight; livestock only on livestock vehicles with
enough space units), livestock space (centi-units) and the livestock rule from settings.json:
livestock is never on board together with produce or goods.
Unserved shipments are allowed with a penalty, perishable ones penalised more.
Objective: minimise running cost (fuel + wear per km, driver time per minute, in paise) + penalties.
"""
from ortools.constraint_solver import pywrapcp, routing_enums_pb2

from .core import stops_from_nodes, summarize

PENALTY_RS = 50_000          # leaving a shipment unserved
PERISHABLE_FACTOR = 2        # perishable produce counts double
HORIZON_MIN = 24 * 60


def solve(inst, time_limit_s=10, fixed=None, penalty_rs=None, max_route_km=None, initial_routes=None, banned=None):
    """Optimise one day. `fixed` = {shipment_index: vehicle_index} forces assignments (re-planning).
    A vehicle with fixed shipments is locked: it carries only those, so an accepted trip never
    gains stops its transporter did not agree to. `penalty_rs` = {shipment_index: rupees} replaces
    the unserved penalty (driver modes: a load's price, so it is taken only when it pays its way).
    Each vehicle ends at its end node (home, or `end_id` for a driver heading somewhere).
    `max_route_km` = {vehicle_index: km} caps a route's total length (driver modes: direct km + detour).
    `initial_routes` = {vehicle_index: [node, ...]}: known-feasible routes (accepted trips). Used only when the
    first-solution heuristic finds nothing - it can fail to rebuild a pinned multi-stop trip with tight windows.
    `banned` = {shipment_index: {vehicle_index}}: that vehicle never carries that load (the driver said no)."""
    V, ships = inst.V, inst.shipments
    n_nodes = 2 * V + 2 * len(ships)
    manager = pywrapcp.RoutingIndexManager(n_nodes, V, list(range(V)), [inst.end_node(v) for v in range(V)])
    routing = pywrapcp.RoutingModel(manager)

    # Cost per vehicle: km x rs_per_km + minutes x rs_per_min, in paise for integer arithmetic.
    for v, veh in enumerate(inst.vehicles):
        def cost_cb(i, j, rkm=veh["rs_per_km"], rmin=veh["rs_per_min"]):
            a, b = manager.IndexToNode(i), manager.IndexToNode(j)
            return int(round((inst.km[a][b] * rkm + inst.minutes[a][b] * rmin) * 100))
        routing.SetArcCostEvaluatorOfVehicle(routing.RegisterTransitCallback(cost_cb), v)

    def per_shipment(amount):
        def cb(i):
            k, sign = inst.node_shipment(manager.IndexToNode(i))
            return 0 if k is None else sign * amount(ships[k])
        return routing.RegisterUnaryTransitCallback(cb)

    # Capacity in kilograms.
    routing.AddDimensionWithVehicleCapacity(
        per_shipment(lambda s: round(s["quantity_qtl"] * 100)), 0,
        [int(round(veh["capacity_qtl"] * 100)) for veh in inst.vehicles], True, "Capacity")

    if max_route_km:   # route length in 0.1 km units
        def km_cb(i, j):
            return int(round(inst.km[manager.IndexToNode(i)][manager.IndexToNode(j)] * 10))
        routing.AddDimensionWithVehicleCapacity(
            routing.RegisterTransitCallback(km_cb), 0,
            [int(max_route_km.get(v, 1e6) * 10) for v in range(V)], True, "Distance")

    # Livestock: space units on board, and never together with produce/goods (checked at each pickup).
    if any(s["load_type"] == "livestock" for s in ships):
        routing.AddDimensionWithVehicleCapacity(
            per_shipment(lambda s: round(s["livestock_units"] * 100)), 0,
            [int(round(veh["max_livestock_units"] * 100)) for veh in inst.vehicles], True, "Livestock")
        routing.AddDimension(per_shipment(lambda s: int(s["load_type"] != "livestock")), 0, len(ships), True, "Freight")
        animals, freight = routing.GetDimensionOrDie("Livestock"), routing.GetDimensionOrDie("Freight")
        for k, s in enumerate(ships):
            p = manager.NodeToIndex(inst.pickup_node(k))
            if s["load_type"] == "livestock":
                freight.CumulVar(p).SetRange(0, 0)   # nothing else on board when animals are loaded
            else:
                animals.CumulVar(p).SetRange(0, 0)   # no animals on board when goods are loaded

    # Time in minutes: service at the node being left + travel (incl. the inside of a drop run), per
    # vehicle: travel x the factor at its departure hour x (1 + buffer) when a traffic factor is in force.
    def time_cb_for(v):
        def time_cb(i, j):
            a, b = manager.IndexToNode(i), manager.IndexToNode(j)
            return int(round(inst.plan_minutes(v, a, b))) + inst.service_min(a)
        return routing.RegisterTransitCallback(time_cb)
    routing.AddDimensionWithVehicleTransits([time_cb_for(v) for v in range(V)], 600, HORIZON_MIN, False, "Time")
    time = routing.GetDimensionOrDie("Time")
    for v, veh in enumerate(inst.vehicles):
        time.CumulVar(routing.Start(v)).SetRange(veh["available_from_min"], veh["available_to_min"])
        time.CumulVar(routing.End(v)).SetRange(veh["available_from_min"], veh["available_to_min"])

    solver = routing.solver()
    locked = set(fixed.values()) if fixed else set()
    no_go = banned or {}   # {shipment: vehicles that said no}; `banned` is reused below for the per-load list
    for k, s in enumerate(ships):
        p = manager.NodeToIndex(inst.pickup_node(k))
        d = manager.NodeToIndex(inst.drop_node(k))
        routing.AddPickupAndDelivery(p, d)
        solver.Add(routing.VehicleVar(p) == routing.VehicleVar(d))
        solver.Add(time.CumulVar(p) <= time.CumulVar(d))
        time.CumulVar(p).SetRange(s["ready_min"], s["deadline_min"])
        lo, hi = inst.drop_window(k)
        time.CumulVar(d).SetRange(lo, max(lo, hi))
        allowed = [v for v in range(V) if inst.compatible(v, k) and v not in locked
                   and v not in no_go.get(k, ())]
        if fixed and k in fixed:
            allowed = [fixed[k]]
        banned = [v for v in range(V) if v not in allowed]
        if banned:
            routing.VehicleVar(p).RemoveValues(banned)
            routing.VehicleVar(d).RemoveValues(banned)
        penalty = int(round(penalty_rs[k] * 100)) if penalty_rs is not None else \
            PENALTY_RS * 100 * (PERISHABLE_FACTOR if s["perishable"] else 1)
        if not (fixed and k in fixed):
            routing.AddDisjunction([p], penalty)
            routing.AddDisjunction([d], penalty)
            solver.Add(routing.ActiveVar(p) == routing.ActiveVar(d))

    params = pywrapcp.DefaultRoutingSearchParameters()
    params.first_solution_strategy = routing_enums_pb2.FirstSolutionStrategy.PARALLEL_CHEAPEST_INSERTION
    params.local_search_metaheuristic = routing_enums_pb2.LocalSearchMetaheuristic.GUIDED_LOCAL_SEARCH
    params.time_limit.seconds = int(time_limit_s)
    sol = routing.SolveWithParameters(params)
    if sol is None and initial_routes:
        start = routing.ReadAssignmentFromRoutes(
            [[manager.NodeToIndex(n) for n in initial_routes.get(v, [])] for v in range(V)], True)
        if start is not None:
            sol = routing.SolveFromAssignmentWithParameters(start, params)
    if sol is None:
        raise RuntimeError("No feasible plan found")

    routes, served = [], set()
    for v in range(V):
        idx = sol.Value(routing.NextVar(routing.Start(v)))
        nodes, etas = [], []
        while not routing.IsEnd(idx):
            node = manager.IndexToNode(idx)
            nodes.append(node)
            etas.append(sol.Min(time.CumulVar(idx)))
            served.add(inst.node_shipment(node)[0])
            idx = sol.Value(routing.NextVar(idx))
        if nodes:
            ks = list(dict.fromkeys(inst.node_shipment(n)[0] for n in nodes))
            routes.append({"v": v, "nodes": nodes, "shipments": ks, "stops": stops_from_nodes(inst, nodes, etas, v=v)})
    unserved = [k for k in range(len(ships)) if k not in served]
    return routes, unserved, summarize(inst, routes, unserved, "ortools")
