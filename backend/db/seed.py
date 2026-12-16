"""Demo users, vehicles and open load requests for the simple app (step S1). Everything is_synthetic.

    uv run python backend/db/seed.py            # only if the DB is empty
    uv run python backend/db/seed.py --reset    # drop all tables and seed again (dev only)

People and vehicles are taken from the data pack (names, villages, vehicle specs); phones are new fake
numbers 90000000xx. Loads are around three hubs:
  Muhana  = Muhana Mandi (team point, pack id mandi-muhana)
  Chomu   = cc099 Biharipura collection centre (the pack has no Chomu location; 4.4 km away)
  Bagru   = APPROXIMATE point 26.8167, 75.5417 (not in the pack; team should check) - only used to
            pick nearby PMGSY villages, never stored.
Prices: app/simple_pricing.py (S2 rule: pickup -> drop on the smallest vehicle type that fits + margin,
minimum fare ₹200). `--reprice` re-prices the open loads of an existing DB with it.
"""
import argparse
import json
import random
import sys
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))   # backend/ on the path when run as a script

from sqlmodel import SQLModel, select  # noqa: E402

from app.quote import pack  # noqa: E402
from app.simple_pricing import price  # noqa: E402
from db.models import LoadRequest, User, Vehicle, now_ist  # noqa: E402
from db.session import init_db, make_engine, session  # noqa: E402
from optimizer.distances import haversine_km  # noqa: E402

FARMERS_PER_HUB = {"chomu": 3, "bagru": 3, "muhana": 2}     # 8 farmers
OWNER_VEHICLE_TYPES = ["pickup", "tractor_trolley", "tempo"]  # first farmer of each hub owns one
N_RIDERS = 6
N_LOADS = 12
CROPS = ["onion", "potato", "tomato", "wheat", "mustard", "bajra"]
SEED = 42


def _hubs(locs):
    return {"muhana": (locs["mandi-muhana"]["lat"], locs["mandi-muhana"]["lon"]),
            "chomu": (locs["cc099"]["lat"], locs["cc099"]["lon"]),
            "bagru": (26.8167, 75.5417)}


def _drops(hub):
    # nearest mandi for Chomu loads half the time, else the big Muhana F&V market
    return {"chomu": ["mandi-amber-4", "mandi-muhana"], "bagru": ["mandi-muhana"],
            "muhana": ["mandi-muhana", "mandi-sanganer-12"]}[hub]


