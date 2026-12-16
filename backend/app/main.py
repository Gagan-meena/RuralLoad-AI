"""RuralLoad AI backend (prototype).

Simple app (reset 16 Dec, S1+): SQLite at data/app.db (backend/db/), created on startup.
Older optimizer endpoints below: in-memory store loaded from data pack v2.1 (data/pack/: real PMGSY locations + synthetic bookings,
all numbers from data/pack/reference/settings.json). PostGIS persistence comes later
(see backend/db/schema.sql). Run from the repo root:
    uv run uvicorn app.main:app --app-dir backend --reload
"""
import functools
import threading
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from typing import Literal, Optional, Union

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from db.session import init_db
from optimizer import baselines, driver, live, pdptw
from optimizer.core import build_instance
from optimizer.distances import haversine_km
from optimizer.pricing import cost_shares, return_loads_solo_cost, trip_money
from optimizer.unpool import unpool

from .geo import plan_geojson
from .orders import order_summary
from .pack import DEMO_LABEL, MAX_DESTINATIONS, REAL_LABEL, check_pack, load_pack, public_user, shipment_record
from .simple_api import router as simple_router
from .settings import animals, livestock_qtl, livestock_units, load_settings, num, vehicle_cost_rates

@asynccontextmanager
async def lifespan(_app):
    init_db()   # S1: SQLite app DB (data/app.db) created if missing; data survives restarts and --reload
    yield


