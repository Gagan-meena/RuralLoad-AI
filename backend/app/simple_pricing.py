"""Simple app pricing (step S2, rule from the user's plan 16 Dec).

    price = pickup -> drop km on the SMALLEST vehicle type that fits the load
            (fuel + driver time + wear, rates from settings.json) x (1 + margin by role)
    - no empty drive from a vehicle's home (unlike the optimizer's solo price)
    - minimum fare ₹200, always: the top-up goes to the driver (short trips stay worth taking)

Distances: straight line x road_factor (settings routing_fallback, same as the rest of the app);
minutes = km / avg_speed_kmph. Vehicle types, capacity and mileage: settings.json "vehicles".
"""
from functools import lru_cache

from app.pack import load_pack
from app.settings import load_settings, num
from optimizer.distances import haversine_km

MIN_FARE_RS = 200


@lru_cache(maxsize=1)
def _locs() -> dict:
    return {l["id"]: l for l in load_pack()["locations"]}


def place(loc_id: str) -> dict | None:
    return _locs().get(loc_id)


def road_km(a: str, b: str) -> float:
    """Road km between two pack locations: straight line x road_factor (no OSRM in the demo)."""
    s, la, lb = load_settings(), _locs()[a], _locs()[b]
    return haversine_km((la["lat"], la["lon"]), (lb["lat"], lb["lon"])) * num(s["routing_fallback"]["road_factor"])


def detour_km(a: str, pickup: str, drop: str, b: str) -> float:
    """Corridor filter (same rule as optimizer.driver._detour_km for a one-drop load):
    A -> pickup -> drop -> B minus A -> B."""
    return road_km(a, pickup) + road_km(pickup, drop) + road_km(drop, b) - road_km(a, b)


def vehicle_types() -> list[tuple[str, dict]]:
    """(type, settings row) from smallest to largest capacity."""
    v = load_settings()["vehicles"]
    rows = [(t, r) for t, r in v.items() if isinstance(r, dict) and "capacity_qtl" in r]
    return sorted(rows, key=lambda x: x[1]["capacity_qtl"])


def smallest_type(quantity_qtl: float) -> str | None:
    return next((t for t, r in vehicle_types() if r["capacity_qtl"] >= quantity_qtl), None)


def price(pickup_id: str, drop_id: str, quantity_qtl: float, role: str = "farmer") -> dict | None:
    """Breakdown; fuel + driver time + wear = base; base + min-fare top-up + platform fee = price.
    None if no vehicle type can carry the load (over 40 qtl)."""
    s = load_settings()
    vtype = smallest_type(quantity_qtl)
    if vtype is None:
        return None
    spec = dict(vehicle_types())[vtype]
    km = road_km(pickup_id, drop_id)
    minutes = km / num(s["routing_fallback"]["avg_speed_kmph"]) * 60
    fuel = km * num(s["fuel"]["diesel_rs_per_litre"]) / spec["mileage_kmpl"]
    wear = km * s["pricing"]["wear_rs_per_km"][vtype]
    driver_time = minutes * num(s["pricing"]["driver_rate_rs_per_hour"]) / 60
    m = s["pricing"]["margin"].get(role, s["pricing"]["margin"]["farmer"])
    fuel_rs, wear_rs, time_rs = round(fuel), round(wear), round(driver_time)
    base = fuel_rs + wear_rs + time_rs
    fee = round(base * m)
    top_up = max(0, MIN_FARE_RS - (base + fee))
    total = base + top_up + fee
    return {
        "pricing_mode": "simple_pickup_to_drop",
        "km": round(km, 1), "minutes": round(minutes), "vehicle_type": vtype,
        "vehicle_capacity_qtl": spec["capacity_qtl"], "quantity_qtl": quantity_qtl,
        "fuel_rs": fuel_rs, "driver_time_rs": time_rs, "wear_rs": wear_rs,
        "base_rs": base,
        "min_fare_top_up_rs": top_up, "min_fare_applied": top_up > 0, "min_fare_rs": MIN_FARE_RS,
        "margin_pct": round(m * 100, 1), "platform_fee_rs": fee,
        "driver_gets_rs": base + top_up,
        "price_rs": total,
        "role": role,
    }
