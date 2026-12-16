"""Simple booking app API on SQLite (step S2), prefix /v2.

Farmer posts a load (priced by app/simple_pricing.py) -> open -> a rider accepts (first come, first
served: 409 if someone was faster) -> started -> delivered -> both may rate. Cancel: free while open
(farmer); within 15 min after accept (farmer cancels the load; a rider who cancels puts it back to
open); never after the ride starts. Demo login: phone only, no OTP. All seeded rows are synthetic.
"""
import json
from datetime import datetime, timedelta

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, update
from sqlmodel import Session, select

from app.settings import load_settings, num
from app.quote import pack
from app.simple_pricing import detour_km, place, price, road_km
from db.models import LoadRequest, Rating, RideOffer, User, Vehicle, now_ist
from db.session import get_engine

router = APIRouter(prefix="/v2", tags=["simple app (v2)"])
TOO_LATE = "रद्द करने का समय निकल गया · Cancel window is over"


def _now() -> datetime:          # tests move the clock with monkeypatch
    return now_ist()


def _db() -> Session:
    return Session(get_engine())


def _cancel_window() -> timedelta:
    return timedelta(minutes=num(load_settings()["cancel_window_min"]))


def _max_detour() -> float:
    return float(load_settings()["driver_modes"]["max_detour_km"])


# ---------- views ----------
def _name(loc_id: str | None) -> str | None:
    p = place(loc_id) if loc_id else None
    return p["name"] if p else loc_id


def _rating(db: Session, user_id: int) -> tuple[float | None, int]:
    avg, n = db.exec(select(func.avg(Rating.stars), func.count(Rating.id)).where(Rating.to_user == user_id)).one()
    return (round(float(avg), 1) if avg is not None else None), int(n)


def _user(u: User, db: Session) -> dict:
    vs = db.exec(select(Vehicle).where(Vehicle.owner_id == u.id)).all()
    return {"id": u.id, "name": u.name, "phone": u.phone, "village_id": u.village_id, "village": _name(u.village_id),
            "roles": u.role_list(), "vehicles": [v.model_dump() for v in vs], "is_synthetic": u.is_synthetic,
            "rating_avg": _rating(db, u.id)[0], "rating_count": _rating(db, u.id)[1]}


def _load(x: LoadRequest, db: Session, viewer: int | None = None) -> dict:
    out = x.model_dump(exclude={"breakdown_json"})
    out["breakdown"] = json.loads(x.breakdown_json) if x.breakdown_json else None
    out["pickup"], out["drop"] = _name(x.pickup_id), _name(x.drop_id)
    pa, pb = place(x.pickup_id), place(x.drop_id)
    out["pickup_at"] = [pa["lat"], pa["lon"]] if pa else None     # map points (S4)
    out["drop_at"] = [pb["lat"], pb["lon"]] if pb else None
    out["earn_rs"] = out["breakdown"]["driver_gets_rs"] if out["breakdown"] else None   # what the rider gets
    farmer = db.get(User, x.farmer_id)
    out["farmer_name"] = farmer.name if farmer else None
    out["farmer_rating_avg"], out["farmer_rating_count"] = _rating(db, x.farmer_id) if farmer else (None, 0)
    rider = db.get(User, x.rider_id) if x.rider_id else None
    # phone numbers only between the two people of a booking, once it is accepted
    if rider and viewer in (x.farmer_id, x.rider_id):
        avg, n = _rating(db, rider.id)
        out["rider"] = {"id": rider.id, "name": rider.name, "phone": rider.phone, "rating_avg": avg, "rating_count": n}
        out["farmer_phone"] = farmer.phone if farmer else None
        v = db.get(Vehicle, x.vehicle_id) if x.vehicle_id else None
        out["vehicle"] = v.model_dump() if v else None
    if viewer is not None:   # the viewer's own rating of this load (rate once)
        mine = db.exec(select(Rating).where(Rating.load_id == x.id, Rating.from_user == viewer)).first()
        out["my_rating"] = mine.stars if mine else None
    if x.status == "accepted" and x.accepted_at:
        left = (x.accepted_at + _cancel_window() - _now()).total_seconds()
        out["cancel_left_s"] = max(0, int(left))
    return out


