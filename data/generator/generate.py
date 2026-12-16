"""Synthetic RuralFreight-India scenario generator.

Every record written here is SYNTHETIC (is_synthetic = true). Town coordinates come from
OpenStreetMap (© OpenStreetMap contributors, ODbL); village points are synthetic.

Usage:
    uv run python data/generator/generate.py --days 30 --seed 42 --out data/generated/scenario.json
"""
import argparse
import json
import math
import random
from datetime import date, timedelta

# Candidate pilot cluster around Jaipur. Coordinates from OpenStreetMap (Nominatim, 16 Dec 2026), ODbL.
# Muhana: market yard not mapped in OSM; location confirmed by the team on Google Maps (16 Dec 2026).
TOWNS = {
    "Muhana": (26.80630, 75.74921),
    "Chomu": (27.17266, 75.72036),
    "Bagru": (26.80880, 75.54231),
    "Phulera": (26.87509, 75.24555),
    "Sambhar": (26.91100, 75.18484),
}
# Destinations for produce (mandis). Input dealers sit in the same towns.
MANDIS = ["Muhana", "Chomu", "Phulera"]

# commodity -> (perishable, typical quantity range in quintals, share of requests)
PRODUCE = {
    "vegetables": (True, (5, 25), 0.35),
    "wheat": (False, (10, 40), 0.25),
    "mustard": (False, (8, 30), 0.15),
    "bajra": (False, (8, 30), 0.15),
    "milk": (True, (2, 8), 0.10),
}
INPUTS = {  # return loads from dealers in mandi towns to villages
    "fertilizer": (5, 20),
    "seeds": (2, 10),
    "cattle_feed": (5, 15),
}
VEHICLES = {  # type -> (capacity in quintals, cost per km in rupees, share of fleet)
    "tempo": (25, 18, 0.5),
    "tractor": (40, 22, 0.35),
    "small_truck": (70, 30, 0.15),
}


def jitter(lat, lon, km, rng):
    """Random point within roughly `km` of (lat, lon)."""
    r = km * math.sqrt(rng.random())
    t = rng.random() * 2 * math.pi
    dlat = (r * math.cos(t)) / 111.0
    dlon = (r * math.sin(t)) / (111.0 * math.cos(math.radians(lat)))
    return round(lat + dlat, 5), round(lon + dlon, 5)


def pick(weights, rng):
    keys = list(weights)
    return rng.choices(keys, weights=[weights[k] for k in keys])[0]


def generate(days=30, n_villages=50, n_vehicles=40, req_per_day=(18, 30),
             returns_per_day=(3, 7), seed=42, start=date(2026, 12, 1)):
    rng = random.Random(seed)
    locations = []
    for name, (lat, lon) in TOWNS.items():
        locations.append({"id": f"town-{name.lower()}", "name": name, "type": "mandi" if name in MANDIS else "town",
                          "lat": lat, "lon": lon})
    town_names = list(TOWNS)
    for i in range(n_villages):
        base = town_names[i % len(town_names)]
        lat, lon = jitter(*TOWNS[base], 15, rng)
        locations.append({"id": f"v{i + 1:03d}", "name": f"Village {i + 1} (near {base})", "type": "village",
                          "lat": lat, "lon": lon})
    villages = [l for l in locations if l["type"] == "village"]
    mandi_ids = [f"town-{m.lower()}" for m in MANDIS]

    vehicles = []
    vshare = {k: v[2] for k, v in VEHICLES.items()}
    for i in range(n_vehicles):
        vt = pick(vshare, rng)
        cap, cpk, _ = VEHICLES[vt]
        home = rng.choice(villages)
        allowed = list(PRODUCE) + list(INPUTS)
        if vt == "tractor":  # assume tractor trolleys are not used for milk
            allowed = [c for c in allowed if c != "milk"]
        vehicles.append({"id": f"veh{i + 1:03d}", "owner": f"Transporter {i + 1}", "type": vt,
                         "capacity_qtl": cap, "cost_per_km": cpk, "home_id": home["id"],
                         "available_from_min": 5 * 60, "available_to_min": 21 * 60,
                         "allowed_commodities": allowed, "is_synthetic": True})

    pshare = {k: v[2] for k, v in PRODUCE.items()}
    shipments = []
    sid = 0
    for d in range(days):
        day = (start + timedelta(days=d)).isoformat()
        for _ in range(rng.randint(*req_per_day)):
            c = pick(pshare, rng)
            perishable, (qlo, qhi), _ = PRODUCE[c]
            v = rng.choice(villages)
            ready = rng.randint(5 * 60, 10 * 60)
            window = rng.randint(180, 300) if perishable else rng.randint(360, 600)
            sid += 1
            shipments.append({"id": f"s{sid:05d}", "day": day, "kind": "produce",
                              "shipper_role": rng.choice(["farmer", "farmer", "farmer", "fpo"]),
                              "pickup_id": v["id"], "drop_id": rng.choice(mandi_ids), "commodity": c,
                              "quantity_qtl": rng.randint(qlo, qhi), "perishable": perishable,
                              "ready_min": ready, "deadline_min": min(ready + window, 20 * 60),
                              "is_synthetic": True})
        for _ in range(rng.randint(*returns_per_day)):
            c = rng.choice(list(INPUTS))
            qlo, qhi = INPUTS[c]
            ready = rng.randint(9 * 60, 13 * 60)
            sid += 1
            shipments.append({"id": f"s{sid:05d}", "day": day, "kind": "return_load",
                              "shipper_role": "input_dealer", "pickup_id": rng.choice(mandi_ids),
                              "drop_id": rng.choice(villages)["id"], "commodity": c,
                              "quantity_qtl": rng.randint(qlo, qhi), "perishable": False,
                              "ready_min": ready, "deadline_min": min(ready + 480, 20 * 60),
                              "is_synthetic": True})
    return {"meta": {"name": "RuralFreight-India (synthetic pilot)", "seed": seed, "days": days,
                     "note": "All shipments and vehicles are synthetic. Town coordinates from OpenStreetMap (ODbL); villages are synthetic points near them."},
            "locations": locations, "vehicles": vehicles, "shipments": shipments}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=30)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--out", default="data/generated/scenario.json")
    a = ap.parse_args()
    sc = generate(days=a.days, seed=a.seed)
    with open(a.out, "w") as f:
        json.dump(sc, f, indent=1)
    n_ret = sum(s["kind"] == "return_load" for s in sc["shipments"])
    print(f"Wrote {a.out}: {len(sc['locations'])} locations, {len(sc['vehicles'])} vehicles, "
          f"{len(sc['shipments'])} shipments ({n_ret} return loads)")