def plan(today: datetime | None = None) -> dict:
    """What to insert (plain dicts, no DB): users, vehicles (by owner index), loads (by farmer index)."""
    p = pack()
    locs = {l["id"]: l for l in p["locations"]}
    hubs = _hubs(locs)
    at = lambda lid: (locs[lid]["lat"], locs[lid]["lon"])  # noqa: E731
    rng = random.Random(SEED)

    # 8 farmers: nearest pack farmers to each hub (no one picked twice)
    farmers, used = [], set()
    pool = [u for u in p["users"] if u["role"] == "farmer" and u["village_id"] in locs]
    for hub, n in FARMERS_PER_HUB.items():
        near = sorted(pool, key=lambda u: haversine_km(hubs[hub], at(u["village_id"])))
        pick = [u for u in near if u["id"] not in used][:n]
        used |= {u["id"] for u in pick}
        farmers += [{"pack_id": u["id"], "name": u["name"], "village_id": u["village_id"], "hub": hub} for u in pick]

    # vehicles of the 3 farmer-owners: first pack vehicle of each type
    owners = [next(i for i, f in enumerate(farmers) if f["hub"] == h) for h in FARMERS_PER_HUB]
    pv = p["vehicles"]
    owner_veh = [next(v for v in pv if v["type"] == t) for t in OWNER_VEHICLE_TYPES]
    taken = {v["id"] for v in owner_veh}

    # 6 riders: pack drivers whose vehicle lives nearest to any hub
    dist = lambda v: min(haversine_km(h, at(v["home_id"])) for h in hubs.values())  # noqa: E731
    names = {u["id"]: u["name"] for u in p["users"]}
    seen = {f["name"] for f in farmers}   # the pack repeats some names: keep the login list unambiguous
    rider_veh = []
    for v in sorted((v for v in pv if v["id"] not in taken and v["home_id"] in locs), key=dist):
        nm = names.get(v["driver_id"], v["driver_id"])
        if nm not in seen and len(rider_veh) < N_RIDERS:
            rider_veh.append(v)
            seen.add(nm)

    users, vehicles = [], []
    for i, f in enumerate(farmers):
        users.append({"name": f["name"], "village_id": f["village_id"],
                      "roles": "farmer,rider" if i in owners else "farmer"})
    for oi, v in zip(owners, owner_veh):
        vehicles.append({"owner": oi, "type": v["type"], "capacity_qtl": v["capacity_qtl"],
                         "mileage_kmpl": v["mileage_kmpl"], "allows_livestock": v["allows_livestock"]})
    for v in rider_veh:
        users.append({"name": names.get(v["driver_id"], v["driver_id"]), "village_id": v["home_id"], "roles": "rider"})
        vehicles.append({"owner": len(users) - 1, "type": v["type"], "capacity_qtl": v["capacity_qtl"],
                         "mileage_kmpl": v["mileage_kmpl"], "allows_livestock": v["allows_livestock"]})
    for i, u in enumerate(users, start=1):
        u["phone"] = f"90000000{i:02d}"

    # 12 open loads: 4 per hub; pickup = the farmer's village or another village near the hub;
    # ready from the next half hour after seeding, 45 min apart (so they are not in the past), daytime only
    t0 = (today or now_ist()).replace(second=0, microsecond=0)
    t0 += timedelta(minutes=30 - t0.minute % 30)
    if t0.hour < 6 or t0.hour >= 15:            # evening / night: start at 06:00 the next morning instead
        t0 = (t0 + timedelta(days=1 if t0.hour >= 15 else 0)).replace(hour=6, minute=0)
    villages = [l for l in p["locations"] if l["type"] == "village"]
    loads = []
    hub_order = ["chomu", "bagru", "muhana"]
    for n in range(N_LOADS):
        hub = hub_order[n % 3]
        mine = [i for i, f in enumerate(farmers) if f["hub"] == hub]
        fi = mine[(n // 3) % len(mine)]
        near = sorted(villages, key=lambda l: haversine_km(hubs[hub], (l["lat"], l["lon"])))[:6]
        pickup = farmers[fi]["village_id"] if n < 6 else near[n % len(near)]["id"]
        drops = _drops(hub)
        loads.append({"farmer": fi, "pickup_id": pickup, "drop_id": drops[n % len(drops)],
                      "item": rng.choice(CROPS), "quantity_qtl": float(rng.choice([5, 8, 10, 12, 15, 20, 25, 30])),
                      "ready_at": t0 + timedelta(minutes=45 * n)})
    return {"users": users, "vehicles": vehicles, "loads": loads}


def seed(engine=None, today: datetime | None = None) -> dict | None:
    """Insert the demo data if the DB has no users. Returns counts, or None if it was not empty."""
    engine = init_db(engine)
    with session(engine) as db:
        if db.exec(select(User)).first() is not None:
            return None
        pl = plan(today)
        users = [User(**u, is_synthetic=True) for u in pl["users"]]
        db.add_all(users)
        db.flush()
        vehicles = [Vehicle(owner_id=users[v["owner"]].id, is_synthetic=True,
                            **{k: x for k, x in v.items() if k != "owner"}) for v in pl["vehicles"]]
        db.add_all(vehicles)
        db.flush()
        loads = []
        for ld in pl["loads"]:
            b = price(ld["pickup_id"], ld["drop_id"], ld["quantity_qtl"], "farmer")
            loads.append(LoadRequest(farmer_id=users[ld["farmer"]].id, pickup_id=ld["pickup_id"], drop_id=ld["drop_id"],
                                     item=ld["item"], quantity_qtl=ld["quantity_qtl"], ready_at=ld["ready_at"],
                                     price_rs=b["price_rs"] if b else None,
                                     breakdown_json=json.dumps(b, ensure_ascii=False) if b else None,
                                     status="open", is_synthetic=True))
        db.add_all(loads)
        db.commit()
        return counts(engine)


def reset(engine=None, today: datetime | None = None) -> dict:
    """Delete every row (children first) and seed again: a clean demo (12 open loads, no trips, no ratings).
    Refuses if any user is not synthetic, so it can never wipe real people's data."""
    from sqlalchemy import delete
    from db.models import Rating, RideOffer
    engine = init_db(engine)
    with session(engine) as db:
        if db.exec(select(User).where(User.is_synthetic == False)).first() is not None:   # noqa: E712
            raise ValueError("DB has non-synthetic users - reset refused")
        for model in (Rating, RideOffer, LoadRequest, Vehicle, User):
            db.exec(delete(model))
        db.commit()
    return seed(engine, today)


def reprice(engine=None) -> list[tuple[int, int | None, int]]:
    """Re-price every OPEN load with the simple pricing; returns (id, old price, new price)."""
    out = []
    with session(engine or init_db()) as db:
        for x in db.exec(select(LoadRequest).where(LoadRequest.status == "open")).all():
            b = price(x.pickup_id, x.drop_id, x.quantity_qtl, "farmer")
            out.append((x.id, x.price_rs, b["price_rs"] if b else None))
            x.price_rs, x.breakdown_json = (b["price_rs"], json.dumps(b, ensure_ascii=False)) if b else (None, None)
            db.add(x)
        db.commit()
    return out


def counts(engine=None) -> dict:
    from db.models import Rating, RideOffer
    with session(engine) as db:
        us = db.exec(select(User)).all()
        return {"users": len(us),
                "farmers": sum(u.has_role("farmer") for u in us),
                "riders": sum(u.has_role("rider") for u in us),
                "both_roles": sum(u.has_role("farmer") and u.has_role("rider") for u in us),
                "vehicles": len(db.exec(select(Vehicle)).all()),
                "load_requests": len(db.exec(select(LoadRequest)).all()),
                "open_loads": len(db.exec(select(LoadRequest).where(LoadRequest.status == "open")).all()),
                "ride_offers": len(db.exec(select(RideOffer)).all()),
                "ratings": len(db.exec(select(Rating)).all())}


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--reset", action="store_true", help="drop all tables first (deletes app data)")
    ap.add_argument("--reprice", action="store_true", help="re-price the open loads with the simple pricing")
    ap.add_argument("--db", help="SQLite file (default data/app.db or env RURALLOAD_DB)")
    a = ap.parse_args()
    engine = make_engine(a.db) if a.db else None
    if a.reset:
        e = engine or init_db()
        SQLModel.metadata.drop_all(e)
        engine = e
    if a.reprice:
        rows = reprice(engine)
        print("Re-priced (id, old, new):", rows)
        print("Price range now:", min(r[2] for r in rows), "-", max(r[2] for r in rows))
        return
    out = seed(engine)
    if out is None:
        print("DB not empty - nothing seeded (use --reset to start again).", counts(engine))
    else:
        print("Seeded (synthetic demo data):", out)


if __name__ == "__main__":
    main()
