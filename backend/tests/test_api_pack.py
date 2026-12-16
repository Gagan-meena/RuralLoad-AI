"""V1 endpoints: new shipment fields (S1/S2/S3, livestock, lots), users, sources, settings."""
import pytest
from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)
DAY = "2026-12-03"


def villages(n):
    return [l["id"] for l in client.get("/locations", params={"type": "village"}).json()[:n]]


def mandis(n):
    return [l["id"] for l in client.get("/locations", params={"type": "mandi"}).json()[:n]]


def post(**kw):
    body = {"day": DAY, "pickup_id": villages(1)[0], "commodity": "wheat", "ready_min": 420, "deadline_min": 900} | kw
    return client.post("/shipments", json=body)


@pytest.mark.slow
def test_single_multi_and_goods_bookings():
    s2 = post(drop_id="mandi-muhana", quantity_qtl=12).json()
    assert s2["lots"] == 1 and s2["shipments"][0]["drop_id"] == "mandi-muhana"

    two = mandis(3)[1:3]
    s1 = post(destinations=two, quantity_qtl=20).json()["shipments"][0]
    assert s1["destinations"] == two and s1["drop_id"] is None

    assert s1["split_mode"] == "equal_default"

    s3 = post(shipper_role="merchant", load_type="goods", commodity="fertilizer", pickup_id=mandis(1)[0],
              drop_id=villages(2)[1], quantity_qtl=8).json()["shipments"][0]
    assert s3["kind"] == "return_load" and s3["shipper_role"] == "merchant"

    assert post(destinations=[two[0], two[0]], quantity_qtl=5).status_code == 400
    assert post(quantity_qtl=5).status_code == 400                       # no destination
    assert post(drop_id="nowhere", quantity_qtl=5).status_code == 400

    plan = client.post(f"/plans/{DAY}", params={"time_limit": 3}).json()
    ids = {s1["id"], s2["shipments"][0]["id"], s3["id"]}
    assert ids <= {sid for t in plan["trips"] for sid in t["shipment_ids"]} | set(plan["unserved_ids"])


def test_livestock_booking_uses_units():
    ok = post(load_type="livestock", commodity="buffalo", heads=2, drop_id=villages(2)[1]).json()["shipments"][0]
    assert ok["quantity_qtl"] == 9.0 and ok["livestock_units"] == 2.5 and ok["perishable"] is True
    eight = post(load_type="livestock", commodity="cow", heads=8, drop_id=villages(2)[1])
    assert eight.status_code == 201                                     # 8 units: the small truck
    nine = post(load_type="livestock", commodity="cow", heads=9, drop_id=villages(2)[1])
    assert nine.status_code == 400 and "No vehicle" in nine.json()["detail"]
    assert post(load_type="livestock", commodity="camel", heads=1, drop_id=villages(2)[1]).status_code == 400
    assert post(load_type="livestock", commodity="goat", heads=5, destinations=villages(3)[1:]).status_code == 400


def test_big_orders_split_into_lots():
    fpo = client.get("/users", params={"role": "fpo"}).json()[0]
    out = post(shipper_id=fpo["id"], drop_id="mandi-muhana", quantity_qtl=70).json()
    assert out["lots"] == 3 and [s["quantity_qtl"] for s in out["shipments"]] == [30, 30, 10]
    assert {s["order_id"] for s in out["shipments"]} == {out["order_id"]}
    assert all(s["shipper_role"] == "fpo" for s in out["shipments"])
    farmer = post(shipper_role="farmer", drop_id="mandi-muhana", quantity_qtl=50).json()
    assert [s["quantity_qtl"] for s in farmer["shipments"]] == [40, 10]   # largest vehicle 40 qtl
    driver = client.get("/users", params={"role": "driver"}).json()[0]
    assert post(shipper_id=driver["id"], drop_id="mandi-muhana", quantity_qtl=5).status_code == 400


def test_users_hide_personal_data():
    users = client.get("/users").json()
    assert {u["role"] for u in users} == {"farmer", "fpo", "merchant", "input_dealer", "driver"}
    farmer = next(u for u in users if u["role"] == "farmer")
    assert "phone" not in farmer and "_phone" not in farmer and "_verification_value" not in farmer
    assert farmer["verification_masked"].startswith("•") and farmer["verification_mode"] == "demo"
    assert farmer["land_acres"] > 0 and farmer["rating_count"] >= 0
    assert client.get(f"/users/{farmer['id']}").json()["id"] == farmer["id"]
    assert client.get("/users/nobody").status_code == 404


def test_vehicles_and_new_vehicle_from_settings():
    vs = client.get("/vehicles").json()
    assert {"mileage_kmpl", "fuel", "allows_livestock", "max_livestock_units", "implements",
            "driver_hours_today", "rs_per_km", "rs_per_min"} <= vs[0].keys()
    s = client.get("/settings").json()
    home = villages(1)[0]
    v = client.post("/vehicles", json={"type": "pickup", "home_id": home, "allows_livestock": True}).json()
    assert v["capacity_qtl"] == s["vehicles"]["pickup"]["capacity_qtl"]
    assert v["max_livestock_units"] == s["vehicle_livestock_units"]["pickup"]
    assert client.post("/vehicles", json={"type": "tempo", "home_id": home, "allows_livestock": True}).status_code == 400


def test_sources_and_labels():
    src = client.get("/data/sources").json()
    assert src["labels"] == {"real": "Real (PMGSY / VAHAN / CEDA / Delhivery)", "demo": "Demo data"}
    checks = dict(src["independent_checks"])
    assert checks.pop("muhana_entries") == 1 and all(v == 0 for v in checks.values())
    assert "pricing.margin" in src["assumptions_in_settings"]
    locs = client.get("/locations").json()
    assert {l["source_label"] for l in locs} == {"Real (PMGSY)", "Real (team-confirmed point)"}
    assert client.get("/farm-jobs").json()[0]["source_label"] == "Demo data"


