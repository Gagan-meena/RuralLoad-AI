"""Distance and travel-time matrices.

Uses OSRM's /table service when OSRM_URL is set (see docker-compose.yml), otherwise
falls back to straight-line distance x a road factor at one average speed. The fallback's
road factor and speed come from settings.json -> routing_fallback (passed in by the caller).
The Delhivery start-hour factor is applied to OSRM times only (core.Instance.leg_factor), never to
the fallback, which already uses a rural average speed.
"""
import json
import math
import os
import urllib.request


def haversine_km(a, b):
    lat1, lon1 = map(math.radians, a)
    lat2, lon2 = map(math.radians, b)
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return 2 * 6371.0 * math.asin(math.sqrt(h))


def _osrm_table(points, base_url):
    coords = ";".join(f"{lon},{lat}" for lat, lon in points)
    url = f"{base_url.rstrip('/')}/table/v1/driving/{coords}?annotations=distance,duration"
    with urllib.request.urlopen(url, timeout=30) as r:
        data = json.load(r)
    km = [[(d or 0) / 1000.0 for d in row] for row in data["distances"]]
    minutes = [[(t or 0) / 60.0 for t in row] for row in data["durations"]]
    return km, minutes, "straight_line"


def matrices(points, fallback):
    """points: list of (lat, lon); fallback: {"road_factor", "speed_kmph"} used when OSRM is not set.
    Returns (km_matrix, minutes_matrix, source) with source "osrm" or "straight_line"."""
    base = os.getenv("OSRM_URL")
    if base:
        try:
            return (*_osrm_table(points, base), "osrm")
        except Exception as e:  # fall back rather than fail the demo
            print(f"[distances] OSRM unavailable ({e}); using straight-line fallback")
    n = len(points)
    km = [[haversine_km(points[i], points[j]) * fallback["road_factor"] for j in range(n)] for i in range(n)]
    minutes = [[km[i][j] / fallback["speed_kmph"] * 60.0 for j in range(n)] for i in range(n)]
    return km, minutes, "straight_line"
