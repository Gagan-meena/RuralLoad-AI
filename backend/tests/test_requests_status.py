"""Step N2: open-requests map (public fields only) and order status for the farmer's "looking for a driver" screen."""
import pytest
import json

from fastapi.testclient import TestClient

from app.main import STATE, app

client = TestClient(app)
DAY = "2026-12-10"
FARMER, OTHER = "f001", "f002"
PUBLIC = {"shipment_id", "load_type", "commodity", "quantity_qtl", "heads", "pickup", "destinations",
          "ready_min", "deadline_min", "fits", "earnings_rs", "price_rs", "pickup_km"}


def _phones_and_names():
    users = STATE["scenario"]["users"]
    return [u["_phone"] for u in users if u.get("_phone")], [u["name"] for u in users]


def _book_and_confirm(shipper=FARMER):
    me = client.get(f"/users/{shipper}").json()
    r = client.post("/shipments", json={"day": DAY, "shipper_id": shipper, "pickup_id": me["village_id"],
                                        "drop_id": "mandi-muhana", "commodity": "onion", "quantity_qtl": 10,
                                        "ready_min": 360, "deadline_min": 1200})
    assert r.status_code == 201, r.text
    oid, sid = r.json()["order_id"], r.json()["shipments"][0]["id"]
    q = client.post(f"/orders/{oid}/quote").json()
    assert q["order"]["lots_planned"] == 1
    assert client.post(f"/orders/{oid}/confirm").status_code == 200
    trip = next(t for t in q["trips"] if sid in t["shipment_ids"])
    return oid, sid, trip["id"]


def test_open_requests_show_public_fields_only():
    r = client.get("/requests/open", params={"day": DAY, "vehicle_id": "veh022"})
    assert r.status_code == 200
    reqs = r.json()["requests"]
    assert reqs
    for x in reqs:
        assert set(x) <= PUBLIC                           # no shipper_id, order_id, name or phone
        assert set(x["pickup"]) == {"id", "name", "lat", "lon"}
    text = json.dumps(r.json(), ensure_ascii=False)
    phones, _ = _phones_and_names()
    assert not any(p in text for p in phones)
    assert "shipper" not in text
    farmers = {u["name"] for u in STATE["scenario"]["users"] if u["role"] in ("farmer", "fpo", "merchant", "input_dealer")}
    assert not any(f'"{n}"' in text for n in farmers)
    fits = [x for x in reqs if x["fits"]]
    assert fits and all(x["earnings_rs"] is not None and x["price_rs"] >= x["earnings_rs"] for x in fits)


def test_bbox_filters_and_is_checked():
    allr = client.get("/requests/open", params={"day": DAY}).json()["requests"]
    p = allr[0]["pickup"]
    box = f"{p['lon'] - 0.01},{p['lat'] - 0.01},{p['lon'] + 0.01},{p['lat'] + 0.01}"
    some = client.get("/requests/open", params={"day": DAY, "bbox": box}).json()["requests"]
    assert 0 < len(some) < len(allr)
    assert all(abs(x["pickup"]["lat"] - p["lat"]) <= 0.01 for x in some)
    assert client.get("/requests/open", params={"day": DAY, "bbox": "1,2,3"}).status_code == 400


@pytest.mark.slow
def test_status_goes_from_searching_to_driver_found_after_accept():
    oid, sid, trip_id = _book_and_confirm()
    assert sid in {x["shipment_id"] for x in client.get("/requests/open", params={"day": DAY}).json()["requests"]}
    s = client.get(f"/orders/{oid}/status", params={"user_id": FARMER}).json()
    assert s["status"] == "searching" and s["drivers"] is None and s["drivers_asked"] > 0
    assert client.post(f"/trips/{trip_id}/accept").status_code == 200
    s = client.get(f"/orders/{oid}/status", params={"user_id": FARMER}).json()
    assert s["status"] == "driver_found"
    d = s["drivers"][0]
    assert d["name"] and d["phone"] and d["vehicle_id"] and d["vehicle_type"] and d["rating_avg"] is not None
    assert sid not in {x["shipment_id"] for x in client.get("/requests/open", params={"day": DAY}).json()["requests"]}


@pytest.mark.slow
def test_another_farmer_cannot_see_the_driver():
    oid, _, trip_id = _book_and_confirm()
    client.post(f"/trips/{trip_id}/accept")
    mine = client.get(f"/orders/{oid}/status", params={"user_id": FARMER}).json()
    phone = mine["drivers"][0]["phone"]
    for params in ({"user_id": OTHER}, {}):
        r = client.get(f"/orders/{oid}/status", params=params).json()
        assert r["status"] == "driver_found"
        assert r["drivers"] is None and r["driver_details_hidden"]
        assert phone not in json.dumps(r) and mine["drivers"][0]["name"] not in json.dumps(r)


@pytest.mark.slow
def test_unconfirmed_booking_is_not_on_the_public_map():
    me = client.get(f"/users/{FARMER}").json()
    r = client.post("/shipments", json={"day": DAY, "shipper_id": FARMER, "pickup_id": me["village_id"],
                                        "drop_id": "mandi-muhana", "commodity": "onion", "quantity_qtl": 5,
                                        "ready_min": 360, "deadline_min": 1200}).json()
    ids = {x["shipment_id"] for x in client.get("/requests/open", params={"day": DAY}).json()["requests"]}
    assert r["shipments"][0]["id"] not in ids
    client.post(f"/orders/{r['order_id']}/cancel")