def _get_load(db: Session, load_id: int) -> LoadRequest:
    x = db.get(LoadRequest, load_id)
    if not x:
        raise HTTPException(404, "Load not found")
    return x


def _get_user(db: Session, user_id: int, role: str | None = None) -> User:
    u = db.get(User, user_id)
    if not u:
        raise HTTPException(404, "User not found")
    if role and not u.has_role(role):
        raise HTTPException(403, f"User {user_id} is not a {role}")
    return u


def _check_place(loc_id: str, what: str):
    if not place(loc_id):
        raise HTTPException(422, f"Unknown {what}: {loc_id}")


# ---------- login + users ----------
class LoginIn(BaseModel):
    phone: str


@router.post("/login")
def login(body: LoginIn):
    """Demo login: phone number only (no OTP yet)."""
    with _db() as db:
        u = db.exec(select(User).where(User.phone == body.phone.strip())).first()
        if not u:
            raise HTTPException(404, "No user with this phone")
        return _user(u, db)


@router.get("/users")
def users():
    """Demo login list (synthetic users)."""
    with _db() as db:
        return [_user(u, db) for u in db.exec(select(User).order_by(User.id)).all()]


# ---------- places, items, quote (S3 farmer screens) ----------
PLACE_TYPES = ("village", "mandi", "collection_centre", "warehouse", "cold_storage")


@router.get("/places")
def places():
    """Pack locations a farmer can pick (real PMGSY places): villages, mandis, centres. Livestock is hidden."""
    return [{"id": l["id"], "name": l["name"], "type": l["type"], "lat": l["lat"], "lon": l["lon"]}
            for l in pack()["locations"] if l["type"] in PLACE_TYPES]


@router.get("/items")
def items():
    """What a farmer can send: crops (settings crop list) and goods."""
    s = load_settings()
    return {"crops": [k for k in s["crop_yield_qtl_per_acre"] if not k.startswith("_")],
            "goods": ["fertilizer", "seeds", "cattle_feed", "pesticide", "construction_material"]}


class QuoteIn(BaseModel):
    pickup_id: str
    drop_id: str
    quantity_qtl: float = Field(gt=0)


@router.post("/quote")
def quote_price(body: QuoteIn):
    """Price + breakdown before booking (nothing is saved). Same rule as POST /v2/loads."""
    _check_place(body.pickup_id, "pickup")
    _check_place(body.drop_id, "drop")
    if body.pickup_id == body.drop_id:
        raise HTTPException(422, "Pickup and drop are the same place")
    b = price(body.pickup_id, body.drop_id, body.quantity_qtl, "farmer")
    if b is None:
        raise HTTPException(422, f"No vehicle type carries {body.quantity_qtl} qtl (max 40)")
    return b


# ---------- loads ----------
class LoadIn(BaseModel):
    farmer_id: int
    pickup_id: str
    drop_id: str
    item: str
    quantity_qtl: float = Field(gt=0)
    ready_at: datetime | None = None


@router.post("/loads", status_code=201)
def post_load(body: LoadIn):
    with _db() as db:
        _get_user(db, body.farmer_id, "farmer")
        _check_place(body.pickup_id, "pickup")
        _check_place(body.drop_id, "drop")
        if body.pickup_id == body.drop_id:
            raise HTTPException(422, "Pickup and drop are the same place")
        b = price(body.pickup_id, body.drop_id, body.quantity_qtl, "farmer")
        if b is None:
            raise HTTPException(422, f"No vehicle type carries {body.quantity_qtl} qtl (max 40)")
        x = LoadRequest(farmer_id=body.farmer_id, pickup_id=body.pickup_id, drop_id=body.drop_id, item=body.item,
                        quantity_qtl=body.quantity_qtl, ready_at=(body.ready_at or _now()).replace(tzinfo=None),
                        price_rs=b["price_rs"], breakdown_json=json.dumps(b, ensure_ascii=False), status="open")
        db.add(x)
        db.commit()
        db.refresh(x)
        return _load(x, db, body.farmer_id)


