"""Step N3c: new loads during the ride (live D3) and tracking polish (speed switch, stops before yours,
truck before start, notice ack)."""
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

import app.main as main
from app.main import app

pytestmark = pytest.mark.slow   # plans a day (OR-Tools, 10 s per quote)

client = TestClient(app)
DAY = "2026-12-15"
T0 = datetime(2026, 12, 15, 6, 0, tzinfo=timezone.utc)


@pytest.fixture
def clock(monkeypatch):
    now = {"t": T0}
    monkeypatch.setattr(main, "_now", lambda: now["t"])
    return lambda minutes: now.update(t=T0 + timedelta(minutes=minutes))


def _book(farmer, pickup, drop, qty, ready=360, deadline=1200):
    r = client.post("/shipments", json={"day": DAY, "shipper_id": farmer, "pickup_id": pickup, "drop_id": drop,
                                        "commodity": "onion", "quantity_qtl": qty, "ready_min": ready,
                                        "deadline_min": deadline})
    assert r.status_code == 201, r.text
    oid, sid = r.json()["order_id"], r.json()["shipments"][0]["id"]
    q = client.post(f"/orders/{oid}/quote")
    assert q.status_code == 200, q.text
    client.post(f"/orders/{oid}/confirm")
    return oid, sid, q.json()


def _started_trip():
    """f005 books, the matched driver accepts, starts and reaches the first stop: (trip, vehicle_id)."""
    me = client.get("/users/f005").json()
    _, sid, q = _book("f005", me["village_id"], "mandi-muhana", 8)
    trip = next(t for t in q["trips"] if sid in t["shipment_ids"])
    vid = trip["vehicle_id"]
    assert client.post(f"/trips/{trip['id']}/accept").status_code == 200
    client.post(f"/trips/{trip['id']}/start", json={"vehicle_id": vid})
    return trip, vid


def _trip(trip_id):
    return main._find_trip(trip_id)[1]


def _more(trip_id, vid):
    r = client.get(f"/trips/{trip_id}/more-loads", params={"vehicle_id": vid})
    assert r.status_code == 200, r.text
    return r.json()


def test_live_d3_free_space_and_add_to_the_same_trip(clock):
    trip, vid = _started_trip()
    assert client.get(f"/trips/{trip['id']}/more-loads", params={"vehicle_id": "veh001" if vid != "veh001" else "veh002"}
                      ).status_code == 403
    client.post(f"/trips/{trip['id']}/arrive", json={"vehicle_id": vid})          # first stop done
    before = _trip(trip["id"])
    stops0, shares0 = [dict(x) for x in before["stops"]], dict(before["price_shares"])
    m = _more(trip["id"], vid)
    on_board = sum(st["quantity_qtl"] * (1 if st["action"] == "pickup" else -1) for st in stops0[:1])
    assert m["on_board_qtl"] == pytest.approx(on_board) and m["free_capacity_qtl"] == pytest.approx(m["capacity_qtl"] - on_board)
    assert all(x["quantity_qtl"] <= m["free_capacity_qtl"] + 1e-9 for x in m["loads"])

    nxt, last = stops0[1], stops0[-1]
    # a load bigger than the free space (but not than the vehicle) is not offered
    big_qty = min(m["free_capacity_qtl"] + 1, m["capacity_qtl"])
    _, big, _ = _book("f002", nxt["location_id"], last["location_id"], big_qty, ready=300, deadline=1430)
    # a small load from the stop it is heading to, to its last drop: fits with ~0 detour
    small_oid, small, _ = _book("f003", nxt["location_id"], last["location_id"], 1, ready=300, deadline=1430)
    m = _more(trip["id"], vid)
    if big_qty > m["free_capacity_qtl"]:
        assert big not in {x["shipment_id"] for x in m["loads"]}
        assert any(e["shipment_id"] == big and "qtl free" in e["reason"] for e in m["excluded"])
    offer = next(x for x in m["loads"] if x["shipment_id"] == small)
    assert offer["earnings_rs"] > 0 and offer["price_rs"] >= offer["earnings_rs"]

    r = client.post(f"/trips/{trip['id']}/add-load", json={"vehicle_id": vid, "shipment_id": small})
    assert r.status_code == 200, r.text
    after = _trip(trip["id"])
    assert after["id"] == trip["id"] and after["status"] == "started" and small in after["shipment_ids"]
    assert all(after["price_shares"][k] == v for k, v in shares0.items())          # agreed prices unchanged
    old_keys = [(x["shipment_id"], x["action"], x["location_id"]) for x in stops0]
    assert [(x["shipment_id"], x["action"], x["location_id"]) for x in after["stops"] if x["shipment_id"] != small] == old_keys
    assert after["stops"][0] == stops0[0] and after["stops"][1] == stops0[1]      # done + heading-to stop untouched
    assert client.get(f"/orders/{small_oid}/status").json()["status"] == "started"
    # the new farmer sees the truck, with the other farmers' stops before theirs counted
    p = client.get(f"/trips/{trip['id']}/position", params={"user_id": "f003"}).json()
    assert p["phase"] == "to_pickup" and p["stops_before"] >= 1
    # a later re-plan (another booking) keeps the trip on the road exactly as it is
    me = client.get("/users/f010").json()
    _book("f010", me["village_id"], "mandi-muhana", 5)
    assert _trip(trip["id"])["stops"] == after["stops"] and _trip(trip["id"])["price_shares"] == after["price_shares"]
    assert client.post(f"/trips/{trip['id']}/add-load", json={"vehicle_id": vid, "shipment_id": small}).status_code == 409


