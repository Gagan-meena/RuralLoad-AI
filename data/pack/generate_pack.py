"""Generate the RuralLoad AI data pack (synthetic data shaped by real reference values).

Real inputs:  real/arrivals.csv (CEDA, Jaipur district, monthly tonnes), reference/settings.json
Outputs:      synthetic/*.csv  (every row has is_synthetic=1)
Usage:        python generate_pack.py --seed 42 --month 12 --days 30 [--out DIR]
CSVs are written only after the data checks pass (results in _checks.json).
Only the Python standard library is needed.
"""
import argparse
import csv
import json
import math
import random
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE / "synthetic"
S = json.loads((HERE / "reference/settings.json").read_text())

# Muhana coordinates are from a published source; the others are approximate (verify on OpenStreetMap).
TOWNS = [
    ("mandi-muhana", "Muhana Mandi (Jaipur F&V)", "mandi", 26.8112, 75.7832, "indiamapia.com (Muhana, PIN 302029)"),
    ("mandi-chomu", "Chomu Krishi Upaj Mandi", "mandi", 27.1700, 75.7200, "approximate"),
    ("mandi-phulera", "Phulera Krishi Upaj Mandi", "mandi", 26.8700, 75.2400, "approximate"),
    ("town-bagru", "Bagru", "town", 26.8100, 75.5400, "approximate"),
    ("town-sambhar", "Sambhar", "town", 26.9100, 75.1900, "approximate"),
]
CROPS = ["wheat", "mustard", "bajra", "onion", "potato", "tomato"]
PERISHABLE = {"onion": False, "potato": False, "tomato": True, "wheat": False, "mustard": False, "bajra": False}
GOODS = {"fertilizer": (5, 20), "seeds": (2, 10), "cattle_feed": (5, 15), "pesticide": (1, 4), "construction_material": (10, 30)}
ANIMALS = {"cow": (1, 4), "buffalo": (1, 3), "goat": (5, 25), "sheep": (5, 25)}
VEH_MIX = None  # set from settings.json (VAHAN-based) in main()
FIRST = ["Ramesh", "Suresh", "Mahesh", "Govind", "Mohan", "Kailash", "Hanuman", "Bhagirath", "Shankar", "Ramdayal",
         "Sita", "Kamla", "Santosh", "Gopal", "Prakash", "Rajendra", "Babulal", "Madanlal", "Radheshyam", "Laxman"]
LAST = ["Jat", "Meena", "Gurjar", "Saini", "Kumawat", "Yadav", "Sharma", "Choudhary", "Mali", "Bairwa"]


def jitter(lat, lon, km, rng):
    r, t = km * math.sqrt(rng.random()), rng.random() * 2 * math.pi
    return round(lat + r * math.cos(t) / 111.0, 5), round(lon + r * math.sin(t) / (111.0 * math.cos(math.radians(lat))), 5)


def hav_km(a, b):
    la1, lo1, la2, lo2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 2 * 6371 * math.asin(math.sqrt(h)) * 1.3  # road factor


def traffic_factor(hour, near_mandi):
    f = S["traffic_demo_factors"]
    x = f["07-10"] if 7 <= hour < 10 else f["17-20"] if 17 <= hour < 20 else f["other"]
    if near_mandi and 5 <= hour < 9:
        x = max(x, f["near_mandi_05-09"])
    return x


def crop_mix(month):
    """Share of each crop in a month, from real CEDA Jaipur arrivals (average over years)."""
    tot = defaultdict(float)
    n = defaultdict(int)
    with open(HERE / "real/arrivals.csv") as fh:
        for r in csv.DictReader(fh):
            if int(r["date"][5:7]) == month:
                tot[r["commodity"]] += float(r["arrivals_tonnes"])
                n[r["commodity"]] += 1
    avg = {c: tot[c] / max(n[c], 1) for c in CROPS}
    s = sum(avg.values())
    return {c: avg[c] / s for c in CROPS}


