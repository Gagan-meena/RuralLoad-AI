"""Turn a plan into GeoJSON for the map: one LineString per trip leg, plus the locations it touches.

Leg types (property `leg`):
    loaded  carrying produce or livestock (produce possibly mixed with return loads; `livestock` flag set)
    return  carrying only return loads (inputs from a mandi-town dealer back to a village)
    empty   nothing on board (deadhead, including the run home)
Lines are straight between stops; real road geometry needs OSRM (T31).
Coordinates are [lon, lat] as GeoJSON requires.
"""


def plan_geojson(plan, scenario):
    locs = {loc["id"]: loc for loc in scenario["locations"]}
    homes = {v["id"]: v["home_id"] for v in scenario["vehicles"]}
    ships = {s["id"]: s for s in scenario["shipments"]}
    features, used = [], set()

    for t in plan["trips"]:
        home = homes[t["vehicle_id"]]
        path = [(home, None)] + [(st["location_id"], st) for st in t["stops"]] + [(home, None)]
        on_board = {}  # shipment id -> quintals still on board (a multi-drop load leaves in parts)
        for seq, ((a, stop), (b, _)) in enumerate(zip(path, path[1:])):
            if stop:  # the load changes when the vehicle leaves stop `a`
                sid, q = stop["shipment_id"], stop.get("quantity_qtl", ships[stop["shipment_id"]]["quantity_qtl"])
                on_board[sid] = round(on_board.get(sid, 0) + (q if stop["action"] == "pickup" else -q), 2)
                if on_board[sid] <= 0.001:
                    del on_board[sid]
            used.update((a, b))
            if a == b:
                continue
            kinds = {ships[sid]["kind"] for sid in on_board}
            leg = "empty" if not on_board else "return" if kinds == {"return_load"} else "loaded"
            features.append({
                "type": "Feature",
                "geometry": {"type": "LineString",
                             "coordinates": [[locs[a]["lon"], locs[a]["lat"]], [locs[b]["lon"], locs[b]["lat"]]]},
                "properties": {"trip_id": t["id"], "vehicle_id": t["vehicle_id"], "status": t["status"],
                               "seq": seq, "from_id": a, "to_id": b, "leg": leg,
                               "load_qtl": round(sum(on_board.values()), 1),
                               "livestock": "livestock" in kinds,
                               "shipment_ids": sorted(on_board)},
            })

    for lid in sorted(used):
        loc = locs[lid]
        features.append({"type": "Feature",
                         "geometry": {"type": "Point", "coordinates": [loc["lon"], loc["lat"]]},
                         "properties": {"location_id": lid, "name": loc["name"], "type": loc["type"],
                                        "source_label": loc.get("source_label")}})

    return {"type": "FeatureCollection", "features": features,
            "properties": {"day": plan["day"], "method": plan["method"], "trips": len(plan["trips"]),
                           "note": "Trips are demo data; locations are real PMGSY points. Straight lines between "
                                   "stops, not road geometry. Map data © OpenStreetMap contributors (ODbL)."}}
