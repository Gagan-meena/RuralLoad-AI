"""V1: data pack v2.1 is adopted as-is and its fixes hold (SCOPE_V2 §11 items 1-5, 9)."""
import copy
import json

from app.pack import check_pack, load_pack
from app.settings import PACK_DIR, load_settings, num, vehicle_cost_rates
from optimizer.core import build_instance

SYN = PACK_DIR / "synthetic"


def test_generator_checks_all_pass():
    """§11 item 9: every _checks.json value is 0, except muhana_entries = 1 (and the count of pairs checked)."""
    checks = json.loads((SYN / "_checks.json").read_text())
    assert checks.pop("muhana_entries") == 1
    assert checks.pop("farmer_crop_pairs_checked") > 0
    assert checks and all(v == 0 for v in checks.values()), checks
    assert (SYN / "_meta.json").exists()   # only written after the checks passed


def test_independent_recheck_of_loaded_pack():
    """Our own re-check on the loaded data, not the generator's numbers."""
    checks = check_pack(load_pack())
    assert checks.pop("muhana_entries") == 1
    assert all(v == 0 for v in checks.values()), checks


def test_muhana_and_locations_are_real():
    sc = load_pack()
    mu = load_settings()["locations"]["muhana_mandi"]
    muhana = [l for l in sc["locations"] if l["id"] == "mandi-muhana"]
    assert len(muhana) == 1 and (muhana[0]["lat"], muhana[0]["lon"]) == (mu["lat"], mu["lon"]) == (26.8063, 75.74921)
    assert {l["type"] for l in sc["locations"]} <= {"mandi", "village", "collection_centre", "warehouse",
                                                   "cold_storage", "veterinary"}
    assert all(not l["is_synthetic"] and l["source_label"].startswith("Real") for l in sc["locations"])
    assert all(x["is_synthetic"] and x["source_label"] == "Demo data" for x in sc["shipments"] + sc["vehicles"])


def test_vehicle_costs_come_from_settings():
    sc, s = load_pack(), load_settings()
    diesel, driver = num(s["fuel"]["diesel_rs_per_litre"]), num(s["pricing"]["driver_rate_rs_per_hour"])
    for v in sc["vehicles"]:
        assert abs(v["fuel_rs_per_km"] - diesel / v["mileage_kmpl"]) < 1e-3
        assert abs(v["rs_per_km"] - (diesel / v["mileage_kmpl"] + v["wear_rs_per_km"])) < 1e-3
        assert abs(v["rs_per_min"] - driver / 60) < 1e-3
    dearer = copy.deepcopy(s)
    dearer["fuel"]["diesel_rs_per_litre"]["value"] = diesel * 2
    assert vehicle_cost_rates("pickup", 14.3, None, dearer)["rs_per_km"] > vehicle_cost_rates("pickup", 14.3, None, s)["rs_per_km"]
    assert vehicle_cost_rates("pickup", 14.3, None, s)["wear_rs_per_km"] == s["pricing"]["wear_rs_per_km"]["pickup"]


def test_livestock_space_in_units_not_heads():
    """§11 item 5: 25 goats = 5 units fit only the 8-unit small truck, never a 4-unit pickup,
    whatever max_heads said; max_heads is not loaded at all."""
    sc = load_pack()
    assert all("max_heads" not in v for v in sc["vehicles"])
    goats = next(s for s in sc["shipments"] if s["load_type"] == "livestock" and s["commodity"] == "goat" and s["heads"] == 25)
    assert goats["livestock_units"] == 5.0
    inst = build_instance(sc, goats["day"])
    k = next(i for i, s in enumerate(inst.shipments) if s["id"] == goats["id"])
    fits = {inst.vehicles[v]["id"] for v in range(inst.V) if inst.compatible(v, k)}
    assert fits == {v["id"] for v in sc["vehicles"] if v["allows_livestock"] and v["max_livestock_units"] >= 5}
    assert fits and all(next(v for v in sc["vehicles"] if v["id"] == f)["max_livestock_units"] == 8 for f in fits)
    # produce never goes on a livestock-only check: a small load fits every vehicle with the capacity
    potato = next(i for i, s in enumerate(inst.shipments) if s["load_type"] == "produce" and s["quantity_qtl"] <= 7.5)
    assert all(inst.compatible(v, potato) for v in range(inst.V))


def test_lots_share_order():
    """§11 item 7: FPO orders over the lot size are split into lots sharing order_id, each ≤ lot size."""
    sc, s = load_pack(), load_settings()
    lots = {}
    for x in sc["shipments"]:
        lots.setdefault(x["order_id"], []).append(x)
    multi = {o: xs for o, xs in lots.items() if len(xs) > 1}
    assert multi
    lot_max = num(s["fpo_lot_max_qtl"])
    for xs in multi.values():
        assert len({(x["day"], x["pickup_id"], tuple(x["destinations"]), x["commodity"]) for x in xs}) == 1
        assert all(x["quantity_qtl"] <= lot_max for x in xs if x["shipper_role"] == "fpo")
