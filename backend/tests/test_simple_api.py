"""Step S2: simple pricing + /v2 API on SQLite (login, loads, first-come accept, ride corridor, ratings)."""
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient

import app.simple_api as simple_api
from app.main import app
from app.simple_pricing import detour_km, price, road_km
from db.seed import seed
from db.session import make_engine

NOW = datetime(2026, 12, 27, 8, 10)


@pytest.fixture
def api(tmp_path, monkeypatch):
    path = tmp_path / "app.db"
    monkeypatch.setenv("RURALLOAD_DB", str(path))
    seed(make_engine(path), today=NOW)
    clock = {"now": NOW}
    monkeypatch.setattr(simple_api, "_now", lambda: clock["now"])
    with TestClient(app) as c:
        c.clock = clock
        c.path = path
        yield c


def users(c):
    us = c.get("/v2/users").json()
    farmer = next(u for u in us if u["roles"] == ["farmer"])
    riders = [u for u in us if u["roles"] == ["rider"]]
    return farmer, riders


# ---------- pricing ----------
def test_simple_price_smallest_vehicle_no_empty_drive_min_fare():
    near = price("v144227", "mandi-amber-4", 5)                       # 2.4 km
    assert near["vehicle_type"] == "tempo" and near["price_rs"] == 200 and near["min_fare_applied"]
    far = price("v446969", "mandi-muhana", 8)
    assert far["vehicle_type"] == "pickup" and far["km"] == round(road_km("v446969", "mandi-muhana"), 1)
    assert far["base_rs"] + far["min_fare_top_up_rs"] + far["platform_fee_rs"] == far["price_rs"]
    assert far["margin_pct"] == 5.0 and far["platform_fee_rs"] == round(far["base_rs"] * 0.05)
    assert price("v446969", "mandi-muhana", 25)["vehicle_type"] == "small_truck"
    assert price("v446969", "mandi-muhana", 41) is None                 # nothing carries it


def test_corridor_rule_matches_the_optimizer_one():
    from app.pack import load_pack
    from optimizer.core import build_instance
    from optimizer.driver import _detour_km
    p = load_pack()
    s = next(x for x in p["shipments"] if len(x["destinations"]) == 1)
    inst = build_instance(p, s["day"], shipment_ids={s["id"]}, extra_locations=("cc099", "mandi-muhana"))
    assert _detour_km(inst, 0, "cc099", "mandi-muhana") == pytest.approx(
        detour_km("cc099", s["pickup_id"], s["destinations"][0], "mandi-muhana"), abs=0.01)


# ---------- API ----------
def test_login_by_phone(api):
    u = api.post("/v2/login", json={"phone": "9000000001"}).json()
    assert u["roles"] == ["farmer", "rider"] and len(u["vehicles"]) == 1
    assert api.post("/v2/login", json={"phone": "9999999999"}).status_code == 404


def test_load_flow_first_come_first_served(api):
    farmer, (r1, r2, *_) = users(api)
    r = api.post("/v2/loads", json={"farmer_id": farmer["id"], "pickup_id": farmer["village_id"],
                                    "drop_id": "mandi-muhana", "item": "onion", "quantity_qtl": 10})
    assert r.status_code == 201, r.text
    load = r.json()
    assert load["status"] == "open" and load["price_rs"] >= 200 and load["breakdown"]["vehicle_type"] == "pickup"
    assert load["id"] in [x["id"] for x in api.get("/v2/loads/open").json()]
    ok = api.post(f"/v2/loads/{load['id']}/accept", json={"rider_id": r1["id"], "vehicle_id": r1["vehicles"][0]["id"]})
    assert ok.status_code == 200 and ok.json()["status"] == "accepted"
    assert ok.json()["rider"]["phone"] == r1["phone"]                   # the two parties see each other's phone
    late = api.post(f"/v2/loads/{load['id']}/accept", json={"rider_id": r2["id"], "vehicle_id": r2["vehicles"][0]["id"]})
    assert late.status_code == 409
    assert load["id"] not in [x["id"] for x in api.get("/v2/loads/open").json()]
    assert api.post(f"/v2/loads/{load['id']}/deliver", json={"rider_id": r1["id"]}).status_code == 409   # not started
    assert api.post(f"/v2/loads/{load['id']}/start", json={"rider_id": r2["id"]}).status_code == 403     # not his
    assert api.post(f"/v2/loads/{load['id']}/start", json={"rider_id": r1["id"]}).json()["status"] == "started"
    assert api.post(f"/v2/loads/{load['id']}/cancel", json={"user_id": farmer["id"]}).status_code == 409  # on the road
    assert api.post(f"/v2/loads/{load['id']}/deliver", json={"rider_id": r1["id"]}).json()["status"] == "delivered"
    mine = api.get(f"/v2/loads/mine?user_id={farmer['id']}").json()
    assert mine[0]["id"] == load["id"] and mine[0]["status"] == "delivered"
    assert api.get(f"/v2/loads/mine?user_id={r1['id']}").json()[0]["id"] == load["id"]
    g = api.post("/v2/ratings", json={"load_id": load["id"], "from_user": farmer["id"], "stars": 5})
    assert g.status_code == 201 and g.json()["to_user"] == r1["id"]
    assert api.post("/v2/ratings", json={"load_id": load["id"], "from_user": farmer["id"], "stars": 4}).status_code == 409


