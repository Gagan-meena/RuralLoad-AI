"""Fair cost sharing: no shipper on a shared trip pays more than their solo trip (T10)."""
import pytest
from app.pack import load_pack
from optimizer import pdptw
from optimizer.core import build_instance, path_cost
from optimizer.pricing import trip_money, solo_on_time, cap_at_solo, cost_shares, solo_cheapest_price


def test_cap_redistributes_excess():
    # Raw split of 900 by weight 1:1:1 = 300 each, but shipper "a" would pay only 100 alone.
    shares, uncovered = cap_at_solo(900, {"a": 1, "b": 1, "c": 1}, {"a": 100, "b": 1000, "c": 1000})
    assert shares["a"] == 100
    assert shares["b"] == shares["c"] == 400
    assert uncovered == 0
    assert abs(sum(shares.values()) - 900) < 1e-6


def test_cap_cascades():
    # After capping "a", "b" goes over its solo cost too and must be capped in turn.
    # Raw 250/250/500 -> cap a at 100 -> b would pay 300 > 280 -> cap b -> c pays 620.
    shares, _ = cap_at_solo(1000, {"a": 1, "b": 1, "c": 2}, {"a": 100, "b": 280, "c": 5000})
    assert shares["a"] == 100 and shares["b"] == 280
    assert abs(shares["c"] - 620) < 1e-6


def test_cap_reports_gap_when_trip_beats_no_one():
    shares, uncovered = cap_at_solo(1000, {"a": 1, "b": 1}, {"a": 300, "b": 400})
    assert shares == {"a": 300, "b": 400}
    assert uncovered == 300


@pytest.mark.slow
def test_no_shipper_pays_more_than_solo_on_real_day():
    inst = build_instance(load_pack(), "2026-12-01")
    routes, _, _ = pdptw.solve(inst, time_limit_s=3)
    for r in routes:
        shares = cost_shares(inst, r)
        for b in shares.values():
            if b["solo_trip_cost_rs"] is not None:
                assert b["share_rs"] <= b["solo_trip_cost_rs"]
        if all(b["trip_uncovered_rs"] == 0 for b in shares.values()):
            assert abs(sum(b["share_rs"] for b in shares.values()) - r["cost"]) <= len(shares)


@pytest.mark.slow
def test_solo_price_is_cheapest_vehicle_and_cap_holds_for_every_shipper():
    """Fix 1: one solo price (cheapest compatible vehicle) for cap, saving and breakdown."""
    sc = load_pack()
    for day in ("2026-12-01", "2026-12-02", "2026-12-03"):
        inst = build_instance(sc, day)
        for k in range(len(inst.shipments)):
            cost, v, nodes = solo_cheapest_price(inst, k)
            fits = [u for u in range(inst.V) if inst.compatible(u, k)]
            timely = [u for u in fits if solo_on_time(inst, u, k)]   # same times/windows as OR-Tools
            assert cost == min(path_cost(inst, u, nodes) for u in (timely or fits))
            if inst.shipments[k]["load_type"] == "livestock":
                assert inst.vehicles[v]["allows_livestock"]
        routes, _, _ = pdptw.solve(inst, time_limit_s=2)
        for r in routes:
            for sid, b in cost_shares(inst, r).items():
                k = next(i for i, s in enumerate(inst.shipments) if s["id"] == sid)
                assert b["solo_trip_cost_rs"] == round(solo_cheapest_price(inst, k)[0])
                assert b["base_rs"] <= b["solo_trip_cost_rs"]                        # cap on the base
                assert b["price_rs"] <= b["solo_price_rs"] + 1                       # cap holds after margin
                assert b["saving_vs_solo_rs"] == b["solo_price_rs"] - b["price_rs"]


@pytest.mark.slow
def test_min_fare_applies_to_a_very_short_load_but_never_above_solo():
    """Step 2b-1: a load whose drop is under 1 km from its pickup pays at least min_fare_rs (200),
    capped at its solo price; every price in the day respects both bounds."""
    sc = load_pack()
    assert sc["pricing"]["min_fare_rs"] == 200
    short = next(s for s in sc["shipments"]
                 if s["origin"] == "pack" and len(s["destinations"]) == 1 and s["load_type"] != "livestock"
                 and s["pickup_id"] != s["destinations"][0]
                 and build_instance(sc, s["day"], shipment_ids={s["id"]}).lkm(s["pickup_id"], s["destinations"][0]) < 1)
    inst = build_instance(sc, short["day"])
    routes, _, _ = pdptw.solve(inst, time_limit_s=2)
    seen = False
    for r in routes:
        for sid, b in cost_shares(inst, r).items():
            assert min(200, b["solo_price_rs"]) - 1 <= b["price_rs"] <= b["solo_price_rs"] + 1   # min fare is on the price
            if sid == short["id"]:
                seen = True
                assert b["direct_km"] < 1 and b["share_before_cap_rs"] < 200
                assert b["min_fare_applied"] and abs(b["price_rs"] - min(200, b["solo_price_rs"])) <= 1
    assert seen


