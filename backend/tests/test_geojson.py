"""T12: plans as GeoJSON for the map."""
import pytest
from fastapi.testclient import TestClient

from app.main import app

pytestmark = pytest.mark.slow   # plans a day with OR-Tools

client = TestClient(app)
DAY = "2026-12-02"


def test_geojson_for_each_method():
    assert client.get("/plans/2099-01-01/geojson").status_code == 404
    for method in ("ortools", "fcfs", "solo"):
        plan = client.post(f"/plans/{DAY}", params={"method": method, "time_limit": 3}).json()
        gj = client.get(f"/plans/{DAY}/geojson").json()
        assert gj["type"] == "FeatureCollection" and gj["properties"]["method"] == method
        lines = [f for f in gj["features"] if f["geometry"]["type"] == "LineString"]
        points = [f for f in gj["features"] if f["geometry"]["type"] == "Point"]
        assert {f["properties"]["trip_id"] for f in lines} == {t["id"] for t in plan["trips"]}
        assert {f["properties"]["leg"] for f in lines} <= {"loaded", "return", "empty"}
        assert points
        for f in lines:
            for lon, lat in f["geometry"]["coordinates"]:   # GeoJSON order is [lon, lat]
                assert 74.5 < lon < 76.5 and 26.3 < lat < 27.6
            assert (f["properties"]["load_qtl"] == 0) == (f["properties"]["leg"] == "empty")
        # leaving home and the run back home are empty whenever drawn (they are skipped when a
        # trip starts or ends in the vehicle's own village, e.g. a return load delivered home)
        n_stops = {t["id"]: len(t["stops"]) for t in plan["trips"]}
        for f in lines:
            p = f["properties"]
            if p["seq"] in (0, n_stops[p["trip_id"]]):
                assert p["leg"] == "empty"


def test_compare_reports_return_load_effect():
    rows = client.get(f"/compare/{DAY}", params={"time_limit": 3}).json()
    by = {r["method"]: r for r in rows}
    assert set(by) == {"solo", "fcfs", "ortools", "ortools_no_return_loads"}
    assert by["ortools_no_return_loads"]["return_loads_served"] == 0
    eff = by["ortools"]["return_load_effect"]
    assert eff["return_loads_served"] == by["ortools"]["return_loads_served"] <= by["ortools"]["return_loads_requested"]
    assert eff["saved_vs_separate_trips_rs"] == eff["separate_trips_cost_rs"] - eff["extra_cost_rs"]
    assert eff["empty_km_saved"] == round(eff["empty_km_without_return_loads"] - eff["empty_km_with_return_loads"], 1)
