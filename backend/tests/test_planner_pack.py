"""V1: the planner on pack data – livestock rules, multi-drop runs, cost consistency, orders."""
import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.pack import load_pack
from optimizer import baselines, pdptw
from optimizer.core import build_instance

SC = load_pack()
SC_OFF = SC | {"routing": SC["routing"] | {"traffic_mode": "off"}}   # structure tests: no time-of-day factor
LIVESTOCK_DAYS = sorted({s["day"] for s in SC["shipments"] if s["load_type"] == "livestock"})


def walk(inst, route):
    """Replay a route's physical stops: yields (stop, on_board dict shipment -> qtl) after each stop."""
    by_id = {s["id"]: s for s in inst.shipments}
    on = {}
    for st in route["stops"]:
        q = st["quantity_qtl"] if st["action"] == "pickup" else -st["quantity_qtl"]
        on[st["shipment_id"]] = round(on.get(st["shipment_id"], 0) + q, 2)
        if on[st["shipment_id"]] <= 0.001:
            del on[st["shipment_id"]]
        yield st, {sid: (q, by_id[sid]) for sid, q in on.items()}


def check_route(inst, r):
    """Load rules hold on every route; returns ids that arrive after their deadline. The planner plans
    with each vehicle's departure-hour factor + buffer, so a later, busier leg can still run late:
    those must show up in the metrics' late count."""
    late = set()
    veh = inst.vehicles[r["v"]]
    by_id = {s["id"]: s for s in inst.shipments}
    for st, on in walk(inst, r):
        types = {s["load_type"] for _, s in on.values()}
        assert not ("livestock" in types and len(types) > 1), f"livestock mixed with {types} on {veh['id']}"
        assert sum(q for q, _ in on.values()) <= veh["capacity_qtl"] + 1e-6
        assert sum(s["livestock_units"] for _, s in on.values()) <= veh["max_livestock_units"] + 1e-6
        s = by_id[st["shipment_id"]]
        if st["eta_min"] is not None:
            assert s["ready_min"] <= st["eta_min"], (st, s)
            late.add(s["id"]) if st["eta_min"] > s["deadline_min"] + 1 else None
    assert not on   # everything picked up is dropped
    return late


@pytest.mark.slow
@pytest.mark.parametrize("day", LIVESTOCK_DAYS[:3])
def test_livestock_never_mixed_and_fits(day):
    inst = build_instance(SC, day)
    routes, unserved, m = pdptw.solve(inst, time_limit_s=3)
    assert m["livestock_requested"] > 0
    late = set()
    for r in routes:
        late |= check_route(inst, r)
        livestock = [k for k in r["shipments"] if inst.shipments[k]["load_type"] == "livestock"]
        assert all(inst.vehicles[r["v"]]["allows_livestock"] for _ in livestock)
    assert len(late) == m["late"]   # every late arrival is reported


@pytest.mark.slow
def test_multi_drop_is_one_run_on_one_vehicle():
    day = "2026-12-01"
    inst = build_instance(SC_OFF, day)
    routes, _, m = pdptw.solve(inst, time_limit_s=3)
    assert m["multi_drop_requested"] > 0 and m["multi_drop_served"] == m["multi_drop_requested"]
    multi = {s["id"]: s for s in inst.shipments if len(s["destinations"]) > 1}
    seen = set()
    for r in routes:
        assert not check_route(inst, r)   # traffic off: planned = real times, nothing late
        for sid, s in multi.items():
            stops = [st for st in r["stops"] if st["shipment_id"] == sid]
            if not stops:
                continue
            seen.add(sid)
            assert [st["action"] for st in stops] == ["pickup"] + ["drop"] * len(s["destinations"])
            assert sorted(st["location_id"] for st in stops[1:]) == sorted(s["destinations"])
            assert abs(sum(st["quantity_qtl"] for st in stops[1:]) - s["quantity_qtl"]) < 0.01
            i = r["stops"].index(stops[1])   # the drops follow each other with nothing in between
            assert r["stops"][i:i + len(s["destinations"])] == stops[1:]
    assert seen == set(multi)


@pytest.mark.parametrize("method", [pytest.param("ortools", marks=pytest.mark.slow), "fcfs", "solo"])
def test_solver_costs_match_route_costs(method):
    """The solver's node matrices (with drop runs folded in) price a route exactly like route_stats."""
    inst = build_instance(SC_OFF, "2026-12-02")
    fn = {"ortools": lambda i: pdptw.solve(i, time_limit_s=2), "fcfs": baselines.fcfs, "solo": baselines.solo}[method]
    routes, unserved, m = fn(inst)
    for r in routes:
        veh = inst.vehicles[r["v"]]
        path = [r["v"], *r["nodes"], r["v"]]
        node_cost = sum(inst.km[a][b] * veh["rs_per_km"] + inst.minutes[a][b] * veh["rs_per_min"]
                        for a, b in zip(path, path[1:]))
        assert abs(node_cost - r["cost"]) < 0.01
        if method != "solo":
            check_route(inst, r)
    assert m["served"] + m["unserved"] == m["requests"]