def test_speed_switch_keeps_the_truck_in_place_and_changes_pace(clock):
    trip, vid = _started_trip()
    clock(2)
    p = client.get(f"/trips/{trip['id']}/position", params={"user_id": "f005"}).json()
    assert p["sim_min"] == pytest.approx(20, abs=0.2) and p["demo_speedup"] == 10
    r = client.post(f"/trips/{trip['id']}/speed", json={"user_id": "f005", "speedup": 30}).json()
    assert r["sim_min"] == pytest.approx(20, abs=0.2) and r["demo_speedup"] == 30          # no jump
    clock(3)
    assert client.get(f"/trips/{trip['id']}/position", params={"user_id": "f005"}).json()["sim_min"] == pytest.approx(50, abs=0.2)
    assert client.post(f"/trips/{trip['id']}/speed", json={"user_id": "f005", "speedup": 7}).status_code == 400
    assert client.post(f"/trips/{trip['id']}/speed", json={"user_id": "f002", "speedup": 60}).status_code == 403


def test_before_start_the_truck_waits_at_the_start_point(clock):
    me = client.get("/users/f011").json()
    _, sid, q = _book("f011", me["village_id"], "mandi-muhana", 4)
    trip = next(t for t in q["trips"] if sid in t["shipment_ids"])
    client.post(f"/trips/{trip['id']}/accept")
    clock(30)
    p = client.get(f"/trips/{trip['id']}/position", params={"user_id": "f011"}).json()
    assert p["status"] == "accepted" and p["phase"] == "not_started" and p["sim_min"] == 0
    assert [p["lat"], p["lon"]] == pytest.approx(p["path"][0])


def test_closed_banner_does_not_come_back(clock):
    me = client.get("/users/f012").json()
    oid, sid, q = _book("f012", me["village_id"], "mandi-muhana", 4)
    trip = next(t for t in q["trips"] if sid in t["shipment_ids"])
    vid = trip["vehicle_id"]
    client.post(f"/trips/{trip['id']}/accept")
    assert client.post(f"/orders/{oid}/cancel").status_code == 200
    notes = client.get("/driver/trips", params={"vehicle_id": vid, "day": DAY}).json()["notices"]
    n = next(n for n in notes if sid in n["shipment_ids"])
    other = "veh001" if vid != "veh001" else "veh002"
    assert client.post(f"/notices/{n['id']}/ack", json={"vehicle_id": other}).status_code == 403
    assert client.post(f"/notices/{n['id']}/ack", json={"vehicle_id": vid}).status_code == 200
    notes = client.get("/driver/trips", params={"vehicle_id": vid, "day": DAY}).json()["notices"]
    assert n["id"] not in {x["id"] for x in notes}
