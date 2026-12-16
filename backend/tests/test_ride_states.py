"""Step N3a: plan lock (no lost accepts), ride states start / deliver, 15-min cancel window."""
import threading
import time
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

import app.main as main
from app.main import STATE, app

pytestmark = pytest.mark.slow   # every test here plans a day (OR-Tools, 10 s)

client = TestClient(app)
DAY = "2026-12-11"
FARMER = "f003"
T0 = datetime(2026, 12, 11, 6, 0, tzinfo=timezone.utc)
LATE = "रद्द करने का समय निकल गया"


@pytest.fixture
def clock(monkeypatch):
    """Move the backend's clock: clock(minutes after T0)."""
    now = {"t": T0}
    monkeypatch.setattr(main, "_now", lambda: now["t"])
    return lambda minutes: now.update(t=T0 + timedelta(minutes=minutes))


def _book(qty=8):
    me = client.get(f"/users/{FARMER}").json()
    r = client.post("/shipments", json={"day": DAY, "shipper_id": FARMER, "pickup_id": me["village_id"],
                                        "drop_id": "mandi-muhana", "commodity": "onion", "quantity_qtl": qty,
                                        "ready_min": 360, "deadline_min": 1200})
    assert r.status_code == 201, r.text
    return r.json()["order_id"], r.json()["shipments"][0]["id"]


def _accepted_order():
    """Book, quote, confirm and accept: (order id, trip id, vehicle id)."""
    oid, sid = _book()
    q = client.post(f"/orders/{oid}/quote").json()
    assert client.post(f"/orders/{oid}/confirm").status_code == 200
    trip = next(t for t in q["trips"] if sid in t["shipment_ids"])
    assert client.post(f"/trips/{trip['id']}/accept").status_code == 200
    return oid, trip["id"], trip["vehicle_id"]


def _status(oid):
    return client.get(f"/orders/{oid}/status", params={"user_id": FARMER}).json()


def test_status_goes_through_all_four_states_and_only_the_driver_starts(clock):
    oid, sid = _book()
    q = client.post(f"/orders/{oid}/quote").json()
    client.post(f"/orders/{oid}/confirm")
    trip = next(t for t in q["trips"] if sid in t["shipment_ids"])
    tid, vid = trip["id"], trip["vehicle_id"]
    assert _status(oid)["status"] == "searching"
    assert client.post(f"/trips/{tid}/start", json={"vehicle_id": vid}).status_code == 409   # not accepted yet
    client.post(f"/trips/{tid}/accept")
    s = _status(oid)
    assert s["status"] == "driver_found" and s["can_cancel"] and s["cancel_left_s"] == 15 * 60
    assert client.post(f"/trips/{tid}/start", json={"vehicle_id": "veh001" if vid != "veh001" else "veh002"}).status_code == 403
    clock(3)
    r = client.post(f"/trips/{tid}/start", json={"vehicle_id": vid})
    assert r.status_code == 200 and r.json()["status"] == "started" and r.json()["started_at"].startswith("2026-12-11T06:03")
    s = _status(oid)
    assert s["status"] == "started" and not s["can_cancel"] and s["cancel_left_s"] is None
    assert client.post(f"/trips/{tid}/deliver", json={"vehicle_id": vid}).json()["status"] == "delivered"
    assert _status(oid)["status"] == "delivered"


def test_farmer_cancel_window(clock):
    oid, _, _ = _accepted_order()
    clock(16)
    r = client.post(f"/orders/{oid}/cancel")
    assert r.status_code == 409 and r.json()["detail"].startswith(LATE)
    assert not _status(oid)["can_cancel"]
    oid2, _, _ = _accepted_order()          # accepted at T0+16 (clock still there)
    clock(16 + 10)
    assert _status(oid2)["cancel_left_s"] == 5 * 60
    assert client.post(f"/orders/{oid2}/cancel").status_code == 200


def test_no_cancel_after_start_even_inside_the_window(clock):
    oid, tid, vid = _accepted_order()
    clock(2)
    client.post(f"/trips/{tid}/start", json={"vehicle_id": vid})
    r = client.post(f"/orders/{oid}/cancel")
    assert r.status_code == 409 and r.json()["detail"].startswith(LATE)
    r = client.post(f"/trips/{tid}/cancel", json={"vehicle_id": vid})
    assert r.status_code == 409 and r.json()["detail"].startswith(LATE)


def test_driver_cancel_window_and_reject_before_accept_stays_free(clock):
    oid, tid, vid = _accepted_order()
    clock(16)
    r = client.post(f"/trips/{tid}/cancel", json={"vehicle_id": vid})
    assert r.status_code == 409 and r.json()["detail"].startswith(LATE)
    oid2, tid2, vid2 = _accepted_order()     # accepted at T0+16
    clock(16 + 10)
    r = client.post(f"/trips/{tid2}/cancel", json={"vehicle_id": vid2})
    assert r.status_code == 200, r.text
    assert _status(oid2)["status"] == "searching"   # the load is looking for a driver again
    # a proposed trip: cancel is refused (use reject), reject is free
    plan = client.get(f"/plans/{DAY}").json()
    t = next(t for t in plan["trips"] if t["status"] == "proposed")
    assert client.post(f"/trips/{t['id']}/cancel", json={"vehicle_id": t["vehicle_id"]}).status_code == 409
    assert client.post(f"/trips/{t['id']}/reject").status_code == 200


def test_quote_running_during_an_accept_does_not_undo_it(monkeypatch):
    """The N2 bug: a quote's re-plan (~10 s) started, a driver accepted meanwhile, the re-plan saved over it."""
    oid, sid = _book()
    q = client.post(f"/orders/{oid}/quote").json()
    trip_id = next(t for t in q["trips"] if sid in t["shipment_ids"])["id"]
    real_run, inside = main._run, threading.Event()

    def slow_run(day, method, time_limit, fixed_by_id=None, fixed_routes=None, **kw):
        inside.set()
        time.sleep(1.0)               # the accept arrives now
        plan = STATE["plans"][day]    # same trips as before, so the offer the driver saw is still in the new plan
        fixed = {s: t["vehicle_id"] for t in plan["trips"] for s in t["shipment_ids"]}
        routes = {t["vehicle_id"]: [(st["shipment_id"], st["action"]) for st in t["stops"]] for t in plan["trips"]}
        return real_run(day, method, 2, fixed_by_id=fixed, fixed_routes=routes, **kw)

    monkeypatch.setattr(main, "_run", slow_run)
    other, _ = _book(qty=5)
    done = {}
    quote = threading.Thread(target=lambda: done.update(r=client.post(f"/orders/{other}/quote")))
    quote.start()
    assert inside.wait(30)
    r = client.post(f"/trips/{trip_id}/accept")       # waits for the re-plan to finish, then accepts
    quote.join()
    assert done["r"].status_code == 200, done["r"].text   # the re-plan really ran and saved
    assert r.status_code == 200, r.text
    final = {t["id"]: t for t in client.get(f"/plans/{DAY}").json()["trips"]}
    assert final[trip_id]["status"] == "accepted"
    assert _status(oid)["status"] == "driver_found"