def demo_farmer_id(rng, bad=False):
    d = "".join(str(rng.randint(0, 9)) for _ in range(11))
    return d + ("0" if bad else str(rng.randint(1, 9)))  # demo rule: ending in 0 fails verification


def demo_gstin(rng):
    pan = "".join(rng.choice("ABCDEFGHIJKLMNOPQRSTUVWXYZ") for _ in range(5)) + \
          "".join(str(rng.randint(0, 9)) for _ in range(4)) + rng.choice("ABCDEFGHIJKLMNOPQRSTUVWXYZ")
    return f"08{pan}{rng.randint(1, 9)}Z{rng.choice('0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ')}"  # 08 = Rajasthan


PENDING = {}  # file name -> rows; written only after the checks pass


def write(name, rows):
    PENDING[name] = rows
    print(f"  {name:28s} {len(rows):6d} rows")


def flush():
    """Write every pending CSV. Called only when all data checks passed, so a failing run
    never leaves a half-updated pack behind (SCOPE_V2 §11 item 9)."""
    OUT.mkdir(parents=True, exist_ok=True)
    for name, rows in PENDING.items():
        with open(OUT / name, "w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows(rows)


def main():
    global OUT
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--month", type=int, default=12, help="month to simulate (crop mix follows real arrivals)")
    ap.add_argument("--year", type=int, default=2026)
    ap.add_argument("--days", type=int, default=30)
    ap.add_argument("--out", default=str(OUT), help="output folder (default synthetic/)")
    a = ap.parse_args()
    OUT = Path(a.out)
    rng = random.Random(a.seed)

    # ---------- locations (REAL: PMGSY geotagged facilities, Jaipur district) ----------
    fac = list(csv.DictReader(open(HERE / "real/pmgsy/jaipur_rural_facilities.csv", encoding="utf-8")))
    near_blocks = {"Sambhar", "Dudu", "Phagi", "Sanganer", "Amber", "Jhotwara"}
    mu = S["locations"]["muhana_mandi"]
    locs = [{"id": "mandi-muhana", "name": "Muhana Mandi (Jaipur F&V)", "type": "mandi", "lat": mu["lat"], "lon": mu["lon"],
             "block": "Sanganer", "coord_source": mu["source"], "is_synthetic": 0}]
    seen = set()
    for k, f in enumerate([f for f in fac if f["subcategory"].lower().startswith("mandi") and f["block"] in near_blocks]):
        pt = (float(f["lat"]), float(f["lon"]))
        if hav_km(pt, (mu["lat"], mu["lon"])) / 1.3 <= mu["merge_radius_km"]:
            continue  # same place as Muhana: merged into the single Muhana entry
        if any(l["type"] == "mandi" and hav_km(pt, (l["lat"], l["lon"])) / 1.3 <= S["locations"]["dedupe_mandis_within_km"] for l in locs):
            continue
        locs.append({"id": f"mandi-{f['block'].lower()}-{k + 1}", "name": f"Notified mandi, {f['habitation']} ({f['block']})",
                     "type": "mandi", "lat": float(f["lat"]), "lon": float(f["lon"]), "block": f["block"],
                     "coord_source": "PMGSY geotagged facility", "is_synthetic": 0})
    for k, f in enumerate([f for f in fac if f["subcategory"] in ("Collection Centre or Pack House", "Warehouse", "Cold Storage")
                           and f["block"] in near_blocks]):
        locs.append({"id": f"cc{k + 1:03d}", "name": f"{f['subcategory']}, {f['habitation']} ({f['block']})",
                     "type": "collection_centre" if f["subcategory"].startswith("Collection") else f["subcategory"].lower().replace(" ", "_"),
                     "lat": float(f["lat"]), "lon": float(f["lon"]), "block": f["block"],
                     "coord_source": "PMGSY geotagged facility", "is_synthetic": 0})
    hq = [f for f in fac if f["subcategory"] == "Panchayat Headquarter" and f["block"] in near_blocks]
    rng.shuffle(hq)
    for f in hq:
        if f["habitation_id"] in seen or len([l for l in locs if l["type"] == "village"]) >= 60:
            continue
        seen.add(f["habitation_id"])
        locs.append({"id": f"v{f['habitation_id']}", "name": f"{f['habitation']} ({f['block']})", "type": "village",
                     "lat": float(f["lat"]), "lon": float(f["lon"]), "block": f["block"],
                     "coord_source": "PMGSY geotagged panchayat HQ", "is_synthetic": 0})
    for k, f in enumerate([f for f in fac if f["subcategory"] == "Veterinary Hospital" and f["block"] in near_blocks][:15]):
        locs.append({"id": f"vet{k + 1:02d}", "name": f"Veterinary hospital, {f['habitation']} ({f['block']})", "type": "veterinary",
                     "lat": float(f["lat"]), "lon": float(f["lon"]), "block": f["block"],
                     "coord_source": "PMGSY geotagged facility", "is_synthetic": 0})
    villages = [l for l in locs if l["type"] == "village"]
    mandis = [l for l in locs if l["type"] == "mandi"]
    local_markets = [l for l in locs if l["type"] in ("collection_centre", "warehouse", "cold_storage")]
    pos = {l["id"]: (l["lat"], l["lon"]) for l in locs}
    write("locations.csv", locs)

    # ---------- users ----------
    users = []

    def person():
        return f"{rng.choice(FIRST)} {rng.choice(LAST)}"

    phones = iter(range(1, 1000))

    def fake_phone():
        """Clearly fake demo numbers 90000 00001, 90000 00002, ... The random draw is kept so the rest
        of the pack (same seed) stays exactly as before."""
        rng.randint(100000000, 999999999)
        return f"9000000{next(phones):03d}"

    def land():  # mostly small holdings
        r = rng.random()
        return round(rng.uniform(0.5, 2.5) if r < 0.65 else rng.uniform(2.5, 5) if r < 0.85 else rng.uniform(5, 25), 1)

    for i in range(60):
        bad = i % 15 == 14
        users.append({"id": f"f{i + 1:03d}", "role": "farmer", "name": person(), "village_id": rng.choice(villages)["id"],
                      "land_acres": land(), "verification_type": "farmer_id", "verification_value": demo_farmer_id(rng, bad),
                      "verified": 0 if bad else 1, "language": "hi", "phone": fake_phone(),
                      "is_synthetic": 1})
    for i in range(3):
        users.append({"id": f"fpo{i + 1}", "role": "fpo", "name": f"{rng.choice(['Kisan', 'Krishak', 'Annadata'])} FPO {i + 1}",
                      "village_id": rng.choice(villages)["id"], "land_acres": round(rng.uniform(300, 900)),
                      "verification_type": "fpo_registration", "verification_value": f"FPO-RJ-{rng.randint(1000, 9999)}",
                      "verified": 1, "language": "hi", "phone": fake_phone(), "is_synthetic": 1})
    for i in range(10):
        users.append({"id": f"m{i + 1:02d}", "role": "merchant", "name": f"{person()} Traders",
                      "village_id": rng.choice(mandis)["id"], "land_acres": "", "verification_type": "gstin",
                      "verification_value": demo_gstin(rng), "verified": 1, "language": "hi",
                      "phone": fake_phone(), "is_synthetic": 1})
    for i in range(6):
        users.append({"id": f"d{i + 1:02d}", "role": "input_dealer", "name": f"{person()} Khad Beej Bhandar",
                      "village_id": rng.choice(mandis + local_markets)["id"], "land_acres": "",
                      "verification_type": "gstin", "verification_value": demo_gstin(rng), "verified": 1, "language": "hi",
                      "phone": fake_phone(), "is_synthetic": 1})
    drivers = []
    for i in range(40):
        u = {"id": f"dr{i + 1:02d}", "role": "driver", "name": person(), "village_id": rng.choice(villages)["id"],
             "land_acres": "", "verification_type": "driving_licence", "verification_value": f"RJ14 {rng.randint(2005, 2023)}{rng.randint(1000000, 9999999)}",
             "verified": 1, "language": "hi", "phone": fake_phone(), "is_synthetic": 1}
        users.append(u)
        drivers.append(u)
    write("users.csv", users)

    # ---------- vehicles ----------
    fm = S["fleet_mix_rural_jaipur"]
    gsplit = fm["goods_carrier_split_assumption"]
    gc = fm["goods_carrier"] + fm["three_wheeler_goods"]
    VEH_MIX = {"tractor_trolley": fm["tractor_trolley"], "tempo": gc * gsplit["tempo"],
               "pickup": gc * gsplit["pickup"], "small_truck": gc * gsplit["small_truck"]}
    vehicles = []
    for i, d in enumerate(drivers):
        vt = rng.choices(list(VEH_MIX), weights=list(VEH_MIX.values()))[0]
        spec = S["vehicles"][vt]
        lu = S["vehicle_livestock_units"].get(vt, 0)
        livestock = lu > 0 and (rng.random() < 0.4 or (vt == "small_truck" and not any(v["type"] == "small_truck" and v["allows_livestock"] for v in vehicles)))
        impl = rng.sample(["plough", "seeder", "harvester", "thresher"], k=rng.randint(1, 3)) if vt == "tractor_trolley" else []
        vehicles.append({"id": f"veh{i + 1:03d}", "driver_id": d["id"], "type": vt, "example_model": spec["example"],
                         "capacity_qtl": spec["capacity_qtl"], "mileage_kmpl": round(spec["mileage_kmpl"] * rng.uniform(0.9, 1.05), 1),
                         "fuel": spec["fuel"], "home_id": d["village_id"], "available_from_min": rng.choice([300, 360, 420]),
                         "available_to_min": rng.choice([1140, 1200, 1260]), "allows_livestock": int(livestock),
                         "max_livestock_units": lu if livestock else 0, "max_heads": int(lu // 1) if livestock else 0,
                         "implements": "|".join(impl),
                         "wear_rs_per_km": S["pricing"]["wear_rs_per_km"][vt], "rating_avg": round(rng.uniform(3.6, 4.9), 1),
                         "is_synthetic": 1})
    if not any(v["allows_livestock"] for v in vehicles if v["type"] == "small_truck"):
        cand = [v for v in vehicles if v["type"] in ("pickup", "tempo")][:1]
        for v in cand:  # guarantee one 8-unit livestock vehicle
            v.update({"type": "small_truck", "example_model": S["vehicles"]["small_truck"]["example"],
                      "capacity_qtl": S["vehicles"]["small_truck"]["capacity_qtl"], "allows_livestock": 1,
                      "max_livestock_units": S["vehicle_livestock_units"]["small_truck"],
                      "max_heads": S["vehicle_livestock_units"]["small_truck"],
                      "wear_rs_per_km": S["pricing"]["wear_rs_per_km"]["small_truck"]})
    max_lu = max(v["max_livestock_units"] for v in vehicles)
    max_cap = max(v["capacity_qtl"] for v in vehicles)
    write("vehicles.csv", vehicles)

    # ---------- shipments for the simulated month ----------
    mix = crop_mix(a.month)
    farmers = [u for u in users if u["role"] in ("farmer", "fpo")]
    dealers = [u for u in users if u["role"] in ("merchant", "input_dealer")]
    yld = S["crop_yield_qtl_per_acre"]
    shipments, sid = [], 0
    start = date(a.year, a.month, 1)
    share = S["farmer_quota"]["monthly_share_of_land_yield"]
    lot_max = S["fpo_lot_max_qtl"]["value"]
    grows, budget = {}, {}
    for f in farmers:
        crops = CROPS if f["role"] == "fpo" else list(dict.fromkeys(rng.choices(CROPS, weights=[mix[c] for c in CROPS], k=2)))
        grows[f["id"]] = crops
        for c in crops:
            budget[(f["id"], c)] = float(f["land_acres"] or 1) * yld[c]["qtl_per_acre"] * share
    for dd in range(a.days):
        day = (start + timedelta(days=dd)).isoformat()
        for _ in range(rng.randint(22, 34)):  # produce
            fpos = [u for u in farmers if u["role"] == "fpo"]
            smallholders = [u for u in farmers if u["role"] == "farmer"]
            pool = fpos if rng.random() < 0.08 else smallholders  # decide the shipper type first
            for _try in range(30):
                f = rng.choice(pool)
                crop = rng.choices(grows[f["id"]], weights=[mix[c] + 1e-3 for c in grows[f["id"]]])[0]
                left = budget[(f["id"], crop)]
                if left >= 2:
                    break
            else:
                continue
            want = rng.randint(40, 120) if f["role"] == "fpo" else rng.randint(3, int(max_cap))
            qty_total = int(min(want, left))
            budget[(f["id"], crop)] -= qty_total
            lots = []
            while qty_total > 0:
                q = min(qty_total, lot_max if f["role"] == "fpo" else int(max_cap))
                lots.append(q)
                qty_total -= q
            order_id = f"ord{sid + 1:05d}"
            multi = rng.random() < 0.12
            to_local = (not multi) and rng.random() < S["sale_destination_mix"]["local_market_or_collection_centre"]
            drops = [rng.choice(local_markets)["id"]] if to_local else rng.sample([m["id"] for m in mandis], k=2 if multi else 1)
            ready = rng.randint(300, 600)
            window = rng.randint(180, 300) if PERISHABLE[crop] else rng.randint(360, 600)
            for qty in lots:
              sid += 1
              shipments.append({"id": f"s{sid:05d}", "order_id": order_id, "day": day, "shipper_id": f["id"], "shipper_role": f["role"],
                              "load_type": "produce", "commodity": crop, "quantity_qtl": qty, "heads": 0,
                              "pickup_id": f["village_id"], "destinations": "|".join(drops), "perishable": int(PERISHABLE[crop]),
                              "ready_min": ready, "deadline_min": min(ready + window, 1200), "is_synthetic": 1})
        for _ in range(rng.randint(4, 9)):  # goods (return loads)
            d = rng.choice(dealers)
            g = rng.choice(list(GOODS))
            ready = rng.randint(540, 780)
            sid += 1
            shipments.append({"id": f"s{sid:05d}", "order_id": f"s{sid:05d}", "day": day, "shipper_id": d["id"], "shipper_role": d["role"],
                              "load_type": "goods", "commodity": g, "quantity_qtl": rng.randint(*GOODS[g]), "heads": 0,
                              "pickup_id": d["village_id"], "destinations": rng.choice(villages)["id"], "perishable": 0,
                              "ready_min": ready, "deadline_min": min(ready + 480, 1200), "is_synthetic": 1})
        for _ in range(rng.randint(0, 3)):  # livestock
            f = rng.choice([u for u in farmers if u["role"] == "farmer"])
            an = rng.choice(list(ANIMALS))
            unit = S["livestock_units_per_head"][an]
            heads = max(1, min(rng.randint(*ANIMALS[an]), int(max_lu // unit)))
            kg = heads * S["livestock_kg_per_head"][an]
            ready = rng.randint(360, 600)
            sid += 1
            shipments.append({"id": f"s{sid:05d}", "order_id": f"s{sid:05d}", "day": day, "shipper_id": f["id"], "shipper_role": "farmer",
                              "load_type": "livestock", "commodity": an, "quantity_qtl": round(kg / 100, 1), "heads": heads,
                              "pickup_id": f["village_id"], "destinations": rng.choice(villages + mandis)["id"], "perishable": 1,
                              "ready_min": ready, "deadline_min": ready + 60 * S["livestock_rules"]["max_trip_hours"],
                              "is_synthetic": 1})
    write("shipments.csv", shipments)

    # ---------- driver route intents (D1 / D3 demo cases) ----------
    intents = []
    for i in range(30):
        v = rng.choice(vehicles)
        dest = rng.choice(mandis + villages)["id"]
        used = 0 if i % 3 else round(v["capacity_qtl"] * rng.uniform(0.3, 0.7), 1)
        intents.append({"id": f"ri{i + 1:03d}", "day": (start + timedelta(days=rng.randrange(a.days))).isoformat(),
                        "vehicle_id": v["id"], "from_id": v["home_id"], "to_id": dest, "depart_min": rng.randint(330, 720),
                        "used_capacity_qtl": used, "mode": "D3" if used else "D1", "max_detour_km": rng.choice([10, 15, 20]),
                        "is_synthetic": 1})
    write("driver_route_intents.csv", intents)

    # ---------- farm jobs ----------
    jobs = []
    for i in range(120):
        f = rng.choice([u for u in farmers if u["role"] == "farmer"])
        jt = rng.choice(["jutai_ploughing", "buai_sowing", "katai_harvesting"])
        r = S["farm_work_rs_per_acre"][jt]
        acres = min(float(f["land_acres"]), round(rng.uniform(0.5, 6), 1))
        jobs.append({"id": f"job{i + 1:03d}", "farmer_id": f["id"], "village_id": f["village_id"], "job_type": jt,
                     "acres": acres, "preferred_date": (start + timedelta(days=rng.randrange(a.days))).isoformat(),
                     "needs_implement": {"jutai_ploughing": "plough", "buai_sowing": "seeder", "katai_harvesting": "harvester"}[jt],
                     "est_rate_rs_per_acre": rng.randint(r["low"], r["high"]), "status": "open", "is_synthetic": 1})
    write("farm_jobs.csv", jobs)

    # ---------- trip history (12 months) for ML: ETA, accept, cancel, ratings ----------
    trips, offers, ratings = [], [], []
    speed = S["road_speed_kmph"]
    for i in range(4000):
        v = rng.choice(vehicles)
        a_loc, b_loc = rng.sample(villages + mandis, 2)
        km = round(hav_km(pos[a_loc["id"]], pos[b_loc["id"]]), 1)
        road = rng.choices(["highway", "district", "village"], weights=[0.3, 0.45, 0.25])[0]
        hour = rng.choices(range(5, 21), weights=[3, 5, 6, 8, 8, 7, 6, 5, 5, 5, 5, 5, 6, 6, 5, 3])[0]
        dt = start - timedelta(days=rng.randint(1, 365))
        planned = km / speed[road] * 60
        near_mandi = b_loc["type"] == "mandi"
        real_f = S["travel_time_factor_vs_osrm"]["by_start_hour_short_trips"][str(hour)]
        actual = planned * real_f * rng.lognormvariate(0, 0.25) * (1.1 if dt.month in (7, 8) else 1.0)
        driver_rating = v["rating_avg"]
        lead_h = rng.uniform(0.5, 48)
        p_cancel = 1 / (1 + math.exp(-(-3.2 + 0.9 * (4.3 - driver_rating) + 0.02 * km - 0.02 * lead_h + (0.6 if dt.month in (7, 8) else 0))))
        cancelled = int(rng.random() < p_cancel)
        trips.append({"id": f"t{i + 1:05d}", "date": dt.isoformat(), "weekday": dt.weekday(), "hour": hour,
                      "vehicle_id": v["id"], "vehicle_type": v["type"], "from_id": a_loc["id"], "to_id": b_loc["id"],
                      "to_is_mandi": int(near_mandi), "road_type": road, "km": km, "planned_min": round(planned, 1),
                      "actual_min": "" if cancelled else round(actual, 1), "lead_time_h": round(lead_h, 1),
                      "driver_rating": driver_rating, "monsoon": int(dt.month in (7, 8)), "cancelled": cancelled,
                      "is_synthetic": 1})
        if not cancelled:
            s_user = rng.choice(farmers + dealers)
            ratings.append({"trip_id": f"t{i + 1:05d}", "from_user": s_user["id"], "to_user": v["driver_id"],
                            "stars": max(1, min(5, round(rng.gauss(driver_rating, 0.6)))), "is_synthetic": 1})
            ratings.append({"trip_id": f"t{i + 1:05d}", "from_user": v["driver_id"], "to_user": s_user["id"],
                            "stars": max(1, min(5, round(rng.gauss(4.3, 0.6)))), "is_synthetic": 1})
    for i in range(5000):  # load offers shown to drivers, with accept/reject
        v = rng.choice(vehicles)
        epk = rng.uniform(8, 45)
        detour = rng.uniform(0, 25)
        pickup_km = rng.uniform(0, 20)
        s_rating = rng.uniform(3, 5)
        z = -1.5 + 0.09 * epk - 0.08 * detour - 0.05 * pickup_km + 0.4 * (s_rating - 4)
        offers.append({"id": f"o{i + 1:05d}", "vehicle_id": v["id"], "earnings_per_km": round(epk, 2),
                       "detour_km": round(detour, 1), "pickup_km": round(pickup_km, 1), "shipper_rating": round(s_rating, 1),
                       "load_fill_pct": round(rng.uniform(10, 100)), "accepted": int(rng.random() < 1 / (1 + math.exp(-z))),
                       "is_synthetic": 1})
    write("trip_history.csv", trips)
    write("load_offers_history.csv", offers)
    write("ratings.csv", ratings)

    # ---------- booking history with injected fake farmers (fraud training) ----------
    bookings = []
    real_farmers = [u for u in users if u["role"] == "farmer"]
    fakes = rng.sample(real_farmers, 4)  # accounts that are really merchants
    for f in real_farmers:
        is_fake = f in fakes
        acres = float(f["land_acres"])
        for mth in range(1, 13):
            n = rng.randint(3, 6) if is_fake else rng.randint(0, 3)
            for _ in range(n):
                crop = rng.choice(CROPS) if is_fake else rng.choice(CROPS[:3] + ["onion"])
                qty = rng.randint(20, 80) if is_fake else max(1, int(rng.uniform(0.1, 0.5) * acres * S["crop_yield_qtl_per_acre"][crop]["qtl_per_acre"] / 3))
                pickup = rng.choice(villages)["id"] if is_fake else f["village_id"]
                dest = rng.choice(villages)["id"] if (is_fake and rng.random() < 0.4) else rng.choice(mandis + local_markets)["id"]
                bookings.append({"user_id": f["id"], "month": f"{a.year - 1}-{mth:02d}", "commodity": crop, "quantity_qtl": qty,
                                 "pickup_id": pickup, "destination_id": dest, "dest_is_mandi": int(dest.startswith("mandi")),
                                 "land_acres": acres, "is_fraud": int(is_fake), "is_synthetic": 1})
    write("booking_history.csv", bookings)

    # ---------- voice test phrases ----------
    phrases = [
        ("मुझे 20 क्विंटल गेहूं मुहाना मंडी भेजना है", "create_shipment", "commodity=wheat;qty=20;dest=mandi-muhana"),
        ("कल सुबह 15 क्विंटल सरसों चौमूं मंडी ले जानी है", "create_shipment", "commodity=mustard;qty=15;dest=Chomu mandi;when=tomorrow_morning"),
        ("10 क्विंटल प्याज फुलेरा और मुहाना दोनों मंडी में बेचना है", "create_shipment", "commodity=onion;qty=10;dest=Phulera mandi|Muhana mandi"),
        ("मेरी गाड़ी कब आएगी", "get_status", ""),
        ("किराया कितना लगेगा", "get_quote", ""),
        ("बुकिंग रद्द कर दो", "cancel_shipment", ""),
        ("हाँ बुक कर दो", "confirm", ""),
        ("नहीं अभी नहीं", "deny", ""),
        ("दो भैंस सांभर ले जानी हैं", "create_shipment", "load_type=livestock;animal=buffalo;heads=2;dest=Sambhar"),
        ("पाँच बीघा की जुताई करवानी है", "request_farm_job", "job=jutai_ploughing;area=5 bigha"),
        ("गेहूं की कटाई के लिए मशीन चाहिए", "request_farm_job", "job=katai_harvesting;crop=wheat"),
        ("बुवाई के लिए ट्रैक्टर चाहिए परसों", "request_farm_job", "job=buai_sowing;when=day_after_tomorrow"),
        ("मैं जयपुर जा रहा हूँ रास्ते में माल है क्या", "driver_route_loads", "dest=mandi-muhana;mode=D1"),
        ("मेरी गाड़ी में अभी 5 क्विंटल जगह है", "driver_route_loads", "free_qtl=5;mode=D3"),
        ("आस पास कोई माल है", "nearby_loads", "mode=D2"),
        ("टमाटर जल्दी खराब होते हैं जल्दी पहुंचाना है", "create_shipment", "commodity=tomato;perishable=1"),
        ("ड्राइवर को 5 स्टार दो", "rate", "stars=5"),
        ("खाद की 10 बोरी गांव भेजनी है", "create_shipment", "load_type=goods;commodity=fertilizer;qty=10 bags"),
        ("I want to send 30 quintal potato to Muhana", "create_shipment", "commodity=potato;qty=30;dest=mandi-muhana"),
        ("cancel my booking", "cancel_shipment", ""),
    ]
    write("voice_test_phrases.csv", [{"text": t, "intent": i, "slots": s, "is_synthetic": 1} for t, i, s in phrases])

    checks = run_checks(locs, vehicles, shipments, users, mu)
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "_checks.json").write_text(json.dumps(checks, indent=1))
    print("Checks:", checks)
    bad = [k for k, v in checks.items() if k not in ("muhana_entries", "farmer_crop_pairs_checked") and v]
    if bad or checks["muhana_entries"] != 1:
        raise SystemExit(f"Data checks failed - see {OUT / '_checks.json'}; no CSV was written")
    flush()
    (OUT / "_meta.json").write_text(json.dumps({"seed": a.seed, "month": a.month, "year": a.year, "days": a.days,
                                                "crop_mix_from_real_arrivals": {k: round(v, 3) for k, v in mix.items()}},
                                               indent=1))
    print("Crop mix for the month (from real CEDA arrivals):", {k: round(v, 2) for k, v in mix.items()})


def run_checks(locs, vehicles, shipments, users, mu):
    mandis = [l for l in locs if l["type"] == "mandi"]
    dup = sum(1 for i, a_ in enumerate(mandis) for b_ in mandis[i + 1:]
              if hav_km((a_["lat"], a_["lon"]), (b_["lat"], b_["lon"])) / 1.3 <= S["locations"]["dedupe_mandis_within_km"])
    muhana = sum(1 for m in mandis if hav_km((m["lat"], m["lon"]), (mu["lat"], mu["lon"])) / 1.3 <= mu["merge_radius_km"])
    lv = [v for v in vehicles if v["allows_livestock"]]
    no_livestock_vehicle = 0
    no_vehicle = 0
    for s_ in shipments:
        if s_["load_type"] == "livestock":
            units = s_["heads"] * S["livestock_units_per_head"][s_["commodity"]]
            if not any(v["max_livestock_units"] >= units and v["capacity_qtl"] >= s_["quantity_qtl"] for v in lv):
                no_livestock_vehicle += 1
        elif not any(not (s_["commodity"] == "milk" and v["type"] == "tractor_trolley") and v["capacity_qtl"] >= s_["quantity_qtl"]
                     for v in vehicles):
            no_vehicle += 1
    land = {u["id"]: float(u["land_acres"]) for u in users if u["role"] == "farmer"}
    tot = defaultdict(float)
    for s_ in shipments:
        if s_["load_type"] == "produce" and s_["shipper_id"] in land:
            tot[(s_["shipper_id"], s_["commodity"])] += s_["quantity_qtl"]
    over = sum(1 for (fid, c), q in tot.items() if q > land[fid] * S["crop_yield_qtl_per_acre"][c]["qtl_per_acre"])
    return {"duplicate_mandis_within_1km": dup, "muhana_entries": muhana, "livestock_loads_no_vehicle": no_livestock_vehicle,
            "loads_bigger_than_any_vehicle": no_vehicle, "farmer_crop_pairs_over_quota": over,
            "farmer_crop_pairs_checked": len(tot)}


if __name__ == "__main__":
    main()