def test_cancel_rules(api):
    farmer, (r1, *_) = users(api)
    new = lambda: api.post("/v2/loads", json={"farmer_id": farmer["id"], "pickup_id": farmer["village_id"],  # noqa: E731
                                              "drop_id": "mandi-muhana", "item": "potato", "quantity_qtl": 5}).json()["id"]
    a = new()
    assert api.post(f"/v2/loads/{a}/cancel", json={"user_id": farmer["id"]}).json()["status"] == "cancelled"  # free
    b = new()
    acc = {"rider_id": r1["id"], "vehicle_id": r1["vehicles"][0]["id"]}
    api.post(f"/v2/loads/{b}/accept", json=acc)
    api.clock["now"] = NOW + timedelta(minutes=10)
    assert api.post(f"/v2/loads/{b}/cancel", json={"user_id": r1["id"]}).json()["status"] == "open"   # back to open
    api.post(f"/v2/loads/{b}/accept", json=acc)
    api.clock["now"] = NOW + timedelta(minutes=30)                      # accepted at +10, now +30: window over
    r = api.post(f"/v2/loads/{b}/cancel", json={"user_id": farmer["id"]})
    assert r.status_code == 409 and "समय निकल गया" in r.json()["detail"]


def test_ride_shows_loads_along_the_route(api):
    farmer, (r1, *_) = users(api)
    owner = api.post("/v2/login", json={"phone": "9000000004"}).json()   # farmer with a tractor (also a rider)
    loads = api.get("/v2/loads/open").json()
    target = next(x for x in loads if x["drop_id"] == "mandi-muhana" and x["farmer_id"] != owner["id"])
    ride = api.post("/v2/rides", json={"user_id": owner["id"], "vehicle_id": owner["vehicles"][0]["id"],
                                       "from_id": target["pickup_id"], "to_id": "mandi-muhana", "free_qtl": 40})
    assert ride.status_code == 201, ride.text
    out = api.get(f"/v2/rides/{ride.json()['id']}/loads").json()
    ids = [x["id"] for x in out["loads"]]
    assert target["id"] in ids                                          # starts at its pickup: detour 0
    assert all(x["detour_km"] <= out["max_detour_km"] for x in out["loads"])
    assert next(x for x in out["loads"] if x["id"] == target["id"])["detour_km"] == pytest.approx(0, abs=0.1)
    small = api.post("/v2/rides", json={"user_id": owner["id"], "vehicle_id": owner["vehicles"][0]["id"],
                                        "from_id": target["pickup_id"], "to_id": "mandi-muhana", "free_qtl": 1}).json()
    assert all(x["quantity_qtl"] <= 1 for x in api.get(f"/v2/rides/{small['id']}/loads").json()["loads"])
    assert api.post("/v2/rides", json={"user_id": farmer["id"], "vehicle_id": r1["vehicles"][0]["id"],
                                       "from_id": "cc099", "to_id": "mandi-muhana", "free_qtl": 5}).status_code == 403


def test_data_survives_restart(api, monkeypatch):
    farmer, _ = users(api)
    lid = api.post("/v2/loads", json={"farmer_id": farmer["id"], "pickup_id": farmer["village_id"],
                                      "drop_id": "mandi-muhana", "item": "tomato", "quantity_qtl": 7}).json()["id"]
    import db.session as dbs
    dbs._ENGINE.dispose()
    dbs._ENGINE = None                                                  # a new process: fresh engine on the same file
    with TestClient(app) as again:
        x = again.get(f"/v2/loads/{lid}").json()
        assert x["item"] == "tomato" and x["status"] == "open"
        assert len(again.get("/v2/users").json()) == 14


