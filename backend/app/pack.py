"""Load data pack v2.1 (data/pack/) into the in-memory scenario the API and optimizer use.

Real:      locations (PMGSY points + the team-confirmed Muhana point), settings.json values.
Synthetic: users, vehicles, shipments, farm jobs, ratings (every row is_synthetic = true).
Derived here, from settings.json: vehicle running-cost rates, livestock space units, livestock weight.
`max_heads` in vehicles.csv is ignored: livestock capacity is `max_livestock_units` (SCOPE_V2 §11 item 5).
`check_pack` re-checks the loaded data independently of the generator's own _checks.json.
"""
import csv
import json
import os
from collections import defaultdict
from pathlib import Path

from optimizer.distances import haversine_km

from .settings import PACK_DIR, animals, livestock_units, load_settings, vehicle_cost_rates

REAL_LABEL = "Real (PMGSY / VAHAN / CEDA / Delhivery)"
DEMO_LABEL = "Demo data"
MAX_DESTINATIONS = 3


def _rows(path: Path) -> list[dict]:
    with open(path, encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def _flag(x) -> bool:
    return str(x).strip() in ("1", "true", "True")


def _ratings(rows):
    agg = defaultdict(list)
    for r in rows:
        agg[r["to_user"]].append(int(r["stars"]))
    return {u: (round(sum(v) / len(v), 2), len(v)) for u, v in agg.items()}


def load_pack(pack_dir: Path | str | None = None) -> dict:
    pack = Path(pack_dir or PACK_DIR)
    syn = pack / "synthetic"
    s = load_settings(str(pack))

    locations = []
    for r in _rows(syn / "locations.csv"):
        team = r["id"] == "mandi-muhana"
        locations.append({
            "id": r["id"], "name": r["name"], "type": r["type"],
            "lat": float(r["lat"]), "lon": float(r["lon"]), "block": r["block"],
            "coord_source": r["coord_source"], "is_synthetic": _flag(r["is_synthetic"]),
            "source_label": "Real (team-confirmed point)" if team else "Real (PMGSY)",
        })

    rating_rows = _rows(syn / "ratings.csv")
    rated = _ratings(rating_rows)
    users = []
    for r in _rows(syn / "users.csv"):
        avg, n = rated.get(r["id"], (None, 0))
        users.append({
            "id": r["id"], "role": r["role"], "name": r["name"], "village_id": r["village_id"] or None,
            "land_acres": float(r["land_acres"]) if r["land_acres"] else None,
            "verification_type": r["verification_type"], "verified": _flag(r["verified"]),
            "verification_mode": "demo", "language": r["language"],
            "rating_avg": avg, "rating_count": n,
            "is_synthetic": _flag(r["is_synthetic"]), "source_label": DEMO_LABEL,
            # demo IDs and phone numbers stay server-side (see public_user)
            "_verification_value": r["verification_value"], "_phone": r["phone"],
        })
    names = {u["id"]: u["name"] for u in users}

    vehicles = []
    for r in _rows(syn / "vehicles.csv"):
        kmpl = float(r["mileage_kmpl"])
        wear = float(r["wear_rs_per_km"]) if r["wear_rs_per_km"] else None
        vehicles.append({
            "id": r["id"], "driver_id": r["driver_id"], "owner": names.get(r["driver_id"], r["driver_id"]),
            "type": r["type"], "example_model": r["example_model"],
            "capacity_qtl": float(r["capacity_qtl"]), "mileage_kmpl": kmpl, "fuel": r["fuel"],
            "home_id": r["home_id"],
            "available_from_min": int(r["available_from_min"]), "available_to_min": int(r["available_to_min"]),
            "allows_livestock": _flag(r["allows_livestock"]),
            "max_livestock_units": float(r["max_livestock_units"] or 0),
            "implements": [x for x in r["implements"].split("|") if x],
            "rating_avg": float(r["rating_avg"]) if r["rating_avg"] else None,
            "driver_hours_today": 0.0,
            "is_synthetic": _flag(r["is_synthetic"]), "origin": "pack", "source_label": DEMO_LABEL,
        } | vehicle_cost_rates(r["type"], kmpl, wear, s))

    shipments = [shipment_record(r, s, origin="pack") for r in _rows(syn / "shipments.csv")]

    farm_jobs = [{
        "id": r["id"], "farmer_id": r["farmer_id"], "village_id": r["village_id"], "job_type": r["job_type"],
        "acres": float(r["acres"]), "preferred_date": r["preferred_date"], "needs_implement": r["needs_implement"],
        "est_rate_rs_per_acre": float(r["est_rate_rs_per_acre"]), "status": r["status"],
        "is_synthetic": _flag(r["is_synthetic"]), "source_label": DEMO_LABEL,
    } for r in _rows(syn / "farm_jobs.csv")]

    fb = s["routing_fallback"]
    return {
        "source": "data/pack v2.1",
        "locations": locations, "users": users, "vehicles": vehicles, "shipments": shipments,
        "farm_jobs": farm_jobs, "ratings_count": len(rating_rows),
        "pricing": {"min_fare_rs": s["pricing"]["min_fare_rs"]["value"],
                    "d1_saving_split": s["pricing"]["d1_saving_split"]["value"],
                    "margin": {r: m for r, m in s["pricing"]["margin"].items() if r != "assumption"}},
        "routing": {"road_factor": fb["road_factor"], "speed_kmph": fb["avg_speed_kmph"],
                    # real Delhivery actual/OSRM factor by start hour; used on OSRM times only
                    "osrm_hour_factor": {int(h): f for h, f in
                                         s["travel_time_factor_vs_osrm"]["by_start_hour_short_trips"].items()},
                    # straight-line fallback only; TRAFFIC_MODE env overrides settings.json
                    "traffic_mode": os.getenv("TRAFFIC_MODE", s["traffic_mode"]["value"]),
                    "demo_factors": {k: v for k, v in s["traffic_demo_factors"].items() if isinstance(v, (int, float))
                                     and not isinstance(v, bool)},
                    "buffer_pct": s["traffic_buffer_pct"]["value"]},
        "pack_checks": json.loads((syn / "_checks.json").read_text()),
        "pack_meta": json.loads((syn / "_meta.json").read_text()) if (syn / "_meta.json").exists() else None,
    }


def shipment_record(r: dict, s: dict, origin: str = "user") -> dict:
    """One shipment (CSV row or API input) in the planner's shape. `destinations` is ordered as
    entered; `drop_id` is set only for a single drop (S2/S3); S1 multi-drop keeps it None."""
    dests = r["destinations"].split("|") if isinstance(r["destinations"], str) else list(r["destinations"])
    load_type = r["load_type"]
    heads = int(r.get("heads") or 0)
    out = {
        "id": r["id"], "order_id": r.get("order_id") or r["id"], "day": r["day"],
        "shipper_id": r.get("shipper_id") or None, "shipper_role": r["shipper_role"],
        "load_type": load_type, "commodity": r["commodity"],
        "quantity_qtl": float(r["quantity_qtl"]), "heads": heads,
        "pickup_id": r["pickup_id"], "destinations": dests,
        "drop_id": dests[0] if len(dests) == 1 else None,
        "perishable": _flag(r["perishable"]),
        "ready_min": int(r["ready_min"]), "deadline_min": int(r["deadline_min"]),
        # legacy field the dashboard and return-load metrics read
        "kind": {"goods": "return_load"}.get(load_type, load_type),
        "livestock_units": livestock_units(r["commodity"], heads, s) if load_type == "livestock" else 0.0,
        "is_synthetic": _flag(r.get("is_synthetic", 0)),
    }
    if r.get("drop_quantities_qtl"):
        out["drop_quantities_qtl"] = [float(q) for q in r["drop_quantities_qtl"]]
    # how a multi-drop load is divided over its destinations (the pack has no per-drop quantity)
    out["split_mode"] = "single" if len(dests) == 1 else "given" if r.get("drop_quantities_qtl") else "equal_default"
    out["origin"] = origin
    out["source_label"] = DEMO_LABEL if origin == "pack" else "User entry"
    return out


def public_user(u: dict) -> dict:
    """User record without phone and with the (demo) verification number masked (SECURITY.md §6b)."""
    out = {k: v for k, v in u.items() if not k.startswith("_")}
    val = u.get("_verification_value") or ""
    out["verification_masked"] = ("•" * max(len(val) - 4, 0) + val[-4:]) if val else None
    return out


def check_pack(sc: dict, pack_dir: Path | str | None = None) -> dict:
    """Independent re-check of the pack's own rows (entries added through the API are skipped).
    Every value must be 0 except muhana_entries (= 1)."""
    s = load_settings(str(pack_dir or PACK_DIR))
    loc_ids = {l["id"] for l in sc["locations"]}
    user_ids = {u["id"] for u in sc["users"]}
    veh = [v for v in sc["vehicles"] if v.get("origin") == "pack"]
    max_cap = max(v["capacity_qtl"] for v in veh)
    mu = s["locations"]["muhana_mandi"]
    mandis = [l for l in sc["locations"] if l["type"] == "mandi"]
    near_muhana = [m for m in mandis if haversine_km((m["lat"], m["lon"]), (mu["lat"], mu["lon"])) <= mu["merge_radius_km"]]
    muhana = next((l for l in sc["locations"] if l["id"] == "mandi-muhana"), None)

    ships = [x for x in sc["shipments"] if x.get("origin") == "pack"]
    lots = defaultdict(set)
    for x in ships:
        lots[x["order_id"]].add((x["day"], x["shipper_id"], x["pickup_id"], tuple(x["destinations"]), x["commodity"]))

    return {
        "muhana_entries": len(near_muhana),
        "muhana_not_at_settings_point": int(muhana is None or (muhana["lat"], muhana["lon"]) != (mu["lat"], mu["lon"])),
        "unknown_location_refs": sum(1 for x in ships for lid in [x["pickup_id"], *x["destinations"]] if lid not in loc_ids)
        + sum(1 for v in veh if v["home_id"] not in loc_ids)
        + sum(1 for u in sc["users"] if u["village_id"] and u["village_id"] not in loc_ids),
        "unknown_user_refs": sum(1 for x in ships if x["shipper_id"] not in user_ids)
        + sum(1 for v in veh if v["driver_id"] not in user_ids),
        "loads_bigger_than_any_vehicle": sum(1 for x in ships if x["quantity_qtl"] > max_cap),
        "livestock_loads_no_vehicle": sum(
            1 for x in ships if x["load_type"] == "livestock"
            and not any(v["allows_livestock"] and v["max_livestock_units"] >= x["livestock_units"]
                        and v["capacity_qtl"] >= x["quantity_qtl"] for v in veh)),
        "livestock_unknown_animal": sum(1 for x in ships if x["load_type"] == "livestock"
                                        and (x["commodity"] not in animals(s) or x["heads"] <= 0)),
        "lots_inconsistent": sum(1 for v in lots.values() if len(v) > 1),
        "bad_destinations": sum(1 for x in ships if not 1 <= len(x["destinations"]) <= MAX_DESTINATIONS
                                or len(set(x["destinations"])) != len(x["destinations"])
                                or x["pickup_id"] in x["destinations"]),
        "bad_time_windows": sum(1 for x in ships if x["deadline_min"] <= x["ready_min"]),
        "synthetic_rows_not_flagged": sum(1 for x in [*ships, *veh, *sc["users"]] if not x["is_synthetic"]),
        "pack_rows_missing": int(not ships or not veh),
        "real_locations_flagged_synthetic": sum(1 for l in sc["locations"] if l["is_synthetic"]),
    }
