"""Tables of the simple booking app (reset 16 Dec, step S1). SQLite file, SQLModel.

Locations are NOT a table: pickup_id / drop_id / village_id / from_id / to_id are ids from the data
pack (`data/pack/synthetic/locations.csv`: real PMGSY villages and mandis).
Every seeded row has is_synthetic = True (demo data, PRD rule 6).
"""
from datetime import datetime
from zoneinfo import ZoneInfo

from pydantic import NaiveDatetime
from sqlalchemy import CheckConstraint, Column, Text
from sqlmodel import Field, SQLModel

ROLES = ("farmer", "rider")
LOAD_STATUSES = ("open", "accepted", "started", "delivered", "cancelled")
RIDE_STATUSES = ("open", "closed", "cancelled")


IST = ZoneInfo("Asia/Kolkata")


def now_ist() -> datetime:
    """All times are stored as naive India time (one region, SQLite has no time zones)."""
    return datetime.now(IST).replace(tzinfo=None, microsecond=0)


class User(SQLModel, table=True):
    __tablename__ = "users"
    id: int | None = Field(default=None, primary_key=True)
    name: str
    phone: str = Field(index=True, unique=True)
    village_id: str | None = None
    roles: str = "farmer"          # "farmer", "rider" or "farmer,rider" (one person can be both)
    created_at: NaiveDatetime = Field(default_factory=now_ist)
    is_synthetic: bool = False

    def role_list(self) -> list[str]:
        return [r for r in self.roles.split(",") if r]

    def has_role(self, role: str) -> bool:
        return role in self.role_list()


class Vehicle(SQLModel, table=True):
    __tablename__ = "vehicles"
    id: int | None = Field(default=None, primary_key=True)
    owner_id: int = Field(foreign_key="users.id", index=True)
    type: str                      # tempo | pickup | small_truck | tractor_trolley (settings.json rates)
    capacity_qtl: float
    mileage_kmpl: float
    allows_livestock: bool = False
    is_synthetic: bool = False


class LoadRequest(SQLModel, table=True):
    __tablename__ = "load_requests"
    __table_args__ = (CheckConstraint(f"status IN {LOAD_STATUSES}", name="load_status"),)
    id: int | None = Field(default=None, primary_key=True)
    farmer_id: int = Field(foreign_key="users.id", index=True)
    pickup_id: str
    drop_id: str
    item: str                      # crop or goods, e.g. onion, fertilizer
    quantity_qtl: float
    ready_at: NaiveDatetime
    price_rs: int | None = None
    breakdown_json: str | None = Field(default=None, sa_column=Column(Text))
    status: str = Field(default="open", index=True)
    rider_id: int | None = Field(default=None, foreign_key="users.id")
    vehicle_id: int | None = Field(default=None, foreign_key="vehicles.id")
    created_at: NaiveDatetime = Field(default_factory=now_ist)
    accepted_at: NaiveDatetime | None = None
    started_at: NaiveDatetime | None = None
    delivered_at: NaiveDatetime | None = None
    cancelled_at: NaiveDatetime | None = None
    is_synthetic: bool = False


class RideOffer(SQLModel, table=True):
    __tablename__ = "ride_offers"
    __table_args__ = (CheckConstraint(f"status IN {RIDE_STATUSES}", name="ride_status"),)
    id: int | None = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="users.id", index=True)
    vehicle_id: int = Field(foreign_key="vehicles.id")
    from_id: str
    to_id: str
    depart_at: NaiveDatetime
    free_qtl: float
    status: str = Field(default="open", index=True)
    created_at: NaiveDatetime = Field(default_factory=now_ist)
    is_synthetic: bool = False


class Rating(SQLModel, table=True):
    __tablename__ = "ratings"
    __table_args__ = (CheckConstraint("stars BETWEEN 1 AND 5", name="stars_1_to_5"),)
    id: int | None = Field(default=None, primary_key=True)
    load_id: int = Field(foreign_key="load_requests.id", index=True)
    from_user: int = Field(foreign_key="users.id")
    to_user: int = Field(foreign_key="users.id")
    stars: int
    comment: str | None = None
    created_at: NaiveDatetime = Field(default_factory=now_ist)
    is_synthetic: bool = False