def test_s3_places_items_quote_and_rider_rating(api):
    places = api.get("/v2/places").json()
    assert {"village", "mandi"} <= {p["type"] for p in places} and all(p["type"] != "veterinary" for p in places)
    assert "onion" in api.get("/v2/items").json()["crops"]
    farmer, (r1, *_) = users(api)
    q = api.post("/v2/quote", json={"pickup_id": farmer["village_id"], "drop_id": "mandi-muhana", "quantity_qtl": 10}).json()
    n = len(api.get("/v2/loads/open").json())
    assert q["price_rs"] >= 200 and len(api.get("/v2/loads/open").json()) == n          # quote saves nothing
    assert api.post("/v2/quote", json={"pickup_id": "cc099", "drop_id": "cc099", "quantity_qtl": 5}).status_code == 422
    lid = api.post("/v2/loads", json={"farmer_id": farmer["id"], "pickup_id": farmer["village_id"],
                                      "drop_id": "mandi-muhana", "item": "onion", "quantity_qtl": 10}).json()["id"]
    assert api.post("/v2/loads", json={"farmer_id": farmer["id"], "pickup_id": farmer["village_id"],
                                       "drop_id": "mandi-muhana", "item": "onion", "quantity_qtl": 10}).json()["price_rs"] == q["price_rs"]
    api.post(f"/v2/loads/{lid}/accept", json={"rider_id": r1["id"], "vehicle_id": r1["vehicles"][0]["id"]})
    for step in ("start", "deliver"):
        api.post(f"/v2/loads/{lid}/{step}", json={"rider_id": r1["id"]})
    seen = api.get(f"/v2/loads/{lid}?user_id={farmer['id']}").json()
    assert seen["rider"]["rating_avg"] is None and seen["my_rating"] is None
    api.post("/v2/ratings", json={"load_id": lid, "from_user": farmer["id"], "stars": 4, "comment": "समय पर"})
    seen = api.get(f"/v2/loads/{lid}?user_id={farmer['id']}").json()
    assert seen["rider"]["rating_avg"] == 4.0 and seen["rider"]["rating_count"] == 1 and seen["my_rating"] == 4
    assert api.get(f"/v2/loads/{lid}").json().get("rider") is None                       # strangers: no phone


def test_s4_open_loads_for_a_rider(api):
    owner = api.post("/v2/login", json={"phone": "9000000001"}).json()     # farmer + rider, pickup 15 qtl
    rows = api.get(f"/v2/loads/open?rider_id={owner['id']}").json()
    assert rows and all(x["farmer_id"] != owner["id"] for x in rows)        # never their own loads
    assert all(x["pickup_at"] and x["drop_at"] and x["earn_rs"] == x["breakdown"]["driver_gets_rs"] for x in rows)
    assert all(x["fits"] == (x["quantity_qtl"] <= 15) for x in rows)
    fit = [x["pickup_km"] for x in rows if x["fits"]]
    assert fit == sorted(fit) and [x["fits"] for x in rows] == sorted((x["fits"] for x in rows), reverse=True)
    farmer, _ = users(api)
    assert api.get(f"/v2/loads/open?rider_id={farmer['id']}").status_code == 403   # farmers only: not a rider
    assert len(api.get("/v2/loads/open").json()) == 12