@pytest.mark.slow
def test_multi_drop_quantities():
    """Fix 2: destinations [{location_id, quantity_qtl}]; equal split only when quantities are missing."""
    a, b = mandis(3)[1:3]
    given = post(destinations=[{"location_id": a, "quantity_qtl": 15}, {"location_id": b, "quantity_qtl": 5}],
                 quantity_qtl=20).json()["shipments"][0]
    assert given["drop_quantities_qtl"] == [15, 5] and given["split_mode"] == "given"
    no_total = post(destinations=[{"location_id": a, "quantity_qtl": 12}, {"location_id": b, "quantity_qtl": 6}]).json()
    assert no_total["quantity_qtl"] == 18
    equal = post(destinations=[{"location_id": a}, {"location_id": b}], quantity_qtl=20).json()["shipments"][0]
    assert equal["split_mode"] == "equal_default" and "drop_quantities_qtl" not in equal

    bad = post(destinations=[{"location_id": a, "quantity_qtl": 15}, {"location_id": b, "quantity_qtl": 1}], quantity_qtl=20)
    assert bad.status_code == 400 and "add up to 16" in bad.json()["detail"]
    mixed = post(destinations=[{"location_id": a, "quantity_qtl": 15}, {"location_id": b}], quantity_qtl=20)
    assert mixed.status_code == 400

    plan = client.post(f"/plans/{DAY}", params={"time_limit": 3}).json()
    trip = next((t for t in plan["trips"] if given["id"] in t["shipment_ids"]), None)
    if trip:   # planned: the stops unload exactly the booked quantities
        drops = {st["location_id"]: st["quantity_qtl"] for st in trip["stops"]
                 if st["shipment_id"] == given["id"] and st["action"] == "drop"}
        assert drops == {a: 15, b: 5}
        assert trip["price_shares"][given["id"]]["split_mode"] == "given"


@pytest.mark.slow
def test_agent_create_shipment_returns_order_with_lots():
    """Fix 3: the voice agent's tool reads the order-with-lots answer."""
    from agent.tools import call_tool
    fpo = client.get("/users", params={"role": "fpo"}).json()[0]
    args = {"day": DAY, "shipper_id": fpo["id"], "pickup_id": villages(1)[0], "commodity": "bajra",
            "destinations": [{"location_id": "mandi-muhana"}], "quantity_qtl": 45, "ready_min": 420, "deadline_min": 900}
    assert call_tool("create_shipment", args, client=client)["error"] == "confirmation_required"
    out = call_tool("create_shipment", args, confirmed=True, client=client)
    assert out["order_id"] and [lot["quantity_qtl"] for lot in out["lots"]] == [30, 15]
    assert out["price_rs"] is None                      # priced per order after planning
    client.post(f"/plans/{DAY}", params={"time_limit": 3})
    quote = call_tool("get_quote", {"day": DAY, "order_id": out["order_id"]}, client=client)
    if "error" not in quote:
        assert quote["price_rs"] == sum(b["price_rs"] for b in quote["breakdown"])


@pytest.mark.slow
def test_quote_then_confirm_a_multi_drop_order_with_breakdown():
    """Step 3b: book (multi-drop, quantity per drop) -> quote (planned into the day, breakdown) ->
    confirm (RULES rule 3). FPO above 30 qtl: lots under one order, one price."""
    c = TestClient(app)
    day = "2026-12-03"
    farmer = next(u for u in c.get("/users", params={"role": "farmer"}).json())
    village = next(l["id"] for l in c.get("/locations", params={"type": "village"}).json())
    mandis = [l["id"] for l in c.get("/locations", params={"type": "mandi"}).json()][:2]
    r = c.post("/shipments", json={"day": day, "shipper_id": farmer["id"], "pickup_id": village, "commodity": "onion",
                                   "destinations": [{"location_id": mandis[0], "quantity_qtl": 6},
                                                    {"location_id": mandis[1], "quantity_qtl": 4}],
                                   "ready_min": 360, "deadline_min": 1200})
    assert r.status_code == 201, r.text
    oid = r.json()["order_id"]
    assert c.post(f"/orders/{oid}/confirm").status_code == 409                       # quote first
    q = c.post(f"/orders/{oid}/quote").json()
    assert q["order"]["order_id"] == oid and not q["confirmed"] and q["trips"]
    (sid, b), = q["breakdown"].items()
    assert b["fuel_rs"] + b["driver_time_rs"] + b["wear_rs"] == b["base_rs"]
    assert b["base_rs"] + b["platform_fee_rs"] == b["price_rs"] == q["order"]["price_rs"]
    assert b["margin_pct"] == 5.0 and len(b["drops"]) == 2 and b["price_rs"] <= b["solo_price_rs"]
    assert c.post(f"/orders/{oid}/confirm").json()["confirmed"] is True

    fpo = next(u for u in c.get("/users", params={"role": "fpo"}).json())
    r = c.post("/shipments", json={"day": day, "shipper_id": fpo["id"], "pickup_id": village, "drop_id": mandis[0],
                                   "commodity": "wheat", "quantity_qtl": 45, "ready_min": 360, "deadline_min": 1200})
    oid2 = r.json()["order_id"]
    q2 = c.post(f"/orders/{oid2}/quote").json()
    assert len(q2["order"]["lots"]) == 2 and q2["order"]["price_rs"] == sum(x["price_rs"] for x in q2["breakdown"].values())
    assert c.post(f"/orders/{oid2}/cancel").status_code == 200
