"""Step 2a: driver modes D1 / D2 / D3 and demo traffic on the fallback.

The pack has no Chomu location (SCOPE_V2 §11 item 12); the nearest point, Biharipura collection
centre (cc099, 4.4 km from Chomu), stands in for "Chomu" on the Chomu -> Muhana corridor."""
import pytest
from fastapi.testclient import TestClient

from app.main import app
from optimizer.distances import haversine_km

client = TestClient(app)
DAY = "2026-12-20"
A, B = "cc099", "mandi-muhana"
TRUCK = "veh021"          # small truck, 30 qtl, no livestock, available 07:00-19:00
LIVESTOCK_TRUCK = "veh019"  # small truck, 8 livestock units

LOCS = {l["id"]: l for l in client.get("/locations").json()}


def detour(x):
    pt = lambda i: (LOCS[i]["lat"], LOCS[i]["lon"])  # noqa: E731
    return (haversine_km(pt(A), pt(x)) + haversine_km(pt(x), pt(B)) - haversine_km(pt(A), pt(B))) * 1.3


ON_WAY = sorted((i for i in LOCS if i not in (A, B) and LOCS[i]["type"] in ("village", "collection_centre")),
                key=detour)[:2]
OFF_WAY = max((i for i in LOCS if LOCS[i]["type"] == "village"), key=detour)


def book(pickup, qty=6, **kw):
    body = {"day": DAY, "pickup_id": pickup, "drop_id": B, "commodity": "onion", "quantity_qtl": qty,
            "ready_min": 360, "deadline_min": 1200} | kw
    r = client.post("/shipments", json=body)
    assert r.status_code == 201, r.text
    return r.json()["shipments"][0]["id"]


ON_IDS = [book(x) for x in ON_WAY]
OFF_ID = book(OFF_WAY)
GOATS = book(ON_WAY[0], load_type="livestock", commodity="goat", heads=5, qty=None)


def route_loads(**kw):
    body = {"day": DAY, "vehicle_id": TRUCK, "from_id": A, "to_id": B, "depart_min": 420} | kw
    r = client.post("/driver/route-loads", json=body)
    assert r.status_code == 200, r.text
    return r.json()


@pytest.mark.slow
def test_d1_takes_loads_on_the_way_and_rejects_a_far_one():
    assert all(detour(x) < 5 for x in ON_WAY) and detour(OFF_WAY) > 40
    d1 = route_loads()
    assert d1["mode"] == "D1"
    taken = {l["shipment_id"] for l in d1["loads"]}
    assert len(taken) >= 2 and set(ON_IDS) <= taken
    assert all(l["detour_km"] <= d1["max_detour_km"] for l in d1["loads"])
    # N4a: the 🔊 card reads the deadline
    assert all(isinstance(l["deadline_min"], int) for l in d1["loads"])
    assert all(l["deadline_min"] == 1200 for l in d1["loads"] if l["shipment_id"] in ON_IDS)
    why = {e["shipment_id"]: e["reason"] for e in d1["excluded"]}
    assert why[OFF_ID].startswith("detour") and OFF_ID not in taken
    # route: starts at A, ends at B (not home), ETAs rise, earnings = sum of prices
    assert d1["polyline"][0] == [LOCS[A]["lat"], LOCS[A]["lon"]] and d1["polyline"][-1] == [LOCS[B]["lat"], LOCS[B]["lon"]]
    etas = [s["eta_min"] for s in d1["stops"]]
    assert etas == sorted(etas) and etas[0] >= 420
    assert d1["earnings_rs"] == sum(l["base_rs"] for l in d1["loads"])            # driver gets the bases
    assert all(l["price_rs"] <= l["solo_price_rs"] + 1 for l in d1["loads"])
    assert d1["direct_km"] <= d1["km"] <= d1["direct_km"] + d1["max_detour_km"] + 0.1   # whole route within the detour


def test_d3_drops_loads_that_no_longer_fit():
    d3 = route_loads(used_capacity_qtl=26)        # 4 qtl free
    assert d3["mode"] == "D3" and d3["free_capacity_qtl"] == 4
    why = {e["shipment_id"]: e["reason"] for e in d3["excluded"]}
    assert all("only 4" in why[sid] for sid in ON_IDS)
    assert all(l["quantity_qtl"] <= 4 for l in d3["loads"])
    assert client.post("/driver/route-loads", json={"day": DAY, "vehicle_id": TRUCK, "from_id": A, "to_id": B,
                                                    "depart_min": 420, "used_capacity_qtl": 30}).status_code == 400