app = FastAPI(title="RuralLoad AI", version="0.2.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])
app.include_router(simple_router)   # S2: simple booking app on SQLite, /v2

STATE = {"scenario": None, "plans": {}, "unavailable": {}, "cancelled": set(), "rejections": [], "next_id": 1,
         "driver_trips": [],          # D1/D2/D3 trips a driver asked for (proposed -> accepted via /trips/{id}/accept)
         "load_rejections": set(),    # (day, vehicle_id, shipment_id): load hidden for that vehicle, no penalty
         "confirmed_orders": set(),   # orders whose shipper pressed Confirm on the quoted price (RULES rule 3)
         "driver_notices": []}        # e.g. "the farmer cancelled" banners for a vehicle's driver

# Trip life: proposed -> accepted -> started -> delivered (or rejected before accept, cancelled within the window).
COMMITTED = ("accepted", "started", "delivered")   # a driver has said yes: the loads are taken
CANCEL_LATE = "रद्द करने का समय निकल गया"            # "the time to cancel has passed"

# One lock around everything that changes the plan or the bookings. A re-plan takes ~10 s; without the lock
# an accept sent meanwhile was written into the old plan and lost when the re-plan saved (N2 click-test).
PLAN_LOCK = threading.RLock()


def _locked(fn):
    @functools.wraps(fn)
    def run(*args, **kwargs):
        with PLAN_LOCK:
            return fn(*args, **kwargs)
    return run


def _now():
    """Current time (UTC). Tests replace it to move the clock."""
    return datetime.now(timezone.utc)


def _stamp():
    return _now().isoformat(timespec="seconds")


def scenario():
    if STATE["scenario"] is None:
        STATE["scenario"] = load_pack()
    return STATE["scenario"]


def settings():
    return load_settings()


def _next(prefix, width=5):
    out = f"{prefix}{STATE['next_id']:0{width}d}"
    STATE["next_id"] += 1
    return out


def plan_note():
    r = scenario()["routing"]
    return (f"Bookings, vehicles and trips are demo data (synthetic); locations are real PMGSY points. "
            f"Distances use OSRM if OSRM_URL is set, else straight line x {r['road_factor']} at "
            f"{r['speed_kmph']} km/h (settings.json). Costs: diesel / mileage + wear per km + driver time.")


# ---------- schemas ----------
class DropIn(BaseModel):
    location_id: str
    quantity_qtl: Optional[float] = Field(None, gt=0, description="Quintals unloaded here; leave out for an equal split")


class ShipmentIn(BaseModel):
    day: str = Field(examples=["2026-12-01"])
    shipper_id: Optional[str] = Field(None, description="Seeded user id; their role is used instead of shipper_role")
    shipper_role: Literal["farmer", "fpo", "merchant", "input_dealer"] = "farmer"
    load_type: Literal["produce", "goods", "livestock"] = "produce"
    pickup_id: str
    destinations: list[Union[DropIn, str]] = Field(
        default_factory=list, max_length=MAX_DESTINATIONS,
        description="Ordered drops [{location_id, quantity_qtl}]: one (S2/S3) or 2-3 for multi-drop (S1). "
                    "Give every quantity (they must add up to the total) or none (equal split, split_mode equal_default)")
    drop_id: Optional[str] = Field(None, description="Single-drop shorthand for destinations=[{location_id: drop_id}]")
    commodity: str = Field(description="Crop, goods type, or animal (cow, buffalo, goat, sheep) for livestock")
    quantity_qtl: Optional[float] = Field(None, gt=0, description="Total. Not needed for livestock (heads x kg/head) "
                                                                     "or when every drop has a quantity")
    heads: int = Field(0, ge=0, description="Livestock only")
    perishable: bool = False
    ready_min: int = Field(ge=0, le=1440, description="Minutes after midnight")
    deadline_min: int = Field(ge=0, le=1440)


class VehicleIn(BaseModel):
    driver_id: Optional[str] = None
    type: Literal["tempo", "pickup", "small_truck", "tractor_trolley"]
    home_id: str
    capacity_qtl: Optional[float] = Field(None, gt=0, description="Default from settings.json for the type")
    mileage_kmpl: Optional[float] = Field(None, gt=0, description="Default from settings.json for the type")
    allows_livestock: bool = False
    implements: list[str] = Field(default_factory=list, examples=[["plough", "seeder"]])
    available_from_min: int = 300
    available_to_min: int = 1260


class RouteLoadsIn(BaseModel):
    day: str = Field(examples=["2026-12-01"])
    vehicle_id: str
    from_id: str
    to_id: str
    depart_min: int = Field(ge=0, le=1440, description="Minutes after midnight")
    used_capacity_qtl: float = Field(0, ge=0, description="0 = D1 (empty); > 0 = D3 (already loaded)")
    max_detour_km: Optional[float] = Field(None, gt=0, description="Default from settings.json driver_modes")


class OfferIn(RouteLoadsIn):
    shipment_ids: list[str] = Field(min_length=1, description="The loads the driver wants (cards he tapped Accept on)")


class LoadRejectIn(BaseModel):
    vehicle_id: str
    reason: Optional[str] = Field(None, max_length=200)


class RejectIn(BaseModel):
    reason: Optional[str] = Field(None, max_length=200, examples=["Vehicle busy"])


# ---------- read endpoints ----------
@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/locations")
def locations(type: Optional[str] = None):
    return [l for l in scenario()["locations"] if type is None or l["type"] == type]


@app.get("/vehicles")
def vehicles():
    return scenario()["vehicles"]


@app.get("/users")
def users(role: Optional[str] = None):
    return [public_user(u) for u in scenario()["users"] if role is None or u["role"] == role]


@app.get("/users/{user_id}")
def user(user_id: str):
    u = next((u for u in scenario()["users"] if u["id"] == user_id), None)
    if not u:
        raise HTTPException(404, "User not found")
    return public_user(u)


@app.get("/shipments")
def shipments(day: Optional[str] = None):
    return [s for s in scenario()["shipments"] if day is None or s["day"] == day]


@app.get("/orders")
def orders(day: str):
    """Bookings grouped by order (an FPO order split into lots shares one order_id), with prices
    from the day's plan when there is one."""
    plan = STATE["plans"].get(day)
    ships = [s for s in scenario()["shipments"] if s["day"] == day and s["id"] not in STATE["cancelled"]]
    return order_summary(plan["trips"] if plan else [], ships, plan["unserved_ids"] if plan else [])


@app.get("/farm-jobs")
def farm_jobs(status: Optional[str] = None):
    return [j for j in scenario()["farm_jobs"] if status is None or j["status"] == status]


@app.get("/settings")
def get_settings():
    """All reference values (prices, vehicle specs, yields, rates), each with a source or assumption flag."""
    return settings()


@app.get("/data/sources")
def data_sources():
    """What is real and what is demo data, plus the pack's own checks and an independent re-check."""
    sc, s = scenario(), settings()
    assumptions = sorted(k for k, v in s.items() if isinstance(v, dict) and v.get("assumption") is True) + sorted(
        f"{k}.{kk}" for k, v in s.items() if isinstance(v, dict)
        for kk, vv in v.items() if isinstance(vv, dict) and vv.get("assumption") is True)
    return {
        "pack": sc["source"],
        "labels": {"real": REAL_LABEL, "demo": DEMO_LABEL},
        "real": [
            {"what": "Villages, mandis, collection centres, vet hospitals", "label": "Real (PMGSY)",
             "count": sum(1 for l in sc["locations"] if l["source_label"] == "Real (PMGSY)")},
            {"what": "Muhana Mandi point", "label": "Real (team-confirmed point)", "count": 1},
            {"what": "Crop mix of the month", "label": "Real (CEDA)", "detail": sc["pack_meta"]},
            {"what": "Fleet mix", "label": "Real (VAHAN) – registrations; the 50 % tractor share is an assumption"},
            {"what": "Travel-time factor vs OSRM", "label": "Real (Delhivery) – upper bound, not applied yet (V5b)"},
            {"what": "Diesel price, vehicle specs, yields, farm-work rates", "label": "Real (sources in /settings)"},
        ],
        "demo": [{"what": w, "label": DEMO_LABEL, "count": n} for w, n in [
            ("Users", len(sc["users"])), ("Vehicles", len(sc["vehicles"])), ("Shipments", len(sc["shipments"])),
            ("Farm jobs", len(sc["farm_jobs"])), ("Ratings", sc["ratings_count"])]],
        "assumptions_in_settings": assumptions,
        "pack_checks": sc["pack_checks"],
        "independent_checks": check_pack(sc),
    }


# ---------- create ----------
def _user_role(body):
    if not body.shipper_id:
        return body.shipper_role
    u = next((u for u in scenario()["users"] if u["id"] == body.shipper_id), None)
    if not u:
        raise HTTPException(400, f"Unknown shipper {body.shipper_id}")
    if u["role"] == "driver":
        raise HTTPException(400, "Drivers cannot book shipments")
    return u["role"]


def _lots(total, lot_max):
    lots = []
    while total > 1e-9:
        lots.append(round(min(total, lot_max), 1))
        total = round(total - lots[-1], 1)
    return lots


@app.post("/shipments", status_code=201)
@_locked
def create_shipment(body: ShipmentIn):
    """Book one order: single drop (S2), multi-drop (S1, 2-3 destinations in one trip), merchant goods
    (S3) or livestock (heads; space checked in livestock units). An order bigger than one lot is
    split into lots that share its order_id (FPO lots per settings.json)."""
    sc, s = scenario(), settings()
    ids = {l["id"] for l in sc["locations"]}
    drops = [d if isinstance(d, DropIn) else DropIn(location_id=d) for d in body.destinations] \
        or ([DropIn(location_id=body.drop_id)] if body.drop_id else [])
    dests = [d.location_id for d in drops]
    drop_qty = [d.quantity_qtl for d in drops]
    if not dests:
        raise HTTPException(400, "Give destinations (or drop_id)")
    if body.pickup_id not in ids or any(d not in ids for d in dests):
        raise HTTPException(400, "Unknown pickup or drop location")
    if len(set(dests)) != len(dests) or body.pickup_id in dests:
        raise HTTPException(400, "Destinations must be different from each other and from the pickup")
    if body.deadline_min <= body.ready_min:
        raise HTTPException(400, "Deadline must be after ready time")
    role = _user_role(body)
    fleet = sc["vehicles"]

    if body.load_type == "livestock":
        if body.commodity not in animals(s) or body.heads <= 0:
            raise HTTPException(400, f"Livestock needs an animal ({', '.join(sorted(animals(s)))}) and heads > 0")
        if len(dests) > 1:
            raise HTTPException(400, "Livestock goes to one destination")
        qty = livestock_qtl(body.commodity, body.heads, s)
        units = livestock_units(body.commodity, body.heads, s)
        if not any(v["allows_livestock"] and v["max_livestock_units"] >= units and v["capacity_qtl"] >= qty for v in fleet):
            biggest = max((v["max_livestock_units"] for v in fleet if v["allows_livestock"]), default=0)
            raise HTTPException(400, f"No vehicle can carry {body.heads} {body.commodity} ({units} livestock units; "
                                     f"largest livestock vehicle takes {biggest}). Split into smaller groups.")
        lots = [qty]
    else:
        if body.heads:
            raise HTTPException(400, "heads is only for livestock")
        given = [q for q in drop_qty if q is not None]
        if given and len(given) != len(drop_qty):
            raise HTTPException(400, "Give a quantity for every destination, or for none (equal split)")
        if given and body.quantity_qtl is not None and abs(sum(given) - body.quantity_qtl) > 0.05:
            raise HTTPException(400, f"Drop quantities add up to {round(sum(given), 1)} qtl, "
                                     f"not the order's {body.quantity_qtl} qtl")
        qty = body.quantity_qtl if body.quantity_qtl is not None else (round(sum(given), 1) if given else None)
        if qty is None:
            raise HTTPException(400, "quantity_qtl is required")
        lot_max = num(s["fpo_lot_max_qtl"]) if role == "fpo" else max(v["capacity_qtl"] for v in fleet)
        lots = _lots(qty, lot_max)
    per_drop = drop_qty if body.load_type != "livestock" and None not in drop_qty and len(dests) > 1 else None

    order_id = _next("uord")
    out = []
    for q in lots:
        row = {"id": _next("u"), "order_id": order_id, "day": body.day, "shipper_id": body.shipper_id,
               "shipper_role": role, "load_type": body.load_type, "commodity": body.commodity, "quantity_qtl": q,
               "heads": body.heads, "pickup_id": body.pickup_id, "destinations": dests,
               "perishable": int(body.perishable or body.load_type == "livestock"),
               "ready_min": body.ready_min, "deadline_min": body.deadline_min, "is_synthetic": 0}
        if per_drop:   # each lot carries the same split as the order
            row["drop_quantities_qtl"] = [round(d * q / qty, 2) for d in per_drop]
        rec = shipment_record(row, s)
        sc["shipments"].append(rec)
        out.append(rec)
    return {"order_id": order_id, "lots": len(out), "quantity_qtl": round(qty, 1), "shipments": out}


@app.post("/vehicles", status_code=201)
@_locked
def create_vehicle(body: VehicleIn):
    sc, s = scenario(), settings()
    if body.home_id not in {l["id"] for l in sc["locations"]}:
        raise HTTPException(400, "Unknown home location")
    spec = s["vehicles"][body.type]
    units = s["vehicle_livestock_units"].get(body.type, 0) if body.allows_livestock else 0
    if body.allows_livestock and not units:
        raise HTTPException(400, f"A {body.type} is not set up for livestock (settings.json vehicle_livestock_units)")
    kmpl = body.mileage_kmpl or spec["mileage_kmpl"]
    v = {"id": _next("uveh", 4), "driver_id": body.driver_id, "owner": body.driver_id or "new owner",
         "type": body.type, "example_model": spec["example"],
         "capacity_qtl": body.capacity_qtl or spec["capacity_qtl"], "mileage_kmpl": kmpl, "fuel": spec["fuel"],
         "home_id": body.home_id, "available_from_min": body.available_from_min,
         "available_to_min": body.available_to_min, "allows_livestock": body.allows_livestock,
         "max_livestock_units": float(units), "implements": body.implements, "rating_avg": None,
         "driver_hours_today": 0.0, "is_synthetic": False, "origin": "user", "source_label": "User entry",
         } | vehicle_cost_rates(body.type, kmpl, None, s)
    sc["vehicles"].append(v)
    return v


# ---------- driver modes ----------
def _driver_taken(day):
    """Loads and vehicles on accepted driver-mode trips of the day."""
    acc = [t for t in STATE["driver_trips"] if t["day"] == day and t["status"] in COMMITTED]
    return {sid for t in acc for sid in t["shipment_ids"]}, {t["vehicle_id"] for t in acc}


def _open_ids(day, vehicle_id=None):
    """Loads still looking for a vehicle: not cancelled, not on an accepted trip (plan or driver mode),
    and not rejected by this vehicle."""
    plan = STATE["plans"].get(day)
    taken = {sid for t in plan["trips"] if t["status"] in COMMITTED for sid in t["shipment_ids"]} if plan else set()
    taken |= _driver_taken(day)[0]
    hidden = {sid for d, v, sid in STATE["load_rejections"] if d == day and v == vehicle_id}
    return [s["id"] for s in scenario()["shipments"]
            if s["day"] == day and s["id"] not in STATE["cancelled"] and s["id"] not in taken and s["id"] not in hidden]


def _accepted_trip(day, vehicle_id, from_id, to_id):
    """The vehicle's accepted driver-mode trip on this same A -> B, if any (new loads join it)."""
    return next((t for t in reversed(STATE["driver_trips"]) if t["day"] == day and t["vehicle_id"] == vehicle_id
                 and t["status"] == "accepted" and t["from_id"] == from_id and t["to_id"] == to_id), None)


def _with_rating(loads):
    """Add the shipper's rating (demo ratings.csv) to load cards; no names or phones."""
    ships = {s["id"]: s for s in scenario()["shipments"]}
    users = {u["id"]: u for u in scenario()["users"]}
    for x in loads:
        u = users.get(ships.get(x["shipment_id"], {}).get("shipper_id"))
        x["shipper_rating_avg"] = u.get("rating_avg") if u else None
        x["shipper_rating_count"] = u.get("rating_count", 0) if u else 0
    return loads


def _vehicle(vehicle_id):
    v = next((v for v in scenario()["vehicles"] if v["id"] == vehicle_id), None)
    if not v:
        raise HTTPException(404, "Vehicle not found")
    return v


@app.post("/driver/route-loads")
def driver_route_loads(body: RouteLoadsIn):
    """D1 (going from A to B, empty) or D3 (already loaded, used_capacity_qtl > 0): loads on the way."""
    v = _vehicle(body.vehicle_id)
    ids = {l["id"] for l in scenario()["locations"]}
    if body.from_id not in ids or body.to_id not in ids or body.from_id == body.to_id:
        raise HTTPException(400, "from_id and to_id must be two different known locations")
    if body.used_capacity_qtl >= v["capacity_qtl"]:
        raise HTTPException(400, f"No free space: vehicle takes {v['capacity_qtl']} qtl")
    detour = body.max_detour_km or num(settings()["driver_modes"]["max_detour_km"])
    out = driver.route_loads(scenario(), body.day, v["id"], body.from_id, body.to_id, body.depart_min,
                             _open_ids(body.day, v["id"]), body.used_capacity_qtl, detour,
                             accepted=_accepted_trip(body.day, v["id"], body.from_id, body.to_id))
    _with_rating(out["loads"])
    _with_rating(out["alternatives"])
    return out | {"source_label": DEMO_LABEL}


@app.post("/driver/offers", status_code=201)
@_locked
def driver_offer(body: OfferIn):
    """Turn the loads a driver tapped Accept (or Accept all) on into ONE PROPOSED trip (RULES rule 2); the app
    then calls POST /trips/{id}/accept. The route is re-solved with just these loads (from_id -> to_id). If the
    vehicle already has an accepted trip on this A -> B, the new trip carries those loads too (same agreed
    prices) and replaces it when accepted."""
    v = _vehicle(body.vehicle_id)
    open_ids = set(_open_ids(body.day, v["id"]))
    missing = [sid for sid in body.shipment_ids if sid not in open_ids]
    if missing:
        raise HTTPException(409, f"No longer available: {', '.join(missing)}")
    if body.from_id == body.to_id:
        raise HTTPException(400, "from_id and to_id must differ")
    prev = _accepted_trip(body.day, v["id"], body.from_id, body.to_id)
    res = driver.route_loads(scenario(), body.day, v["id"], body.from_id, body.to_id, body.depart_min,
                             body.shipment_ids, body.used_capacity_qtl, max_detour_km=1000, accepted=prev)
    got = {l["shipment_id"] for l in res["loads"]}
    want = set(body.shipment_ids) | set(prev["shipment_ids"] if prev else [])
    if got != want:
        raise HTTPException(409, "These loads don't fit together on this trip (time window or space): "
                                 + ", ".join(sorted(want - got)))
    trip = {"id": _next("drv"), "day": body.day, "vehicle_id": v["id"], "status": "proposed", "mode": res["mode"],
            "from_id": body.from_id, "to_id": body.to_id, "shipment_ids": [l["shipment_id"] for l in res["loads"]],
            "stops": res["stops"], "km": res["km"], "extra_km": res["extra_km"], "driving_min": res["driving_min"],
            "cost_rs": res["trip_cost_rs"], "earnings_rs": res["earnings_rs"], "price_shares": res["price_shares"],
            "polyline": res["polyline"], "replaces": prev["id"] if prev else None, "source_label": DEMO_LABEL}
    STATE["driver_trips"].append(trip)
    return trip


@app.post("/loads/{shipment_id}/reject")
@_locked
def reject_load(shipment_id: str, body: LoadRejectIn):
    """A driver says no to one load card: logged in /rejections, hidden for that vehicle for the day,
    no penalty and no re-plan (the load stays open for other drivers)."""
    s = next((s for s in scenario()["shipments"] if s["id"] == shipment_id), None)
    if not s:
        raise HTTPException(404, "Load not found")
    v = _vehicle(body.vehicle_id)
    reason = body.reason.strip() if body.reason and body.reason.strip() else None
    STATE["load_rejections"].add((s["day"], v["id"], shipment_id))
    entry = {"day": s["day"], "trip_id": None, "shipment_id": shipment_id, "vehicle_id": v["id"],
             "shipment_ids": [shipment_id], "by_role": "driver", "kind": "load", "reason": reason, "penalty": None,
             "at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    STATE["rejections"].append(entry)
    return entry


@app.get("/driver/nearby-loads")
def driver_nearby_loads(vehicle_id: str, day: str, radius_km: float = 25, from_id: Optional[str] = None):
    """D2: open loads this vehicle may carry near where it is (`from_id`, default its home), best
    earnings per km first. Earnings = D1-style price from that position, not the solo price."""
    v = _vehicle(vehicle_id)
    if from_id and from_id not in {l["id"] for l in scenario()["locations"]}:
        raise HTTPException(400, "Unknown from_id")
    return _with_rating(driver.nearby_loads(scenario(), day, v["id"], radius_km, _open_ids(day, v["id"]), from_id))


# ---------- open requests map + order status (N2) ----------
def _bbox(bbox):
    """'min_lon,min_lat,max_lon,max_lat' -> tuple, or None."""
    if not bbox:
        return None
    try:
        b = tuple(float(x) for x in bbox.split(","))
    except ValueError:
        b = ()
    if len(b) != 4 or b[0] > b[2] or b[1] > b[3]:
        raise HTTPException(400, "bbox must be min_lon,min_lat,max_lon,max_lat")
    return b


def _public_request(s, locs, extra=None):
    """What anyone may see about an open request: the load and the village, never who booked it
    (no shipper id, name or phone - SECURITY.md §2, §5)."""
    p = locs[s["pickup_id"]]
    return {"shipment_id": s["id"], "load_type": s["load_type"], "commodity": s["commodity"],
            "quantity_qtl": s["quantity_qtl"], "heads": s["heads"] or None,
            "pickup": {"id": p["id"], "name": p["name"], "lat": p["lat"], "lon": p["lon"]},
            "destinations": [{"id": d, "name": locs[d]["name"]} for d in s["destinations"]],
            "ready_min": s["ready_min"], "deadline_min": s["deadline_min"]} | (extra or {})


@app.get("/requests/open")
def open_requests(day: str, bbox: Optional[str] = None, vehicle_id: Optional[str] = None):
    """Every open request of the day with its pickup inside `bbox` (min_lon,min_lat,max_lon,max_lat), for the
    driver map. Public fields only: load, pickup village, destination(s), times - no shipper name or phone.
    A user's booking shows only after Confirm. With `vehicle_id`: earnings_rs (what this driver earns) and
    price_rs as in D2 (from the vehicle's home); loads the vehicle can't carry come with fits = false."""
    box = _bbox(bbox)
    sc = scenario()
    locs = {l["id"]: l for l in sc["locations"]}
    ships = {s["id"]: s for s in sc["shipments"]}
    open_ids = [sid for sid in _open_ids(day, vehicle_id) if ships[sid]["origin"] == "pack" or ships[sid]["order_id"] in STATE["confirmed_orders"]]
    if box:
        inside = lambda l: box[0] <= l["lon"] <= box[2] and box[1] <= l["lat"] <= box[3]  # noqa: E731
        open_ids = [sid for sid in open_ids if inside(locs[ships[sid]["pickup_id"]])]
    priced = {}
    if vehicle_id and open_ids:
        _vehicle(vehicle_id)
        priced = {x["shipment_id"]: x for x in driver.nearby_loads(sc, day, vehicle_id, 1e9, open_ids)}
    out = []
    for sid in open_ids:
        x = priced.get(sid)
        extra = {"fits": x is not None, "earnings_rs": x["earnings_rs"], "price_rs": x["price_rs"],
                 "pickup_km": x["pickup_km"]} if x else {"fits": not vehicle_id, "earnings_rs": None, "price_rs": None}
        out.append(_public_request(ships[sid], locs, extra))
    return {"day": day, "bbox": box, "requests": out, "source_label": DEMO_LABEL}


def _committed_trip_for(day, sid):
    """The trip a driver has said yes to (accepted, started or delivered) that carries this load, if any."""
    plan = STATE["plans"].get(day)
    for t in (plan["trips"] if plan else []):
        if t["status"] in COMMITTED and sid in t["shipment_ids"]:
            return t
    return next((t for t in STATE["driver_trips"] if t["day"] == day and t["status"] in COMMITTED
                 and sid in t["shipment_ids"]), None)


def _cancel_window_s():
    return 60 * num(settings()["cancel_window_min"])


def _cancel_left_s(t):
    """Seconds left to cancel an accepted trip (cancel_window_min after accept); 0 once started."""
    if t["status"] != "accepted":
        return 0
    since = (_now() - datetime.fromisoformat(t["accepted_at"])).total_seconds()
    return max(_cancel_window_s() - since, 0)


def _check_cancel(t):
    """Before accept cancelling is free; after accept only within the window; never after start (409)."""
    if t is None or t["status"] in ("proposed", "rejected", "replaced", "cancelled"):
        return
    if t["status"] in ("started", "delivered") or _cancel_left_s(t) <= 0:
        why = "the trip has started" if t["status"] in ("started", "delivered") else \
            f"more than {num(settings()['cancel_window_min'])} min after the driver accepted"
        raise HTTPException(409, f"{CANCEL_LATE} · Time to cancel has passed ({why})")


def _drivers_asked(s):
    """Drivers the request is shown to: vehicles that can carry it (weight, livestock space) based within
    driver_modes.nearby_radius_km road km of the pickup, not off for the day or busy on a driver-mode trip."""
    sc = scenario()
    locs = {l["id"]: l for l in sc["locations"]}
    radius = num(settings()["driver_modes"]["nearby_radius_km"])
    road = sc["routing"]["road_factor"]
    off = STATE["unavailable"].get(s["day"], set()) | _driver_taken(s["day"])[1]
    p = locs[s["pickup_id"]]
    n = 0
    for v in sc["vehicles"]:
        h = locs.get(v["home_id"])
        if v["id"] in off or not h or s["quantity_qtl"] > v["capacity_qtl"] + 1e-9:
            continue
        if s["load_type"] == "livestock" and not (v["allows_livestock"] and s["livestock_units"] <= v["max_livestock_units"]):
            continue
        n += haversine_km((p["lat"], p["lon"]), (h["lat"], h["lon"])) * road <= radius
    return n


@app.get("/orders/{order_id}/status")
def order_status(order_id: str, user_id: Optional[str] = None):
    """searching | driver_found | started | delivered - the least advanced lot decides (an FPO order has lots).
    Driver name, vehicle, rating and phone only for the order's own shipper (`user_id` = the demo login;
    no auth yet - SECURITY.md). can_cancel / cancel_left_s: free while searching, within cancel_window_min
    after accept, never after start."""
    lots = _order_lots(order_id)
    day = lots[0]["day"]
    trips = {s["id"]: _committed_trip_for(day, s["id"]) for s in lots}
    rank = {None: 0, "accepted": 1, "started": 2, "delivered": 3}
    status = ("searching", "driver_found", "started", "delivered")[min(rank[t and t["status"]] for t in trips.values())]
    found = [t for t in trips.values() if t]
    accepted = [t for t in found if t["status"] == "accepted"]
    left = min((_cancel_left_s(t) for t in accepted), default=None)
    if any(t["status"] != "accepted" for t in found):
        can_cancel = False                      # a lot is on its way: never after start
    else:
        can_cancel = left is None or left > 0   # free before accept, then within the window
    owner = user_id is not None and user_id == lots[0].get("shipper_id")
    out = {"order_id": order_id, "status": status, "confirmed": order_id in STATE["confirmed_orders"],
           "lots": len(lots), "lots_with_driver": len(found),
           "drivers_asked": max(_drivers_asked(s) for s in lots),
           "radius_km": num(settings()["driver_modes"]["nearby_radius_km"]),
           "can_cancel": can_cancel, "cancel_left_s": round(left) if left is not None and can_cancel else None,
           "cancel_window_min": num(settings()["cancel_window_min"]),
           "pickup_id": lots[0]["pickup_id"], "drivers": None, "driver_details_hidden": not owner and bool(found),
           "source_label": DEMO_LABEL}
    if owner and found:
        users = {u["id"]: u for u in scenario()["users"]}
        seen, drivers = set(), []
        for sid, t in trips.items():
            if not t or t["vehicle_id"] in seen:
                continue
            seen.add(t["vehicle_id"])
            v = _vehicle(t["vehicle_id"])
            d = users.get(v.get("driver_id"), {})
            drivers.append({"name": d.get("name") or v.get("owner"), "phone": d.get("_phone"),
                            "vehicle_id": v["id"], "vehicle_type": v["type"], "capacity_qtl": v["capacity_qtl"],
                            "rating_avg": v.get("rating_avg") or d.get("rating_avg"), "trip_id": t["id"],
                            "trip_status": t["status"], "started_at": t.get("started_at"),
                            "shipment_ids": [s for s, x in trips.items() if x is t]})
        out["drivers"] = drivers
    return out


# ---------- planning ----------
def _active_ids(day):
    sc = scenario()
    d_ships, d_vehs = _driver_taken(day)   # loads and vehicles committed in driver modes are not re-planned
    veh = [v["id"] for v in sc["vehicles"] if v["id"] not in STATE["unavailable"].get(day, set()) and v["id"] not in d_vehs]
    ship = [s["id"] for s in sc["shipments"] if s["day"] == day and s["id"] not in STATE["cancelled"]
            and s["id"] not in d_ships]
    return veh, ship


def _run(day, method, time_limit, fixed_by_id=None, without_return_loads=False, fixed_routes=None, skip=None):
    """`skip` = trips already on the road (started / delivered): their vehicles and loads are left out."""
    veh_ids, ship_ids = _active_ids(day)
    if skip:
        veh_ids = [v for v in veh_ids if v not in {t["vehicle_id"] for t in skip}]
        ship_ids = [x for x in ship_ids if x not in {sid for t in skip for sid in t["shipment_ids"]}]
    if without_return_loads:
        goods = {s["id"] for s in scenario()["shipments"] if s["load_type"] == "goods"}
        ship_ids = [sid for sid in ship_ids if sid not in goods]
    inst = build_instance(scenario(), day, set(veh_ids), set(ship_ids))
    if not inst.shipments:
        raise HTTPException(404, f"No shipments on {day}")
    if method == "ortools":
        fixed = None
        if fixed_by_id:
            vidx = {v["id"]: i for i, v in enumerate(inst.vehicles)}
            fixed = {k: vidx[fixed_by_id[s["id"]]] for k, s in enumerate(inst.shipments)
                     if s["id"] in fixed_by_id and fixed_by_id[s["id"]] in vidx}
        initial = None
        if fixed_routes:   # committed trips' stop order -> solver nodes (one drop node per multi-drop load)
            vidx = {v["id"]: i for i, v in enumerate(inst.vehicles)}
            kidx = {s["id"]: k for k, s in enumerate(inst.shipments)}
            initial = {}
            for vid, stops in fixed_routes.items():
                nodes = [inst.pickup_node(kidx[sid]) if act == "pickup" else inst.drop_node(kidx[sid])
                         for sid, act in stops if sid in kidx and vid in vidx]
                initial[vidx.get(vid)] = list(dict.fromkeys(nodes))
            initial.pop(None, None)
        banned = _banned(day, inst)
        routes, unserved, metrics = pdptw.solve(inst, time_limit_s=time_limit, fixed=fixed, initial_routes=initial,
                                                banned=banned)
        # split shared trips that cost more than their shippers' solos (accepted trips stay)
        routes, unserved, metrics, _ = unpool(inst, routes, unserved, locked=set(fixed.values()) if fixed else (),
                                              banned=banned)
    elif method == "fcfs":
        routes, unserved, metrics = baselines.fcfs(inst)
    else:
        routes, unserved, metrics = baselines.solo(inst)
    return inst, routes, unserved, metrics


def _trip(inst, r, share_method, status="proposed"):
    return {"id": _next("t"), "vehicle_id": r["vehicle_id"], "status": status,
            "shipment_ids": [inst.shipments[k]["id"] for k in r["shipments"]],
            "stops": r["stops"], "km": round(r["km"], 1), "empty_km": round(r["empty_km"], 1),
            "driving_min": round(r["drive_min"]), "cost_rs": round(r["cost"]),
            "price_shares": (ps := cost_shares(inst, r, share_method)), "money": trip_money(ps)}


def _plan(day, method, inst, routes, unserved, metrics, share_method="distance_weighted", trips=None, **extra):
    trips = trips if trips is not None else [_trip(inst, r, share_method) for r in routes]
    unserved_ids = [inst.shipments[k]["id"] for k in unserved]
    return {"day": day, "method": method, "metrics": metrics, "trips": trips, "unserved_ids": unserved_ids,
            "orders": order_summary(trips, inst.shipments, unserved_ids), "note": plan_note(),
            "source_label": DEMO_LABEL} | extra


@app.post("/plans/{day}")
@_locked
def make_plan(day: str, method: Literal["ortools", "fcfs", "solo"] = "ortools", time_limit: int = 10,
              share_method: Literal["distance_weighted", "marginal", "equal"] = "distance_weighted"):
    inst, routes, unserved, metrics = _run(day, method, time_limit)
    plan = _plan(day, method, inst, routes, unserved, metrics, share_method)
    STATE["plans"][day] = plan
    return plan


@app.get("/plans/{day}")
def get_plan(day: str):
    if day not in STATE["plans"]:
        raise HTTPException(404, "No plan yet; POST /plans/{day} first")
    return STATE["plans"][day]


@app.get("/plans/{day}/geojson")
def get_plan_geojson(day: str):
    """Trips as map lines (loaded / return / empty legs) plus the locations they touch."""
    return plan_geojson(get_plan(day), scenario())


@app.get("/compare/{day}")
def compare(day: str, time_limit: int = 10):
    """Solo vs FCFS vs OR-Tools, plus OR-Tools without return loads to measure what they save."""
    rows = [_run(day, m, time_limit)[3] for m in ("solo", "fcfs", "ortools")]
    solo_rs = return_loads_solo_cost(_run(day, "solo", time_limit)[0])
    no_ret = _run(day, "ortools", time_limit, without_return_loads=True)[3] | {"method": "ortools_no_return_loads"}
    with_ret = rows[-1]
    rows[-1] = with_ret | {"return_load_effect": {
        "empty_km_without_return_loads": no_ret["empty_km"],
        "empty_km_with_return_loads": with_ret["empty_km"],
        "empty_km_saved": round(no_ret["empty_km"] - with_ret["empty_km"], 1),
        "extra_total_km": round(with_ret["total_km"] - no_ret["total_km"], 1),
        "extra_cost_rs": with_ret["total_cost_rs"] - no_ret["total_cost_rs"],
        "separate_trips_cost_rs": round(solo_rs),
        "saved_vs_separate_trips_rs": round(solo_rs) - (with_ret["total_cost_rs"] - no_ret["total_cost_rs"]),
        "return_loads_served": with_ret["return_loads_served"]}}
    return rows + [no_ret]


def _find_trip(trip_id):
    for plan in STATE["plans"].values():
        for t in plan["trips"]:
            if t["id"] == trip_id:
                return plan, t
    for t in STATE["driver_trips"]:
        if t["id"] == trip_id:
            return None, t
    raise HTTPException(404, "Trip not found")


@app.post("/trips/{trip_id}/accept")
@_locked
def accept_trip(trip_id: str):
    """Transporters take loads by choice: a trip goes live only after this call."""
    _, t = _find_trip(trip_id)
    if t["status"] != "proposed":
        raise HTTPException(409, f"Trip is {t['status']}")
    t["status"] = "accepted"
    t["accepted_at"] = _stamp()
    t["cancel_until"] = (_now() + timedelta(seconds=_cancel_window_s())).isoformat(timespec="seconds")
    if t.get("replaces"):   # driver added loads to his accepted trip: the old one is folded into this one
        _find_trip(t["replaces"])[1]["status"] = "replaced"
    return t


@app.post("/trips/{trip_id}/reject")
@_locked
def reject_trip(trip_id: str, body: Optional[RejectIn] = None):
    """The vehicle is excluded for the day and the other loads are re-planned (SECURITY.md §5).
    Only a proposed trip can be rejected; an accepted one is a commitment. Logged in /rejections."""
    plan, t = _find_trip(trip_id)
    if t["status"] != "proposed":
        raise HTTPException(409, f"Trip is {t['status']}")
    t["status"] = "rejected"
    if plan is None:   # a driver-mode trip the driver asked for himself: nothing to re-plan
        return {"rejected_trip_id": trip_id, "rejected_vehicle_id": t["vehicle_id"]}
    STATE["unavailable"].setdefault(plan["day"], set()).add(t["vehicle_id"])
    reason = body.reason.strip() if body and body.reason and body.reason.strip() else None
    STATE["rejections"].append({"day": plan["day"], "trip_id": trip_id, "vehicle_id": t["vehicle_id"],
                                "shipment_ids": t["shipment_ids"], "by_role": "driver", "reason": reason,
                                "at": datetime.now(timezone.utc).isoformat(timespec="seconds")})
    out = _replan(plan["day"], reason=f"{t['vehicle_id']} rejected trip {trip_id}" + (f" ({reason})" if reason else ""))
    return out | {"rejected_trip_id": trip_id, "rejected_vehicle_id": t["vehicle_id"]}


class DriverActIn(BaseModel):
    vehicle_id: str = Field(description="The driver's vehicle: only the trip's own driver may do this (no auth yet)")


def _own_trip(trip_id, body):
    plan, t = _find_trip(trip_id)
    if body.vehicle_id != t["vehicle_id"]:
        raise HTTPException(403, "Only the trip's own driver can do this")
    return plan, t


@app.post("/trips/{trip_id}/start")
@_locked
def start_trip(trip_id: str, body: DriverActIn):
    """The driver starts the ride: accepted -> started (started_at). After this nobody can cancel."""
    _, t = _own_trip(trip_id, body)
    if t["status"] != "accepted":
        raise HTTPException(409, f"Trip is {t['status']}: only an accepted trip can start")
    t["status"], t["started_at"] = "started", _stamp()
    return t


@app.post("/trips/{trip_id}/deliver")
@_locked
def deliver_trip(trip_id: str, body: DriverActIn):
    """All loads dropped: started -> delivered (delivered_at)."""
    _, t = _own_trip(trip_id, body)
    if t["status"] != "started":
        raise HTTPException(409, f"Trip is {t['status']}: only a started trip can be delivered")
    t["status"], t["delivered_at"] = "delivered", _stamp()
    return t


@app.post("/trips/{trip_id}/cancel")
@_locked
def cancel_trip(trip_id: str, body: DriverActIn):
    """The driver backs out of an ACCEPTED trip: only within cancel_window_min of accepting, never after start
    (409 otherwise). Before accept use /reject (free). Those loads are hidden for this vehicle only (like a load
    reject); the vehicle stays available for other loads. Plan trips: the loads are re-planned on other vehicles.
    Driver-mode trips: the loads are open again for other drivers."""
    plan, t = _own_trip(trip_id, body)
    if t["status"] == "proposed":
        raise HTTPException(409, "Not accepted yet: use reject (free)")
    if t["status"] != "accepted" and t["status"] not in ("started", "delivered"):
        raise HTTPException(409, f"Trip is {t['status']}")
    _check_cancel(t)
    t["status"], t["cancelled_at"], t["cancelled_by"] = "cancelled", _stamp(), "driver"
    STATE["rejections"].append({"day": plan["day"] if plan else t["day"], "trip_id": trip_id, "vehicle_id": t["vehicle_id"],
                                "shipment_ids": t["shipment_ids"], "by_role": "driver", "kind": "cancel_after_accept",
                                "reason": None, "at": t["cancelled_at"]})
    day = plan["day"] if plan else t["day"]
    for sid in t["shipment_ids"]:
        STATE["load_rejections"].add((day, t["vehicle_id"], sid))
    if plan is None:
        return t
    return _replan(day, reason=f"{t['vehicle_id']} cancelled accepted trip {trip_id}") | {"cancelled_trip_id": trip_id}


def _shipper_cancelled(s):
    """A shipper cancels a load that a driver already accepted (within the window): tell that driver, and take
    the load off a driver-mode trip (plan trips lose it in the re-plan)."""
    t = _committed_trip_for(s["day"], s["id"])
    if t is None:
        return
    STATE["driver_notices"].append({"id": _next("n"), "day": s["day"], "vehicle_id": t["vehicle_id"], "trip_id": t["id"],
                                    "shipment_ids": [s["id"]], "kind": "shipper_cancelled", "at": _stamp(),
                                    "text": "किसान ने बुकिंग रद्द की · The farmer cancelled the booking"})
    if t["id"].startswith("drv"):
        t["shipment_ids"] = [x for x in t["shipment_ids"] if x != s["id"]]
        t["stops"] = [st for st in t["stops"] if st["shipment_id"] != s["id"]]
        t.get("price_shares", {}).pop(s["id"], None)
        t["earnings_rs"] = sum(b["base_rs"] for b in t.get("price_shares", {}).values())
        if not t["shipment_ids"]:
            t["status"], t["cancelled_at"], t["cancelled_by"] = "cancelled", _stamp(), "shipper"


def _banned(day, inst):
    """{shipment index: {vehicle index}} from load rejects and driver cancels: that vehicle never gets that load."""
    vidx = {v["id"]: i for i, v in enumerate(inst.vehicles)}
    kidx = {s["id"]: k for k, s in enumerate(inst.shipments)}
    out = {}
    for d, vid, sid in STATE["load_rejections"]:
        if d == day and vid in vidx and sid in kidx:
            out.setdefault(kidx[sid], set()).add(vidx[vid])
    return out


# ---------- simulated tracking (N3b): no GPS, the truck follows the planned trip at demo speed ----------
TRACK_LABEL = "डेमो ट्रैकिंग (GPS नहीं) · Demo tracking (no GPS)"
SPEED_OPTIONS = (10, 30, 60)


def _trip_timeline(t):
    """Points start -> stops -> end with simulated arrival minutes from the start of the ride and leg km.
    A leg takes straight-line km x road factor / fallback speed; where the plan waits (ready times), the truck
    waits at the stop and then drives, arriving at the planned gap."""
    sc, v = scenario(), _vehicle(t["vehicle_id"])
    locs = {l["id"]: l for l in sc["locations"]}
    road, speed = sc["routing"]["road_factor"], sc["routing"]["speed_kmph"]
    start = t.get("from_id") or v["home_id"]
    end = t.get("to_id") or v.get("end_id") or v["home_id"]
    pts = [{"location_id": start, "action": "start"}] + [dict(st) for st in t["stops"]] + [{"location_id": end, "action": "end"}]
    for p in pts:
        p["lat"], p["lon"], p["name"] = locs[p["location_id"]]["lat"], locs[p["location_id"]]["lon"], locs[p["location_id"]]["name"]
    service = 15
    legs_km = [haversine_km((a["lat"], a["lon"]), (b["lat"], b["lon"])) * road for a, b in zip(pts, pts[1:])]
    travel = [km / speed * 60 for km in legs_km]
    first_eta = pts[1].get("eta_min") if len(pts) > 2 else None
    depart = first_eta - travel[0] if first_eta is not None else 0.0
    clock = [depart]
    for i in range(1, len(pts)):   # never before the agreed ETA (the plan waits for ready times)
        lb = pts[i].get("eta_min") if 0 < i < len(pts) - 1 else None
        clock.append(max(clock[-1] + (service if i > 1 else 0) + travel[i - 1], lb if lb is not None else 0))
    pts[0]["clock"] = depart       # minutes after midnight when the ride leaves its start (simulated)
    return pts, legs_km, travel, [c - depart for c in clock]


def _sim_minutes(t, arr):
    """Simulated ride minutes: real minutes since start x demo_speedup (+ jumps from 'next stop reached')."""
    if t["status"] == "delivered":
        return arr[-1]
    if t["status"] != "started":
        return 0.0
    anchor = t.get("sim_anchor_at") or t["started_at"]
    real = (_now() - datetime.fromisoformat(anchor)).total_seconds() / 60
    return min(real * _speedup(t) + t.get("sim_offset_min", 0.0), arr[-1])


def _speedup(t):
    """Demo speed of this trip: set with the ×10 / ×30 / ×60 switch, default settings demo_speedup."""
    return t.get("speedup") or num(settings()["demo_speedup"])


def _where(pts, legs_km, travel, arr, s):
    """(lat, lon, leg index i, fraction of leg i driven, moving)."""
    for i in range(len(pts) - 1):
        depart = arr[i + 1] - travel[i]
        if s < depart:
            return pts[i]["lat"], pts[i]["lon"], i, 0.0, False
        if s < arr[i + 1]:
            f = (s - depart) / travel[i] if travel[i] else 1.0
            a, b = pts[i], pts[i + 1]
            return a["lat"] + f * (b["lat"] - a["lat"]), a["lon"] + f * (b["lon"] - a["lon"]), i, f, True
    return pts[-1]["lat"], pts[-1]["lon"], len(pts) - 1, 0.0, False


def _to(j, i, f, legs_km, arr, s, pts):
    """km along the route and simulated minutes from the current place to point j (None once passed)."""
    if arr[j] <= s:
        return None
    km = (1 - f) * legs_km[i] + sum(legs_km[i + 1:j]) if i < j else 0.0
    return {"location_id": pts[j]["location_id"], "name": pts[j]["name"], "action": pts[j]["action"],
            "km": round(km, 1), "eta_min": round(arr[j] - s)}


def _position(t, role, user_id):
    pts, legs_km, travel, arr = _trip_timeline(t)
    s = _sim_minutes(t, arr)
    lat, lon, i, f, moving = _where(pts, legs_km, travel, arr, s)
    nxt = next((j for j in range(1, len(pts) - 1) if arr[j] > s), None)
    out = {"trip_id": t["id"], "status": t["status"], "lat": round(lat, 6), "lon": round(lon, 6), "moving": moving,
           "sim_min": round(s, 1), "demo_speedup": _speedup(t), "speed_options": SPEED_OPTIONS, "label": TRACK_LABEL,
           "next_stop": _to(nxt, i, f, legs_km, arr, s, pts) if nxt is not None else None,
           "path": [[p["lat"], p["lon"]] for p in pts], "for": role}
    if role == "driver":
        out["stops_done"] = sum(1 for j in range(1, len(pts) - 1) if arr[j] <= s)
        out["stops_total"] = len(pts) - 2
    else:   # the shipper: only their own pickup and drop, nothing about the other loads
        out["next_stop"] = None
        mine = {x for x in t["shipment_ids"] if _shipment(x).get("shipper_id") == user_id}
        p = next(j for j in range(1, len(pts) - 1) if pts[j]["action"] == "pickup" and pts[j]["shipment_id"] in mine)
        d = max(j for j in range(1, len(pts) - 1) if pts[j]["action"] == "drop" and pts[j]["shipment_id"] in mine)
        out["pickup"], out["drop"] = _to(p, i, f, legs_km, arr, s, pts), _to(d, i, f, legs_km, arr, s, pts)
        out["phase"] = "not_started" if t["status"] == "accepted" else "to_pickup" if out["pickup"] else \
            "to_drop" if out["drop"] else "delivered"
        out["drop_name"] = pts[d]["name"]
        target = p if out["pickup"] else d if out["drop"] else None   # other stops still before mine
        out["stops_before"] = sum(1 for j in range(1, target) if arr[j] > s and pts[j]["shipment_id"] not in mine) \
            if target else 0
    return out


def _shipment(sid):
    return next((s for s in scenario()["shipments"] if s["id"] == sid), {})


@app.get("/trips/{trip_id}/position")
def trip_position(trip_id: str, user_id: str):
    """Simulated position of a committed trip (demo tracking, no GPS): moves along the trip from started_at at
    demo_speedup x real time. Only the trip's driver and the shippers of its loads may ask (403 otherwise).
    The shipper gets km / ETA (simulated minutes) to their pickup before it, then to their drop."""
    t, role = _trip_viewer(trip_id, user_id)
    return _position(t, role, user_id)


def _trip_viewer(trip_id, user_id):
    """(trip, 'driver' | 'shipper') for the trip's driver or a shipper with a load on it; 403 for anyone else."""
    _, t = _find_trip(trip_id)
    v = _vehicle(t["vehicle_id"])
    if user_id == v.get("driver_id"):
        role = "driver"
    elif any(_shipment(x).get("shipper_id") == user_id for x in t["shipment_ids"]):
        role = "shipper"
    else:
        raise HTTPException(403, "Only the trip's driver and its shippers can see where the vehicle is")
    if t["status"] not in COMMITTED:
        raise HTTPException(409, f"Trip is {t['status']}")
    return t, role


class SpeedIn(BaseModel):
    user_id: str
    speedup: int = Field(description="Demo speed: 10, 30 or 60 x real time")


@app.post("/trips/{trip_id}/speed")
@_locked
def set_demo_speed(trip_id: str, body: SpeedIn):
    """Demo control (no GPS): how fast the simulated truck moves. The position stays where it is; only the
    pace from now on changes. The trip's driver or one of its shippers may switch it."""
    if body.speedup not in SPEED_OPTIONS:
        raise HTTPException(400, f"speedup must be one of {SPEED_OPTIONS}")
    t, role = _trip_viewer(trip_id, body.user_id)
    if t["status"] == "started":
        pts, legs_km, travel, arr = _trip_timeline(t)
        t["sim_offset_min"], t["sim_anchor_at"] = _sim_minutes(t, arr), _stamp()
    t["speedup"] = body.speedup
    return _position(t, role, body.user_id)


@app.post("/trips/{trip_id}/arrive")
@_locked
def arrive_next_stop(trip_id: str, body: DriverActIn):
    """Driver: 'next stop reached' - the simulated truck jumps to its next stop (demo control, no GPS)."""
    _, t = _own_trip(trip_id, body)
    if t["status"] != "started":
        raise HTTPException(409, f"Trip is {t['status']}: start the ride first")
    pts, legs_km, travel, arr = _trip_timeline(t)
    s = _sim_minutes(t, arr)
    nxt = next((j for j in range(1, len(pts) - 1) if arr[j] > s + 0.01), None)
    if nxt is None:
        raise HTTPException(409, "No more stops: press Delivered")
    t["sim_offset_min"] = t.get("sim_offset_min", 0.0) + arr[nxt] - s
    return _position(t, "driver", _vehicle(t["vehicle_id"]).get("driver_id"))


@app.get("/driver/trips")
def driver_trips(vehicle_id: str, day: str):
    """The driver's own trips of the day that he said yes to (plan and driver-mode), newest first, plus notices
    such as 'the farmer cancelled the booking'."""
    _vehicle(vehicle_id)
    plan = STATE["plans"].get(day)
    mine = [t for t in (plan["trips"] if plan else []) if t["vehicle_id"] == vehicle_id and t["status"] in COMMITTED]
    mine += [t for t in STATE["driver_trips"] if t["day"] == day and t["vehicle_id"] == vehicle_id and t["status"] in COMMITTED]
    notices = [n for n in STATE["driver_notices"] if n["day"] == day and n["vehicle_id"] == vehicle_id
               and not n.get("acked_at")]
    return {"trips": mine[::-1], "notices": notices[::-1], "cancel_window_min": num(settings()["cancel_window_min"])}


@app.post("/notices/{notice_id}/ack")
@_locked
def ack_notice(notice_id: str, body: DriverActIn):
    """The driver closed the banner: it does not come back (also after a reload)."""
    n = next((n for n in STATE["driver_notices"] if n["id"] == notice_id), None)
    if n is None:
        raise HTTPException(404, "Notice not found")
    if n["vehicle_id"] != body.vehicle_id:
        raise HTTPException(403, "Not your notice")
    n["acked_at"] = n.get("acked_at") or _stamp()
    return n


# ---------- live D3 (N3c): new loads on the remaining route of a started trip ----------
def _live_offer(t):
    """live.more_loads for a started trip, from where the simulated truck is now."""
    if t["status"] != "started":
        raise HTTPException(409, f"Trip is {t['status']}: new loads join only a started trip")
    day = t.get("day") or next(d for d, p in STATE["plans"].items() if t in p["trips"])
    pts, legs_km, travel, arr = _trip_timeline(t)
    s = _sim_minutes(t, arr)
    nxt_pt = next((j for j in range(1, len(pts) - 1) if arr[j] > s), None)
    v, sc = _vehicle(t["vehicle_id"]), scenario()
    start, end = pts[0]["location_id"], pts[-1]["location_id"]
    detour = num(settings()["driver_modes"]["max_detour_km"])
    ships = {x["id"]: x for x in sc["shipments"]}
    road = sc["routing"]["road_factor"]
    locs = {l["id"]: l for l in sc["locations"]}
    km = lambda a, b: haversine_km((locs[a]["lat"], locs[a]["lon"]), (locs[b]["lat"], locs[b]["lon"])) * road  # noqa: E731
    if t.get("from_id") and t.get("to_id"):    # driver-mode trip: A -> B + max detour, as when it was found
        cap_km = km(t["from_id"], t["to_id"]) + detour
    else:                                      # plan trip: the agreed route + max detour
        agreed = [start] + [st["location_id"] for st in t["stops"] if st["shipment_id"] not in t.get("added_ids", [])] + [end]
        cap_km = sum(km(a, b) for a, b in zip(agreed, agreed[1:])) + detour
    open_ids = [sid for sid in _open_ids(day, v["id"])
                if ships[sid]["origin"] == "pack" or ships[sid]["order_id"] in STATE["confirmed_orders"]]
    out = live.more_loads(sc, day, v["id"], t["stops"], nxt_pt - 1 if nxt_pt else None,
                          pts[0]["clock"] + arr[nxt_pt] if nxt_pt else None, start, end, open_ids, cap_km,
                          sc["pricing"]["d1_saving_split"])
    return day, out


@app.get("/trips/{trip_id}/more-loads")
def trip_more_loads(trip_id: str, vehicle_id: str):
    """'रास्ते में और लोड': open loads that fit the REMAINING route of the driver's started trip - after the stop
    he is heading to, in the free space (capacity - on board now), within the agreed stops' time windows and
    the whole-route detour cap. Agreed stops and prices don't change."""
    _, t = _own_trip(trip_id, DriverActIn(vehicle_id=vehicle_id))
    _, out = _live_offer(t)
    for x in out["loads"]:
        x.pop("stops", None)
        x.pop("share", None)
    _with_rating(out["loads"])
    return out | {"trip_id": trip_id, "source_label": DEMO_LABEL}


class AddLoadIn(BaseModel):
    vehicle_id: str
    shipment_id: str


@app.post("/trips/{trip_id}/add-load")
@_locked
def trip_add_load(trip_id: str, body: AddLoadIn):
    """Accept one 'more loads on the way' card: the load joins THIS trip (same id, still started), inserted after
    the next stop; the stops and prices already agreed stay as they are (only later ETAs may move, within
    their windows). The new load's price is the live-D3 price shown on the card."""
    plan, t = _own_trip(trip_id, body)
    day, out = _live_offer(t)
    x = next((x for x in out["loads"] if x["shipment_id"] == body.shipment_id), None)
    if x is None:
        why = next((e["reason"] for e in out["excluded"] if e["shipment_id"] == body.shipment_id), "not open any more")
        raise HTTPException(409, f"Can't add {body.shipment_id}: {why}")
    t["stops"] = x["stops"]
    t["shipment_ids"] = t["shipment_ids"] + [x["shipment_id"]]
    t["price_shares"] = t.get("price_shares", {}) | {x["shipment_id"]: x["share"]}
    t["added_ids"] = t.get("added_ids", []) + [x["shipment_id"]]
    t["km"] = round(t.get("km", 0) + x["extra_km"], 1)
    t["cost_rs"] = round(t.get("cost_rs", 0) + x["extra_cost_rs"])
    if "earnings_rs" in t:
        t["earnings_rs"] += x["earnings_rs"]
    if t.get("money"):
        t["money"] = t["money"] | {"driver_gets_rs": t["money"]["driver_gets_rs"] + x["earnings_rs"],
                                   "trip_platform_fee_rs": t["money"]["trip_platform_fee_rs"] + x["platform_fee_rs"],
                                   "trip_platform_fee_kept_rs": t["money"]["trip_platform_fee_kept_rs"] + x["platform_fee_rs"]}
    # the load may sit on another vehicle's offer in the day plan: re-plan the rest (this trip stays as is)
    day_plan = STATE["plans"].get(day)
    if day_plan and any(x["shipment_id"] in o["shipment_ids"] for o in day_plan["trips"] if o is not t):
        _replan(day, reason=f"{t['vehicle_id']} took {x['shipment_id']} on the way (trip {trip_id})")
        if plan is not None:
            t = _find_trip(trip_id)[1]
    elif plan is not None:   # orders view of the plan follows the trip's new load
        plan["orders"] = order_summary(plan["trips"], [s for s in scenario()["shipments"] if s["day"] == day],
                                       plan["unserved_ids"])
    return t


@app.get("/rejections")
def rejections(day: Optional[str] = None):
    return [r for r in STATE["rejections"] if day is None or r["day"] == day]


@app.post("/vehicles/{vehicle_id}/unavailable")
@_locked
def vehicle_unavailable(vehicle_id: str, day: str):
    STATE["unavailable"].setdefault(day, set()).add(vehicle_id)
    return _replan(day, reason=f"{vehicle_id} unavailable")


def _order_lots(order_id):
    lots = [s for s in scenario()["shipments"] if s["order_id"] == order_id and s["id"] not in STATE["cancelled"]]
    if not lots:
        raise HTTPException(404, "Order not found")
    return lots


def _order_view(order_id, day):
    plan = STATE["plans"][day]
    o = plan["orders"].get(order_id)
    if o is None:
        raise HTTPException(409, "Order not planned yet: get a quote first")
    ids = {lot["shipment_id"] for lot in o["lots"]}
    trips = [t for t in plan["trips"] if ids & set(t["shipment_ids"])]
    return {"order": o, "trips": trips, "breakdown": {sid: t["price_shares"][sid] for t in trips
                                                      for sid in t["shipment_ids"] if sid in ids},
            "confirmed": order_id in STATE["confirmed_orders"], "source_label": DEMO_LABEL}


@app.post("/orders/{order_id}/quote")
@_locked
def quote_order(order_id: str):
    """Plan a new booking into its day (keeping accepted trips) and return its price, breakdown and
    matched trip(s). Nothing is binding until POST /orders/{id}/confirm (RULES rule 3)."""
    day = _order_lots(order_id)[0]["day"]
    if day in STATE["plans"]:
        _replan(day, reason=f"new order {order_id}")
    else:
        make_plan(day)
    return _order_view(order_id, day)


@app.post("/orders/{order_id}/confirm")
@_locked
def confirm_order(order_id: str):
    """The shipper accepts the quoted price (explicit button, RULES rule 3)."""
    day = _order_lots(order_id)[0]["day"]
    if day not in STATE["plans"]:
        raise HTTPException(409, "Get a quote first")
    view = _order_view(order_id, day)
    if view["order"]["lots_planned"] < len(view["order"]["lots"]):
        raise HTTPException(409, "No vehicle found for every lot yet; the price is not final")
    STATE["confirmed_orders"].add(order_id)
    return view | {"confirmed": True}


@app.post("/orders/{order_id}/cancel")
@_locked
def cancel_order(order_id: str):
    """Cancel every lot of an order. Free before a driver accepts; after accept only within cancel_window_min;
    never after the ride starts (409 "रद्द करने का समय निकल गया")."""
    lots = _order_lots(order_id)
    for s in lots:
        _check_cancel(_committed_trip_for(s["day"], s["id"]))
    for s in lots:
        _shipper_cancelled(s)
        STATE["cancelled"].add(s["id"])
    STATE["confirmed_orders"].discard(order_id)
    day = lots[0]["day"]
    if day in STATE["plans"]:
        _replan(day, reason=f"order {order_id} cancelled")
    return {"cancelled": order_id, "shipment_ids": [s["id"] for s in lots]}


@app.post("/shipments/{shipment_id}/cancel")
@_locked
def cancel_shipment(shipment_id: str):
    s = next((s for s in scenario()["shipments"] if s["id"] == shipment_id), None)
    if not s:
        raise HTTPException(404, "Shipment not found")
    _check_cancel(_committed_trip_for(s["day"], shipment_id))
    _shipper_cancelled(s)
    STATE["cancelled"].add(shipment_id)
    return _replan(s["day"], reason=f"shipment {shipment_id} cancelled") if s["day"] in STATE["plans"] \
        else {"cancelled": shipment_id}


def _replan(day, reason):
    """Keep accepted trips on still-available vehicles; re-plan the rest.
    Changed trips go back to 'proposed' for the transporter and shippers to confirm."""
    old = STATE["plans"].get(day)
    if not old:
        raise HTTPException(404, "No plan for that day")
    unavailable = STATE["unavailable"].get(day, set())
    fixed, kept = {}, {}
    on_road = [t for t in old["trips"] if t["status"] in ("started", "delivered")]   # never re-planned
    for t in old["trips"]:
        if t["status"] == "accepted" and t["vehicle_id"] not in unavailable:
            live = [sid for sid in t["shipment_ids"] if sid not in STATE["cancelled"]]
            for sid in live:
                fixed[sid] = t["vehicle_id"]
            kept[t["vehicle_id"]] = (t, set(live))
    proposed = {(t["vehicle_id"], frozenset(t["shipment_ids"])): t for t in old["trips"] if t["status"] == "proposed"}
    inst, routes, unserved, metrics = _run(day, "ortools", 10, fixed_by_id=fixed, fixed_routes={
        v: [(st["shipment_id"], st["action"]) for st in t["stops"] if st["shipment_id"] in live] for v, (t, live) in kept.items()},
        skip=on_road)
    trips = []
    for r in routes:
        ids = {inst.shipments[k]["id"] for k in r["shipments"]}
        new = _trip(inst, r, "distance_weighted")
        old_t, live = kept.get(r["vehicle_id"], (None, None))
        if old_t and live == ids and set(old_t["shipment_ids"]) == ids:   # unchanged: exactly as agreed
            new = old_t                  # stops, prices, times and loads added on the way
        elif old_t and live == ids:      # a load was cancelled: new stops and shares, same id, status and times
            new |= {f: old_t[f] for f in ("id", "status", "accepted_at", "cancel_until", "started_at", "delivered_at",
                                          "speedup", "sim_anchor_at", "sim_offset_min") if f in old_t}
        elif (same := proposed.get((r["vehicle_id"], frozenset(ids)))):
            new["id"] = same["id"]       # an unchanged offer keeps its id, so the driver's Accept still finds it
        trips.append(new)
    if on_road:   # trips on the road stay exactly as they are; totals include them
        metrics = metrics | {"started_trips_kept": len(on_road),
                             "requests": metrics["requests"] + sum(len(t["shipment_ids"]) for t in on_road),
                             "served": metrics["served"] + sum(len(t["shipment_ids"]) for t in on_road),
                             "vehicles_used": metrics["vehicles_used"] + len(on_road),
                             "total_km": round(metrics["total_km"] + sum(t.get("km", 0) for t in on_road), 1),
                             "total_cost_rs": metrics["total_cost_rs"] + sum(t.get("cost_rs", 0) for t in on_road)}
    trips += on_road
    plan = _plan(day, "ortools", inst, routes, unserved, metrics, trips=trips, replanned_because=reason,
                 needs_confirmation=[t["id"] for t in trips if t["status"] == "proposed"])
    if on_road:   # orders of loads on those trips too
        active = set(_active_ids(day)[1])
        plan["orders"] = order_summary(trips, [x for x in scenario()["shipments"] if x["id"] in active], plan["unserved_ids"])
    STATE["plans"][day] = plan
    return plan
