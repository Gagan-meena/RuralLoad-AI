"""Step N3b: simulated tracking (no GPS), driver controls, driver cancel hides loads for that vehicle only,
farmer cancel notifies the driver."""
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

import app.main as main
from app.main import STATE, app

pytestmark = pytest.mark.slow   # every test here plans a day (OR-Tools, 10 s)

client = TestClient(app)
DAY = "2026-12-13"
FARMER = "f005"
T0 = datetime(2026, 12, 13, 6, 0, tzinfo=timezone.utc)


@pytest.fixture
def clock(monkeypatch):
    now = {"t": T0}
    monkeypatch.setattr(main, "_now", lambda: now["t"])
    return lambda minutes: now.update(t=T0 + timedelta(minutes=minutes))


def _accepted(qty=8):
    """Book, quote, confirm, accept: (order id, shipment id, trip)."""
    me = client.get(f"/users/{FARMER}").json()
    r = client.post("/shipments", json={"day": DAY, "shipper_id": FARMER, "pickup_id": me["village_id"],
                                        "drop_id": "mandi-muhana", "commodity": "onion", "quantity_qtl": qty,
                                        "ready_min": 360, "deadline_min": 1200}).json()
    oid, sid = r["order_id"], r["shipments"][0]["id"]
    q = client.post(f"/orders/{oid}/quote").json()
    client.post(f"/orders/{oid}/confirm")
    trip = next(t for t in q["trips"] if sid in t["shipment_ids"])
    assert client.post(f"/trips/{trip['id']}/accept").status_code == 200
    return oid, sid, trip


def _driver(vehicle_id):
    return next(v for v in client.get("/vehicles").json() if v["id"] == vehicle_id)["driver_id"]


def _pos(trip_id, user):
    return client.get(f"/trips/{trip_id}/position", params={"user_id": user})


def test_position_moves_with_time_and_eta_to_pickup_is_before_drop(clock):
    _, _, trip = _accepted()
    assert _pos(trip["id"], FARMER).json()["phase"] == "not_started"
    client.post(f"/trips/{trip['id']}/start", json={"vehicle_id": trip["vehicle_id"]})
    p0 = _pos(trip["id"], FARMER).json()
    assert p0["phase"] == "to_pickup" and p0["sim_min"] == 0 and p0["label"].startswith("डेमो ट्रैकिंग")
    assert p0["pickup"]["eta_min"] < p0["drop"]["eta_min"] and p0["pickup"]["km"] < p0["drop"]["km"]
    seen, last_km = set(), p0["drop"]["km"]
    for minute in (1, 2, 4, 8, 16):
        clock(minute)
        p = _pos(trip["id"], FARMER).json()
        assert p["sim_min"] == pytest.approx(minute * 10, abs=0.1)          # demo_speedup 10
        assert p["drop"]["km"] <= last_km                                    # never further from the mandi
        last_km = p["drop"]["km"]
        seen.add((p["lat"], p["lon"]))
    assert len(seen) >= 3 and last_km < p0["drop"]["km"]
    clock(24 * 60)
    assert _pos(trip["id"], FARMER).json()["phase"] == "delivered"


def test_only_the_driver_and_the_shipper_see_the_position(clock):
    _, _, trip = _accepted()
    assert _pos(trip["id"], FARMER).status_code == 200
    assert _pos(trip["id"], _driver(trip["vehicle_id"])).json()["for"] == "driver"
    assert _pos(trip["id"], "f002").status_code == 403                       # another farmer
    other = next(v["driver_id"] for v in client.get("/vehicles").json() if v["id"] != trip["vehicle_id"])
    assert _pos(trip["id"], other).status_code == 403                        # another driver
    shipper_view = _pos(trip["id"], FARMER).json()
    assert shipper_view["next_stop"] is None and "stops_total" not in shipper_view   # nothing about other loads


def test_next_stop_reached_moves_the_truck_to_its_next_stop(clock):
    _, _, trip = _accepted()
    vid, drv = trip["vehicle_id"], _driver(trip["vehicle_id"])
    assert client.post(f"/trips/{trip['id']}/arrive", json={"vehicle_id": vid}).status_code == 409   # not started
    client.post(f"/trips/{trip['id']}/start", json={"vehicle_id": vid})
    before = _pos(trip["id"], drv).json()
    after = client.post(f"/trips/{trip['id']}/arrive", json={"vehicle_id": vid}).json()
    assert after["stops_done"] == before["stops_done"] + 1 and after["sim_min"] > before["sim_min"]
    assert _pos(trip["id"], drv).json()["stops_done"] == after["stops_done"]   # stays there


def test_driver_cancel_hides_those_loads_for_that_vehicle_only(clock):
    _, sid, trip = _accepted()
    vid = trip["vehicle_id"]
    clock(5)
    r = client.post(f"/trips/{trip['id']}/cancel", json={"vehicle_id": vid})
    assert r.status_code == 200, r.text
    assert vid not in STATE["unavailable"].get(DAY, set())                    # vehicle not off for the day
    gone = set(trip["shipment_ids"])
    near = client.get("/driver/nearby-loads", params={"vehicle_id": vid, "day": DAY, "radius_km": 200}).json()
    assert near and not gone & {x["shipment_id"] for x in near}                # still sees other loads
    opened = client.get("/requests/open", params={"day": DAY, "vehicle_id": vid}).json()["requests"]
    assert opened and not gone & {x["shipment_id"] for x in opened}
    plan = client.get(f"/plans/{DAY}").json()
    assert not any(gone & set(t["shipment_ids"]) for t in plan["trips"] if t["vehicle_id"] == vid)   # planner too
    assert sid not in {x["shipment_id"] for x in near}


def test_farmer_cancel_shows_a_banner_to_the_driver(clock):
    oid, _, trip = _accepted()
    clock(3)
    assert client.post(f"/orders/{oid}/cancel").status_code == 200
    mine = client.get("/driver/trips", params={"vehicle_id": trip["vehicle_id"], "day": DAY}).json()
    assert any(n["kind"] == "shipper_cancelled" and n["text"].startswith("किसान ने बुकिंग रद्द की") for n in mine["notices"])