def test_d2_sorted_by_earnings_per_km():
    loads = client.get("/driver/nearby-loads", params={"vehicle_id": TRUCK, "day": DAY, "radius_km": 40}).json()
    assert len(loads) >= 3
    per_km = [x["earnings_per_km_rs"] for x in loads]
    assert per_km == sorted(per_km, reverse=True)
    assert all(x["pickup_km"] <= 40 and x["load_type"] != "livestock" for x in loads)


@pytest.mark.slow
def test_livestock_only_on_livestock_vehicles_and_never_mixed():
    produce_truck = route_loads()
    assert GOATS not in {l["shipment_id"] for l in produce_truck["loads"]}
    assert "livestock" in {e["shipment_id"]: e["reason"] for e in produce_truck["excluded"]}[GOATS]
    nearby = client.get("/driver/nearby-loads", params={"vehicle_id": TRUCK, "day": DAY, "radius_km": 200}).json()
    assert GOATS not in {x["shipment_id"] for x in nearby}

    lv = route_loads(vehicle_id=LIVESTOCK_TRUCK)
    assert lv["extra_km"] <= lv["max_detour_km"] + 0.1
    types = {l["shipment_id"]: l["load_type"] for l in lv["loads"]}
    on = {}
    for st in lv["stops"]:   # never livestock on board together with other loads
        on[st["shipment_id"]] = on.get(st["shipment_id"], 0) + (1 if st["action"] == "pickup" else -1)
        aboard = {types[sid] for sid, n in on.items() if n > 0}
        assert not ("livestock" in aboard and len(aboard) > 1)
    loaded = route_loads(vehicle_id=LIVESTOCK_TRUCK, used_capacity_qtl=5)
    assert GOATS not in {l["shipment_id"] for l in loaded["loads"]}


@pytest.mark.slow
def test_fallback_traffic_changes_eta_by_hour():
    def leg(depart):
        d = route_loads(depart_min=depart, max_detour_km=1)   # few or no loads: compare the trip itself
        return d["driving_min"]
    assert leg(8 * 60) > leg(14 * 60)   # demo traffic: 8 am slower than 2 pm


@pytest.mark.slow
def test_d1_price_is_extra_cost_share_plus_half_the_saving_capped_at_solo():
    """Step 2b-1: the driver goes anyway - a load pays its share of the extra cost plus half of
    (solo - that share), never above solo, at least the minimum fare."""
    d1 = route_loads()
    assert d1["pricing_mode"] == "d1_extra_cost" and len(d1["loads"]) >= 2
    for sid, b in d1["price_shares"].items():
        assert b["pricing_mode"] == "d1_extra_cost"
        assert b["extra_cost_share_rs"] - 1 <= b["base_rs"] <= b["solo_trip_cost_rs"]    # cap holds
        if not b["min_fare_applied"] and not b["capped_at_solo"]:
            expect = b["extra_cost_share_rs"] + 0.5 * (b["solo_trip_cost_rs"] - b["extra_cost_share_rs"])
            assert abs(b["base_rs"] - expect) <= 1
    assert abs(sum(b["extra_cost_share_rs"] for b in d1["price_shares"].values()) - d1["extra_cost_rs"]) <= len(d1["loads"])
    # the driver earns more than the extra cost the loads cause
    assert d1["earnings_rs"] > d1["extra_cost_rs"] and d1["net_gain_rs"] > 0
    assert d1["earnings_rs"] == sum(l["base_rs"] for l in d1["loads"])            # driver gets the bases


def test_d2_earnings_are_d1_style_and_below_solo():
    """Step 2b-2: D2 earnings = extra cost of this vehicle's run from where it is + half the saving,
    not the load's solo price."""
    loads = client.get("/driver/nearby-loads", params={"vehicle_id": TRUCK, "day": DAY, "radius_km": 40}).json()
    assert loads and all(x["pricing_mode"] == "d1_extra_cost" for x in loads)
    for x in loads:
        assert x["earnings_rs"] <= x["solo_trip_cost_rs"]
        assert x["price_rs"] == x["earnings_rs"] + x["platform_fee_rs"]
    assert sum(x["earnings_rs"] < x["solo_trip_cost_rs"] for x in loads) >= len(loads) / 2
    here = client.get("/driver/nearby-loads", params={"vehicle_id": TRUCK, "day": DAY, "radius_km": 40, "from_id": A}).json()
    assert {x["from_id"] for x in here} == {A}


