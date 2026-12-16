"""Reference values from data/pack/reference/settings.json (RULES.md rule 7: no hard-coded numbers).

Every price, vehicle spec, yield, farm-work rate, livestock factor, fleet-mix share and travel-time
factor the backend uses comes from this file. Each entry there carries a `source` or `assumption: true`.
Set PACK_DIR to use another data pack.
"""
import json
import os
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PACK_DIR = Path(os.getenv("PACK_DIR", ROOT / "data" / "pack"))


@lru_cache(maxsize=4)
def load_settings(pack_dir: str | None = None) -> dict:
    return json.loads((Path(pack_dir or PACK_DIR) / "reference" / "settings.json").read_text())


def num(entry):
    """Unwrap {"value": x, "source": ...} entries; plain numbers pass through."""
    return entry["value"] if isinstance(entry, dict) and "value" in entry else entry


def vehicle_cost_rates(vtype: str, mileage_kmpl: float, wear_rs_per_km: float | None, s: dict) -> dict:
    """Running cost of one vehicle: fuel + wear per km, driver time per driving minute.
    Trip cost = km x rs_per_km + driving_min x rs_per_min (SCOPE_V2 §3; tolls come with V3)."""
    fuel_key = "diesel_rs_per_litre"  # all pack vehicles are diesel
    fuel_rs_per_km = num(s["fuel"][fuel_key]) / mileage_kmpl
    wear = wear_rs_per_km if wear_rs_per_km is not None else s["pricing"]["wear_rs_per_km"][vtype]
    return {
        "fuel_rs_per_km": round(fuel_rs_per_km, 3),
        "wear_rs_per_km": wear,
        "rs_per_km": round(fuel_rs_per_km + wear, 3),
        "rs_per_min": round(num(s["pricing"]["driver_rate_rs_per_hour"]) / 60, 4),
    }


def livestock_units(animal: str, heads: int, s: dict) -> float:
    """Space a livestock load takes, in units (1 = one adult cow). Compare with max_livestock_units."""
    return round(heads * s["livestock_units_per_head"][animal], 3)


def livestock_qtl(animal: str, heads: int, s: dict) -> float:
    """Weight of a livestock load in quintals (heads x kg per head)."""
    return round(heads * s["livestock_kg_per_head"][animal] / 100, 1)


def animals(s: dict) -> set[str]:
    return {k for k in s["livestock_units_per_head"] if k not in ("note", "assumption")}