@router.get("/loads/open")
def open_loads(rider_id: int | None = None):
    """Open loads. With rider_id (S4 लोड खोजें): not the rider's own loads, plus pickup_km from the
    rider's village and fits (one of their vehicles can carry it), nearest first."""
    with _db() as db:
        rows = db.exec(select(LoadRequest).where(LoadRequest.status == "open").order_by(LoadRequest.ready_at)).all()
        if rider_id is None:
            return [_load(x, db) for x in rows]
        u = _get_user(db, rider_id, "rider")
        cap = max((v.capacity_qtl for v in db.exec(select(Vehicle).where(Vehicle.owner_id == u.id)).all()), default=0)
        out = []
        for x in rows:
            if x.farmer_id == u.id:
                continue
            km = round(road_km(u.village_id, x.pickup_id), 1) if u.village_id and place(u.village_id) else None
            out.append(_load(x, db) | {"pickup_km": km, "fits": x.quantity_qtl <= cap})
        out.sort(key=lambda y: (not y["fits"], y["pickup_km"] if y["pickup_km"] is not None else 1e9))
        return out


@router.get("/loads/mine")
def my_loads(user_id: int):
    """Loads the user posted (farmer) or carries (rider), newest first."""
    with _db() as db:
        _get_user(db, user_id)
        rows = db.exec(select(LoadRequest).where((LoadRequest.farmer_id == user_id) | (LoadRequest.rider_id == user_id))
                       .order_by(LoadRequest.id.desc())).all()
        return [_load(x, db, user_id) for x in rows]


@router.get("/loads/{load_id}")
def get_load(load_id: int, user_id: int | None = None):
    with _db() as db:
        return _load(_get_load(db, load_id), db, user_id)


class AcceptIn(BaseModel):
    rider_id: int
    vehicle_id: int


@router.post("/loads/{load_id}/accept")
def accept(load_id: int, body: AcceptIn):
    """First come, first served: one conditional UPDATE, so two riders can never both get the load."""
    with _db() as db:
        x = _get_load(db, load_id)
        _get_user(db, body.rider_id, "rider")
        v = db.get(Vehicle, body.vehicle_id)
        if not v or v.owner_id != body.rider_id:
            raise HTTPException(403, "This vehicle is not yours")
        if x.farmer_id == body.rider_id:
            raise HTTPException(409, "You cannot accept your own load")
        if v.capacity_qtl < x.quantity_qtl:
            raise HTTPException(409, f"Load {x.quantity_qtl} qtl does not fit your {v.capacity_qtl} qtl vehicle")
        res = db.exec(update(LoadRequest).where(LoadRequest.id == load_id, LoadRequest.status == "open")
                      .values(status="accepted", rider_id=body.rider_id, vehicle_id=body.vehicle_id, accepted_at=_now()))
        db.commit()
        if res.rowcount == 0:
            raise HTTPException(409, "Someone else already accepted this load")
        x = db.get(LoadRequest, load_id)
        db.refresh(x)
        return _load(x, db, body.rider_id)


class RiderIn(BaseModel):
    rider_id: int


def _move(load_id: int, rider_id: int, frm: str, to: str, stamp: str):
    with _db() as db:
        x = _get_load(db, load_id)
        if x.rider_id != rider_id:
            raise HTTPException(403, "Only the rider of this load can do this")
        if x.status != frm:
            raise HTTPException(409, f"Load is {x.status}, not {frm}")
        x.status = to
        setattr(x, stamp, _now())
        db.add(x)
        db.commit()
        db.refresh(x)
        return _load(x, db, rider_id)


@router.post("/loads/{load_id}/start")
def start(load_id: int, body: RiderIn):
    return _move(load_id, body.rider_id, "accepted", "started", "started_at")


@router.post("/loads/{load_id}/deliver")
def deliver(load_id: int, body: RiderIn):
    return _move(load_id, body.rider_id, "started", "delivered", "delivered_at")


class CancelIn(BaseModel):
    user_id: int