# ---------- S5: simulated tracking and voice ----------
def test_s5_tracking_moves_home_to_pickup_to_drop(api):
    farmer, riders = users(api)
    rider = riders[0]
    load = api.post("/v2/loads", json={"farmer_id": farmer["id"], "pickup_id": "v446969", "drop_id": "mandi-muhana",
                                       "item": "onion", "quantity_qtl": 6, "ready_at": "2026-12-27T09:00"}).json()
    url = f"/v2/loads/{load['id']}/track"
    assert api.get(f"{url}?user_id={farmer['id']}").json()["phase"] is None             # open: nothing to track
    api.post(f"/v2/loads/{load['id']}/accept", json={"rider_id": rider["id"], "vehicle_id": rider["vehicles"][0]["id"]})
    assert api.get(f"{url}?user_id={riders[1]['id']}").status_code == 403               # other riders: no
    t = api.get(f"{url}?user_id={farmer['id']}").json()
    assert t["phase"] == "waiting" and t["simulated"] and t["at"] == t["home"] and t["speedup"] == 10
    api.post(f"/v2/loads/{load['id']}/start", json={"rider_id": rider["id"]})
    km1, km2, kmph = t["to_pickup_km"], t["to_drop_km"], 30
    seen = []
    for km_driven in (km1 / 2, km1 + km2 / 2, km1 + km2 + 1):   # demo speed x10: real min = demo min / 10
        api.clock["now"] = NOW + timedelta(minutes=km_driven / kmph * 60 / 10)
        seen.append(api.get(f"{url}?user_id={farmer['id']}").json())
    assert [s["phase"] for s in seen] == ["to_pickup", "to_drop", "at_drop"]
    assert abs(seen[0]["km_left"] - km1 / 2) < 0.15 and abs(seen[1]["km_left"] - km2 / 2) < 0.15   # km to the next stop
    assert 0 < seen[0]["progress"] < seen[1]["progress"] < 1
    assert seen[2]["at"] == t["drop_at"] and seen[2]["status"] == "started"          # waits for "delivered"
    api.post(f"/v2/loads/{load['id']}/deliver", json={"rider_id": rider["id"]})
    assert api.get(f"{url}?user_id={rider['id']}").json()["phase"] == "delivered"


@pytest.mark.parametrize("text,mode,want", [
    ("जलसू से मुहाना मंडी 12 क्विंटल प्याज़", "farmer", ("v446969", "mandi-muhana", 12, "onion")),
    ("भट्टों की गली से जयपुर मंडी आठ क्विंटल आलू", "farmer", ("v144227", "mandi-muhana", 8, "potato")),
    ("फागी मंडी तक 20 क्विंटल गेहूं", "farmer", ("HOME", "mandi-phagi-3", 20, "wheat")),
    ("Jalsoo se Muhana mandi 15 quintal tomato", "farmer", ("v446969", "mandi-muhana", 15, "tomato")),
    ("दूदू से फागी जा रहा हूं", "rider", ("v313487", "mandi-phagi-3", None, None)),
    ("मैं मुहाना मंडी जा रहा हूँ 15 क्विंटल जगह है", "rider", (None, "mandi-muhana", 15, None)),
    ("बगरू जा रहा हूँ", "rider", (None, None, None, None)),        # not in the pack: nothing guessed
])
def test_s5_voice_sentence_to_fields(api, text, mode, want):
    me = api.post("/v2/login", json={"phone": "9000000002"}).json()    # Prakash Kumawat, home Jalsoo
    o = api.post("/v2/voice", json={"text": text, "mode": mode, "user_id": me["id"]}).json()
    frm = me["village_id"] if want[0] == "HOME" else want[0]
    assert (o["from_id"], o["to_id"], o["quantity_qtl"], o["item"]) == (frm, *want[1:])
    assert o["reply"].startswith("समझा" if want[1] else "समझ नहीं")


def test_s5_voice_time_words(api):
    o = api.post("/v2/voice", json={"text": "कल सुबह 10 क्विंटल बाजरा मुहाना मंडी", "mode": "farmer"}).json()
    assert o["when"] == "2026-12-28T07:00" and o["quantity_qtl"] == 10 and "from" in o["missing"]
    assert api.post("/v2/voice", json={"text": "शाम 5 बजे", "mode": "rider"}).json()["when"] == "2026-12-27T17:00"
    assert api.post("/v2/voice", json={"text": "x", "mode": "boss"}).status_code == 422


# ---------- S6: demo reset, farmer's empty vehicle ----------
def test_s6_demo_reset_restores_the_seed(api, monkeypatch):
    farmer, riders = users(api)
    lid = api.get("/v2/loads/open").json()[0]["id"]
    api.post(f"/v2/loads/{lid}/accept", json={"rider_id": riders[0]["id"], "vehicle_id": riders[0]["vehicles"][0]["id"]})
    api.post("/v2/loads", json={"farmer_id": farmer["id"], "pickup_id": "v446969", "drop_id": "mandi-muhana",
                                "item": "onion", "quantity_qtl": 3})
    assert api.post("/v2/demo/reset", json={"confirm": "yes"}).status_code == 422          # needs the word
    out = api.post("/v2/demo/reset", json={"confirm": "RESET"}).json()
    assert (out["users"], out["vehicles"], out["open_loads"], out["load_requests"], out["ride_offers"], out["ratings"]) \
        == (14, 9, 12, 12, 0, 0)
    opened = api.get("/v2/loads/open").json()
    assert sorted(x["id"] for x in opened) == list(range(1, 13))                           # ids start again at 1
    assert api.post("/v2/login", json={"phone": "9000000001"}).status_code == 200
    monkeypatch.setenv("RURALLOAD_ALLOW_RESET", "0")
    assert api.post("/v2/demo/reset", json={"confirm": "RESET"}).status_code == 403


