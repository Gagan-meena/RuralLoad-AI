"""End-to-end check of the core flow. Run from the repo root: uv run pytest -q"""
import pytest
from fastapi.testclient import TestClient

from app.main import app

pytestmark = pytest.mark.slow   # plans a day with OR-Tools

client = TestClient(app)
DAY = "2026-12-01"


def test_core_flow():
    assert client.get("/health").json() == {"status": "ok"}
    assert len(client.get("/shipments", params={"day": DAY}).json()) > 0

    village = client.get("/locations", params={"type": "village"}).json()[0]["id"]
    new = client.post("/shipments", json={"day": DAY, "pickup_id": village, "drop_id": "mandi-muhana",
                                          "commodity": "wheat", "quantity_qtl": 20,
                                          "ready_min": 420, "deadline_min": 900})
    assert new.status_code == 201
    assert new.json()["shipments"][0]["destinations"] == ["mandi-muhana"]

    plan = client.post(f"/plans/{DAY}", params={"time_limit": 5}).json()
    assert plan["metrics"]["served"] > 0
    trip = plan["trips"][0]
    for share in trip["price_shares"].values():   # every shipper sees how the price was set
        assert {"share_rs", "direct_km", "weight", "solo_trip_cost_rs"} <= share.keys()
    assert trip["status"] == "proposed"           # transporters choose: nothing is live yet

    assert client.post(f"/trips/{trip['id']}/accept").json()["status"] == "accepted"

    other = next(t for t in plan["trips"][1:] if t["vehicle_id"] != trip["vehicle_id"])
    replan = client.post(f"/vehicles/{other['vehicle_id']}/unavailable", params={"day": DAY}).json()
    assert "replanned_because" in replan
    assert all(t["vehicle_id"] != other["vehicle_id"] for t in replan["trips"])
    kept = [t for t in replan["trips"] if t["vehicle_id"] == trip["vehicle_id"]]
    assert kept and kept[0]["status"] == "accepted"   # accepted trip untouched


def test_reject_replans_without_vehicle():
    plan = client.post(f"/plans/{DAY}", params={"time_limit": 3}).json()
    keep, drop = plan["trips"][0], plan["trips"][1]
    client.post(f"/trips/{keep['id']}/accept")
    assert client.post(f"/trips/{keep['id']}/reject").status_code == 409   # accepted = committed

    out = client.post(f"/trips/{drop['id']}/reject", json={"reason": "Vehicle busy"}).json()
    assert out["rejected_vehicle_id"] == drop["vehicle_id"]
    assert "Vehicle busy" in out["replanned_because"]
    assert all(t["vehicle_id"] != drop["vehicle_id"] for t in out["trips"])
    assert out["needs_confirmation"] == [t["id"] for t in out["trips"] if t["status"] == "proposed"]
    kept = [t for t in out["trips"] if t["vehicle_id"] == keep["vehicle_id"]]
    assert kept and kept[0]["status"] == "accepted"
    assert client.get(f"/plans/{DAY}").json()["trips"] == out["trips"]   # transporter screen re-reads this
    log = client.get("/rejections", params={"day": DAY}).json()
    assert log[-1]["trip_id"] == drop["id"] and log[-1]["reason"] == "Vehicle busy"