def test_min_fare_floor_keeps_shares_adding_up_to_the_trip():
    shares, gap = cap_at_solo(1000, {"a": 1, "b": 50, "c": 49}, {"a": 500, "b": 900, "c": 900}, floor=200)
    assert shares["a"] == 200 and gap == 0 and abs(sum(shares.values()) - 1000) < 1e-6
    shares, gap = cap_at_solo(1000, {"a": 1, "b": 50, "c": 49}, {"a": 150, "b": 900, "c": 900}, floor=200)
    assert shares["a"] == 150                      # floor never above solo
    shares, gap = cap_at_solo(300, {"a": 1, "b": 1, "c": 1}, {"a": 900, "b": 900, "c": 900}, floor=200)
    assert all(v == 200 for v in shares.values()) and gap == -300   # fares alone exceed the trip


FIELDS_ADD_UP = ("fuel_rs", "driver_time_rs", "wear_rs")


def _same_load_two_roles():
    """One produce load, booked once as a farmer and once as a merchant, each priced on its own trip."""
    sc = load_pack()
    ship = next(s for s in sc["shipments"] if s["origin"] == "pack" and s["load_type"] == "produce"
                and len(s["destinations"]) == 1)
    out = {}
    for role in ("farmer", "merchant"):
        sc2 = sc | {"shipments": [ship | {"id": "x", "shipper_role": role}]}
        inst = build_instance(sc2, ship["day"])
        routes, _, _ = pdptw.solve(inst, time_limit_s=1)
        out[role] = cost_shares(inst, routes[0])["x"]
    return out


@pytest.mark.slow
def test_farmer_pays_less_than_merchant_and_breakdown_adds_up():
    """Step 2b-2: price = base x (1 + margin[role]); the margin is the platform fee; the driver gets
    the base. fuel + driver time + wear = base; base + fee = price."""
    b = _same_load_two_roles()
    f, m = b["farmer"], b["merchant"]
    assert f["base_rs"] == m["base_rs"] and f["price_rs"] < m["price_rs"]
    assert (f["margin_pct"], m["margin_pct"]) == (5.0, 15.0)
    for x in (f, m):
        assert sum(x[k] for k in FIELDS_ADD_UP) == x["base_rs"]
        assert x["base_rs"] + x["platform_fee_rs"] == x["price_rs"]
        assert x["price_rs"] <= x["solo_price_rs"]                           # cap after margin
        assert {"quantity_qtl", "direct_km", "share_pct", "pricing_mode", "min_fare_applied",
                "saving_vs_solo_rs"} <= x.keys()


@pytest.mark.slow
def test_driver_gets_full_trip_cost_when_the_cap_applies():
    """Capped shippers' shortfall: first the uncapped shippers (within their caps), then the platform
    fees; platform_subsidy_rs if the fees are not enough. The driver always gets the trip cost."""
    sc = load_pack()
    capped_trips = subsidy = 0
    for day in ("2026-12-01", "2026-12-02", "2026-12-03"):
        inst = build_instance(sc, day)
        routes, _, _ = pdptw.solve(inst, time_limit_s=2)
        for r in routes:
            shares = cost_shares(inst, r)
            t = trip_money(shares)
            assert t["driver_gets_rs"] >= round(r["cost"])                         # full trip cost
            assert t["trip_fee_to_driver_rs"] + t["platform_subsidy_rs"] == t["trip_uncovered_rs"]
            assert t["trip_platform_fee_kept_rs"] == t["trip_platform_fee_rs"] - t["trip_fee_to_driver_rs"]
            for b in shares.values():
                assert b["price_rs"] <= b["solo_price_rs"] + 1
            if any(b["capped_at_solo"] for b in shares.values()):
                capped_trips += 1
            subsidy += t["platform_subsidy_rs"]
    assert capped_trips > 0