def test_s6_reset_refuses_real_users(api):
    import sqlite3
    c = sqlite3.connect(api.path)
    c.execute("update users set is_synthetic = 0 where id = 1")
    c.commit()
    assert api.post("/v2/demo/reset", json={"confirm": "RESET"}).status_code == 409
    assert len(api.get("/v2/users").json()) == 14


def test_s6_farmer_with_vehicle_offers_empty_ride_and_takes_a_load(api):
    owner = api.post("/v2/login", json={"phone": "9000000001"}).json()                     # Suresh Yadav, pickup 15 qtl
    assert owner["roles"] == ["farmer", "rider"] and owner["vehicles"]
    ride = api.post("/v2/rides", json={"user_id": owner["id"], "vehicle_id": owner["vehicles"][0]["id"],
                                       "from_id": owner["village_id"], "to_id": "mandi-muhana", "free_qtl": 15}).json()
    on_way = api.get(f"/v2/rides/{ride['id']}/loads").json()["loads"]
    assert on_way and all(x["farmer_id"] != owner["id"] for x in on_way)                   # never his own loads
    x = on_way[0]
    got = api.post(f"/v2/loads/{x['id']}/accept", json={"rider_id": owner["id"], "vehicle_id": owner["vehicles"][0]["id"]})
    assert got.status_code == 200 and got.json()["status"] == "accepted"
    mine = api.get(f"/v2/loads/mine?user_id={owner['id']}").json()
    assert any(m["id"] == x["id"] and m["rider_id"] == owner["id"] for m in mine)          # shows up as his trip


# ---------- S7a: forecast ----------
def test_s7a_forecast_uses_the_tested_method_and_labels_synthetic(api):
    f = api.get("/v2/forecast").json()
    assert f["available"] and f["synthetic"] and f["real_data_until"] == "2025-11-02" and f["synthetic_weeks"] > 50
    by = {c["crop"]: c for c in f["crops"]}
    assert set(by) == {"wheat", "mustard", "bajra", "onion", "potato", "tomato"}
    assert by["wheat"]["method"] == "xgboost" and by["onion"]["method"] == "moving_average_4w"   # per real back-test
    assert all(len(c["weeks"]) == 4 and all(w["tonnes"] >= 0 for w in c["weeks"]) for c in f["crops"])
    assert all(c["level"] in ("busy", "normal", "quiet") and 0 < c["model_wape"] < 1 for c in f["crops"])
    assert by["wheat"]["level"] == "quiet"           # December: wheat is not harvest time (rabi, Mar-May)
    assert api.get("/v2/forecast?weeks=20").status_code == 422


def test_demo_speed_switch_moves_the_vehicle_faster(api):
    farmer, riders = users(api)
    r = riders[0]
    lid = api.post("/v2/loads", json={"farmer_id": farmer["id"], "pickup_id": "v446969", "drop_id": "mandi-muhana",
                                      "item": "onion", "quantity_qtl": 6}).json()["id"]
    api.post(f"/v2/loads/{lid}/accept", json={"rider_id": r["id"], "vehicle_id": r["vehicles"][0]["id"]})
    api.post(f"/v2/loads/{lid}/start", json={"rider_id": r["id"]})
    api.clock["now"] = NOW + timedelta(minutes=2)
    slow = api.get(f"/v2/loads/{lid}/track?user_id={farmer['id']}").json()
    fast = api.get(f"/v2/loads/{lid}/track?user_id={farmer['id']}&speed=60").json()
    assert slow["speedup"] == 10 and fast["speedup"] == 60 and fast["progress"] > slow["progress"]
    assert api.get(f"/v2/loads/{lid}/track?user_id={farmer['id']}&speed=500").status_code == 422