@router.post("/loads/{load_id}/cancel")
def cancel(load_id: int, body: CancelIn):
    """Farmer: free while open; within the window after accept. Rider: within the window, and the load
    goes back to open for the next rider. Nobody after the ride started."""
    with _db() as db:
        x = _get_load(db, load_id)
        if body.user_id not in (x.farmer_id, x.rider_id):
            raise HTTPException(403, "Not your load")
        if x.status in ("started", "delivered", "cancelled"):
            raise HTTPException(409, f"Load is {x.status}" + (": " + TOO_LATE if x.status == "started" else ""))
        if x.status == "accepted" and _now() > x.accepted_at + _cancel_window():
            raise HTTPException(409, TOO_LATE)
        if body.user_id == x.farmer_id:
            x.status, x.cancelled_at = "cancelled", _now()
        else:   # the rider steps back: the load is open again
            x.status, x.rider_id, x.vehicle_id, x.accepted_at = "open", None, None, None
        db.add(x)
        db.commit()
        db.refresh(x)
        return _load(x, db, body.user_id)


# ---------- ride offers ----------
class RideIn(BaseModel):
    user_id: int
    vehicle_id: int
    from_id: str
    to_id: str
    depart_at: datetime | None = None
    free_qtl: float = Field(gt=0)


@router.post("/rides", status_code=201)
def post_ride(body: RideIn):
    """'My vehicle is going from A to B with free space' (a rider, or a farmer who owns a vehicle)."""
    with _db() as db:
        _get_user(db, body.user_id)
        v = db.get(Vehicle, body.vehicle_id)
        if not v or v.owner_id != body.user_id:
            raise HTTPException(403, "Only the vehicle's owner can offer a ride")
        _check_place(body.from_id, "from")
        _check_place(body.to_id, "to")
        if body.free_qtl > v.capacity_qtl:
            raise HTTPException(422, f"Free space {body.free_qtl} qtl is more than the vehicle's {v.capacity_qtl} qtl")
        r = RideOffer(user_id=body.user_id, vehicle_id=body.vehicle_id, from_id=body.from_id, to_id=body.to_id,
                      depart_at=(body.depart_at or _now()).replace(tzinfo=None), free_qtl=body.free_qtl)
        db.add(r)
        db.commit()
        db.refresh(r)
        return r.model_dump() | {"from": _name(r.from_id), "to": _name(r.to_id)}


@router.get("/rides/{ride_id}/loads")
def ride_loads(ride_id: int):
    """Open loads along the ride: detour (A -> pickup -> drop -> B minus A -> B) within max_detour_km
    (settings driver_modes, 15 km) and quantity within the free space. Closest detour first."""
    with _db() as db:
        r = db.get(RideOffer, ride_id)
        if not r:
            raise HTTPException(404, "Ride not found")
        cap = _max_detour()
        out = []
        for x in db.exec(select(LoadRequest).where(LoadRequest.status == "open")).all():
            if x.quantity_qtl > r.free_qtl or x.farmer_id == r.user_id:
                continue
            d = detour_km(r.from_id, x.pickup_id, x.drop_id, r.to_id)
            if d <= cap:
                out.append(_load(x, db) | {"detour_km": round(d, 1)})
        out.sort(key=lambda y: y["detour_km"])
        return {"ride": r.model_dump() | {"from": _name(r.from_id), "to": _name(r.to_id)},
                "max_detour_km": cap, "loads": out}


# ---------- ratings ----------
class RatingIn(BaseModel):
    load_id: int
    from_user: int
    stars: int = Field(ge=1, le=5)
    comment: str | None = None


@router.post("/ratings", status_code=201)
def rate(body: RatingIn):
    """After delivery, the farmer rates the rider and the rider the farmer; once each."""
    with _db() as db:
        x = _get_load(db, body.load_id)
        if x.status != "delivered":
            raise HTTPException(409, "Rate after delivery")
        if body.from_user not in (x.farmer_id, x.rider_id):
            raise HTTPException(403, "Not your load")
        if db.exec(select(Rating).where(Rating.load_id == x.id, Rating.from_user == body.from_user)).first():
            raise HTTPException(409, "Already rated")
        to = x.rider_id if body.from_user == x.farmer_id else x.farmer_id
        g = Rating(load_id=x.id, from_user=body.from_user, to_user=to, stars=body.stars, comment=body.comment)
        db.add(g)
        db.commit()
        db.refresh(g)
        return g.model_dump()