@pytest.mark.slow
def test_reject_load_logs_without_penalty_and_hides_it_for_that_vehicle():
    """Step 3a: POST /loads/{id}/reject - logged in /rejections, no penalty, hidden only for that vehicle."""
    before = route_loads()
    sid = before["loads"][0]["shipment_id"]
    r = client.post(f"/loads/{sid}/reject", json={"vehicle_id": TRUCK, "reason": "Pay too low"})
    assert r.status_code == 200 and r.json()["penalty"] is None and r.json()["kind"] == "load"
    log = [x for x in client.get("/rejections", params={"day": DAY}).json() if x.get("shipment_id") == sid]
    assert log and log[-1]["vehicle_id"] == TRUCK and log[-1]["by_role"] == "driver"
    assert sid not in {l["shipment_id"] for l in route_loads()["loads"]}            # hidden for this vehicle
    assert TRUCK not in {u for d in client.get("/rejections").json() for u in [d.get("vehicle_id")] if d.get("trip_id")}
    other = route_loads(vehicle_id=LIVESTOCK_TRUCK)                                  # still open for others
    assert sid in {l["shipment_id"] for l in other["loads"]} | {a["shipment_id"] for a in other["alternatives"]} \
        | {e["shipment_id"] for e in other["excluded"]}
    assert client.post("/loads/nope/reject", json={"vehicle_id": TRUCK}).status_code == 404


@pytest.mark.slow
def test_accepting_a_load_creates_a_proposed_trip_then_accept_endpoint():
    """RULES rule 2: the driver's Accept creates a proposed trip; only /trips/{id}/accept makes it accepted."""
    d1 = route_loads(vehicle_id=LIVESTOCK_TRUCK)
    sid = d1["loads"][0]["shipment_id"]
    offer = client.post("/driver/offers", json={"day": DAY, "vehicle_id": LIVESTOCK_TRUCK, "from_id": A, "to_id": B,
                                                "depart_min": 420, "shipment_ids": [sid]})
    assert offer.status_code == 201, offer.text
    t = offer.json()
    assert t["status"] == "proposed" and t["shipment_ids"] == [sid] and t["earnings_rs"] > 0
    acc = client.post(f"/trips/{t['id']}/accept")
    assert acc.status_code == 200 and acc.json()["status"] == "accepted"
    assert sid not in {l["shipment_id"] for l in route_loads()["loads"]}             # taken for everyone
    again = client.post("/driver/offers", json={"day": DAY, "vehicle_id": TRUCK, "from_id": A, "to_id": B,
                                                "depart_min": 420, "shipment_ids": [sid]})
    assert again.status_code == 409


@pytest.mark.slow
def test_accept_all_makes_one_trip_and_the_next_search_counts_it():
    """Step 3b: Accept all = one offer with every chosen load -> one trip; the next search for that
    vehicle keeps those loads on the route (agreed prices) and has less free space."""
    day = "2026-12-21"
    ids = [book(x, qty=8, day=day) for x in ON_WAY]
    body = {"day": day, "vehicle_id": TRUCK, "from_id": A, "to_id": B, "depart_min": 420}
    first = client.post("/driver/route-loads", json=body).json()
    assert first["free_capacity_qtl"] == 30 and first["accepted_trip_id"] is None
    offer = client.post("/driver/offers", json=body | {"shipment_ids": ids})
    assert offer.status_code == 201, offer.text
    trip = client.post(f"/trips/{offer.json()['id']}/accept").json()
    assert trip["status"] == "accepted" and sorted(trip["shipment_ids"]) == sorted(ids)   # one trip, 2 loads

    extra = book(ON_WAY[0], qty=6, day=day)
    nxt = client.post("/driver/route-loads", json=body).json()
    assert nxt["free_capacity_qtl"] == 14 and nxt["accepted_trip_id"] == trip["id"]
    on = {l["shipment_id"]: l for l in nxt["loads"]}
    assert all(on[i]["accepted"] and on[i]["price_rs"] == trip["price_shares"][i]["price_rs"] for i in ids)
    assert extra in on and not on[extra]["accepted"]
    big = book(ON_WAY[1], qty=16, day=day)                                    # 16 qtl > 14 free
    assert big not in {l["shipment_id"] for l in client.post("/driver/route-loads", json=body).json()["loads"]}
    # adding the new load replaces the accepted trip with one trip carrying all three
    add = client.post("/driver/offers", json=body | {"shipment_ids": [extra]}).json()
    assert sorted(add["shipment_ids"]) == sorted(ids + [extra]) and add["replaces"] == trip["id"]
    client.post(f"/trips/{add['id']}/accept")
    again = client.post("/driver/route-loads", json=body).json()
    assert again["accepted_trip_id"] == add["id"] and again["free_capacity_qtl"] == 8
