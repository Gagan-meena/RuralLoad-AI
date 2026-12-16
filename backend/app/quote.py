"""Price of one load request in the simple app (S1): the existing pricing code as a library.

price = solo trip on the cheapest compatible vehicle of the app's fleet (home -> pickup -> drop -> home,
km x rs_per_km + driving minutes x rs_per_min, rates from settings.json) x (1 + platform fee).
A vehicle's home is its owner's village. The app's vehicles have no wear rate or working hours, so the
settings default wear for the type is used and every vehicle counts as available 06:00-20:00.
"""
from functools import lru_cache

from app.pack import load_pack, shipment_record
from app.settings import animals, load_settings, vehicle_cost_rates
from optimizer.core import build_instance
from optimizer.pricing import solo_quote

DAY = "app"            # the pricing instance needs a day label; the app has no day planning
HOURS = (360, 1200)    # 06:00-20:00: assumed working hours for the on-time check


@lru_cache(maxsize=1)
def pack():
    return load_pack()


def load_type(item: str) -> str:
    s = load_settings()
    if item in animals(s):
        return "livestock"
    crops = {k for k in s["crop_yield_qtl_per_acre"] if not k.startswith("_")}
    return "produce" if item in crops else "goods"


def fleet_rows(vehicles, home_of) -> list[dict]:
    """App vehicles (db rows or dicts) in the planner's shape. home_of(owner_id) -> village id."""
    s = load_settings()
    out = []
    for v in vehicles:
        g = v if isinstance(v, dict) else v.model_dump()
        home = home_of(g["owner_id"])
        if not home:
            continue
        out.append({"id": f"app{g['id']}", "type": g["type"], "capacity_qtl": float(g["capacity_qtl"]),
                    "mileage_kmpl": float(g["mileage_kmpl"]), "home_id": home,
                    "available_from_min": HOURS[0], "available_to_min": HOURS[1],
                    "allows_livestock": bool(g["allows_livestock"]), "max_livestock_units": 0.0}
                   | vehicle_cost_rates(g["type"], float(g["mileage_kmpl"]), None, s))
    return out


def quote(pickup_id: str, drop_id: str, item: str, quantity_qtl: float, ready_min: int,
          fleet: list[dict], role: str = "farmer") -> dict | None:
    """Breakdown dict (price_rs, solo_price_rs, fuel/driver time/wear, platform fee) or None if no vehicle fits."""
    p = pack()
    s = load_settings()
    rec = shipment_record({"id": "q1", "day": DAY, "shipper_role": role, "load_type": load_type(item),
                           "commodity": item, "quantity_qtl": quantity_qtl, "heads": 0,
                           "pickup_id": pickup_id, "destinations": [drop_id], "perishable": 0,
                           "ready_min": ready_min % 1440, "deadline_min": 1439}, s)
    sc = {"locations": p["locations"], "vehicles": fleet, "shipments": [rec],
          "routing": p["routing"], "pricing": p["pricing"]}
    return solo_quote(build_instance(sc, DAY), 0)