@pytest.mark.slow
def test_order_price_is_sum_of_lots():
    client = TestClient(app)
    day = next(s["day"] for s in SC["shipments"]
               if sum(1 for x in SC["shipments"] if x["order_id"] == s["order_id"]) >= 3)
    plan = client.post(f"/plans/{day}", params={"time_limit": 3}).json()
    big = [o for o in plan["orders"].values() if len(o["lots"]) >= 3]
    assert big
    shares = {sid: b for t in plan["trips"] for sid, b in t["price_shares"].items()}
    for o in big:
        planned = [lot for lot in o["lots"] if lot["trip_id"]]
        assert o["price_rs"] == sum(shares[lot["shipment_id"]]["price_rs"] for lot in planned)
        assert o["driver_rs"] == o["price_rs"] - o["platform_fee_rs"]
        assert o["quantity_qtl"] == round(sum(lot["quantity_qtl"] for lot in o["lots"]), 1)
        assert all(shares[lot["shipment_id"]]["order_id"] == o["order_id"] for lot in planned)
    assert client.get("/orders", params={"day": day}).json() == plan["orders"]


def test_nearest_solo_is_reference_only_and_not_cheaper():
    inst = build_instance(SC, "2026-12-01")
    near, cheap = baselines.solo_nearest(inst)[2], baselines.solo(inst)[2]
    assert cheap["served"] == near["served"] and cheap["total_cost_rs"] <= near["total_cost_rs"]


def test_start_hour_factor_on_osrm_times(monkeypatch):
    """Fix 4: with OSRM times, the Delhivery start-hour factor changes both the stop ETAs and the
    driver-time cost: the same route at 08:00 and 14:00 differs. On the straight-line fallback it
    is not applied (it would double-count delay on a speed that is already a rural average)."""
    import optimizer.core as core
    from optimizer.distances import matrices as real
    ship = next(s for s in SC["shipments"] if s["day"] == "2026-12-01" and len(s["destinations"]) == 1
                and s["load_type"] == "produce")
    veh = next(v for v in SC["vehicles"] if v["capacity_qtl"] >= ship["quantity_qtl"])
    veh = veh | {"available_from_min": 0, "available_to_min": 1439}

    def run(ready_min, source):
        monkeypatch.setattr(core, "matrices", lambda pts, fb: (*real(pts, fb)[:2], source))
        sc = SC | {"vehicles": [veh], "shipments": [ship | {"id": "x", "day": "d", "ready_min": ready_min,
                                                            "deadline_min": 1439}]}
        inst = build_instance(sc, "d")
        nodes = [inst.pickup_node(0), inst.drop_node(0)]
        stops = core.stops_from_nodes(inst, nodes, v=0)
        return stops[1]["eta_min"] - stops[0]["eta_min"], core.route_stats(inst, 0, nodes)["drive_min"] * veh["rs_per_min"]

    f = SC["routing"]["osrm_hour_factor"]
    assert f[8] != f[14]
    (eta8, rs8), (eta14, rs14) = run(8 * 60, "osrm"), run(14 * 60, "osrm")
    assert eta8 != eta14 and abs(rs8 - rs14) > 1
    assert (eta14 - 15) / (eta8 - 15) == pytest.approx(f[14] / f[8], rel=0.05)   # ETA scales with the factor



def test_demo_traffic_on_fallback():
    """Step 2a-4: on the straight-line fallback with traffic_mode demo, ETA and driver time use
    settings.json traffic_demo_factors (07-10 x1.4, else 1.0 away from mandis) - 8 am slower than 2 pm;
    with traffic off they don't change by hour."""
    ship = next(s for s in SC["shipments"] if s["day"] == "2026-12-01" and len(s["destinations"]) == 1
                and s["load_type"] == "produce")
    veh = next(v for v in SC["vehicles"] if v["capacity_qtl"] >= ship["quantity_qtl"])
    veh = veh | {"available_from_min": 0, "available_to_min": 1439}
    demo = SC["routing"]["demo_factors"]

    def run(ready_min, mode):
        sc = SC | {"routing": SC["routing"] | {"traffic_mode": mode}, "vehicles": [veh],
                   "shipments": [ship | {"id": "x", "day": "d", "ready_min": ready_min, "deadline_min": 1439}]}
        inst = build_instance(sc, "d")
        assert inst.time_source == "straight_line"
        nodes = [inst.pickup_node(0), inst.drop_node(0)]
        stops = core.stops_from_nodes(inst, nodes, v=0)
        return stops[1]["eta_min"] - stops[0]["eta_min"], core.route_stats(inst, 0, nodes)["drive_min"]

    import optimizer.core as core
    (e8, d8), (e14, d14) = run(8 * 60, "demo"), run(14 * 60, "demo")
    assert e8 > e14 and d8 > d14                                   # 8 am slower than 2 pm
    (o8, n8), (o14, n14) = run(8 * 60, "off"), run(14 * 60, "off")
    assert o8 == o14 and n8 == pytest.approx(n14)
    assert e14 == o14                                              # 2 pm: factor 1.0
    assert (e8 - 15) / (o8 - 15) == pytest.approx(demo["07-10"], rel=0.05)
    assert SC["routing"]["traffic_mode"] == "demo"                 # default from settings.json


def test_planner_uses_average_factor_over_working_hours_plus_buffer():
    """Step 2b-1: per vehicle = average demo factor over its working hours x (1 + traffic_buffer_pct/100),
    not the departure hour and not the day's slowest hour."""
    inst = build_instance(SC, "2026-12-01")
    buf = 1 + SC["routing"]["buffer_pct"] / 100
    for v, veh in enumerate(inst.vehicles):
        ts = range(veh["available_from_min"], veh["available_to_min"], 15)
        avg = sum(inst.leg_factor(t) for t in ts) / len(ts)
        assert inst.plan_factors(v)[0] == pytest.approx(avg * buf)
        assert 1.0 * buf < inst.plan_factors(v)[0] < 1.4 * buf
