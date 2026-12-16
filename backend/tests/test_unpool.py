"""Step N1: split a shared trip that costs more than its shippers' solo trips added up."""
import pytest
from itertools import combinations

from app.pack import load_pack
from optimizer import pdptw
from optimizer.core import build_instance, path_cost, route_stats, stops_from_nodes
from optimizer.pricing import cost_shares, solo_cheapest_price, trip_money
from optimizer.unpool import unpool

DAY = "2026-12-01"


def _route(inst, v, ks):
    """A hand-made trip of shipments ks on vehicle v, one after the other."""
    nodes = [n for k in ks for n in (inst.pickup_node(k), inst.drop_node(k))]
    return {"v": v, "nodes": nodes, "shipments": list(ks), "stops": stops_from_nodes(inst, nodes, v=v)} \
        | route_stats(inst, v, nodes)


def _subsidy(inst, routes):
    return sum(trip_money(cost_shares(inst, r))["platform_subsidy_rs"] for r in routes)


def _costly_pair(inst):
    """Two produce loads far apart on one vehicle: the trip costs much more than both solos."""
    ks = [k for k, s in enumerate(inst.shipments) if s["load_type"] == "produce"][:15]
    best = None
    for a, b in combinations(ks, 2):
        v = next(v for v in range(inst.V) if inst.compatible(v, a) and inst.compatible(v, b))
        r = _route(inst, v, [a, b])
        excess = path_cost(inst, v, r["nodes"]) - solo_cheapest_price(inst, a)[0] - solo_cheapest_price(inst, b)[0]
        if best is None or excess > best[0]:
            best = (excess, r)
    assert best[0] > 500
    return best[1]


def test_trip_dearer_than_its_solos_is_split_and_nobody_pays_more_and_subsidy_drops():
    inst = build_instance(load_pack(), DAY)
    r = _costly_pair(inst)
    before = _subsidy(inst, [r])
    routes, _, metrics, report = unpool(inst, [r], [])
    assert len(report) == 1 and report[0]["split"]
    assert len(routes) == 2 and all(len(x["shipments"]) == 1 for x in routes)
    assert sorted(k for x in routes for k in x["shipments"]) == sorted(r["shipments"])
    assert report[0]["new_cost_rs"] < report[0]["trip_cost_rs"]
    assert metrics["served"] == 2
    for x in routes:                                     # repriced with the same rules
        for b in cost_shares(inst, x).values():
            assert b["price_rs"] <= b["solo_price_rs"] + 1
    assert before > 0 and _subsidy(inst, routes) < before


def test_dearer_trip_is_kept_when_no_vehicle_is_free():
    inst = build_instance(load_pack(), DAY)
    r = _costly_pair(inst)
    busy = [{"v": v, "nodes": [], "shipments": []} for v in range(inst.V) if v != r["v"]]  # every other vehicle has work
    routes, _, _, report = unpool(inst, [r] + busy, [])
    assert r in routes and not report[0]["split"] and report[0]["why"].startswith("no free vehicle")


@pytest.mark.slow
def test_good_shared_trips_and_locked_trips_stay():
    inst = build_instance(load_pack(), DAY)
    routes, unserved, _ = pdptw.solve(inst, time_limit_s=3)
    good = [r for r in routes if len(r["shipments"]) > 1
            and r["cost"] <= sum(solo_cheapest_price(inst, k)[0] for k in r["shipments"])]
    assert good
    keep = {(r["v"], tuple(r["nodes"])) for r in good}
    costly = _costly_pair(inst)
    locked = [r for r in routes if r["v"] != costly["v"]][0]["v"]
    out, _, _, report = unpool(inst, routes, unserved, locked={locked})
    after = {(r["v"], tuple(r["nodes"])) for r in out}
    assert keep <= after                                          # good shared trips untouched
    assert {k for r in out for k in r["shipments"]} == {k for r in routes for k in r["shipments"]}
    assert all(e["vehicle_id"] != inst.vehicles[locked]["id"] for e in report)


@pytest.mark.slow
def test_unpool_on_a_solved_day_never_raises_subsidy_or_cost_and_caps_hold():
    inst = build_instance(load_pack(), DAY)
    routes, unserved, m = pdptw.solve(inst, time_limit_s=3)
    before = _subsidy(inst, routes)
    out, _, m2, _ = unpool(inst, routes, unserved)
    assert _subsidy(inst, out) <= before
    assert m2["total_cost_rs"] <= m["total_cost_rs"] and m2["served"] == m["served"]
    for r in out:
        for b in cost_shares(inst, r).values():
            assert b["price_rs"] <= b["solo_price_rs"] + 1

