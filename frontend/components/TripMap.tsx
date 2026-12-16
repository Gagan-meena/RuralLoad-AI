"use client";
// Leaflet map: real PMGSY places (mandis, villages, collection centres, warehouses, vet hospitals)
// plus each trip leg styled by what it carries.
// Loaded: solid green. Return load: mustard. Empty: dashed grey (DESIGN.md §3).
import "leaflet/dist/leaflet.css";
import { useEffect, useMemo } from "react";
import { CircleMarker, GeoJSON, MapContainer, TileLayer, Tooltip, useMap } from "react-leaflet";
import type { LatLngBoundsExpression, PathOptions } from "leaflet";
import { shortName, type LegProps, type Location, type LocationType, type PlanGeoJSON } from "@/lib/api";

const LEG_STYLE: Record<LegProps["leg"], PathOptions> = {
  loaded: { color: "#1F4D3A", weight: 4, opacity: 0.9 },
  return: { color: "#E3A72F", weight: 4, opacity: 0.95 },
  empty: { color: "#5E6560", weight: 2.5, opacity: 0.85, dashArray: "6 6" },
};

// Mandis stand out with permanent labels; the 140+ collection points stay small so trips remain readable.
const PLACE_STYLE: Record<LocationType, { radius: number; style: PathOptions }> = {
  mandi: { radius: 9, style: { color: "#1F4D3A", fillColor: "#1F4D3A", fillOpacity: 1, weight: 2 } },
  village: { radius: 4, style: { color: "#4d5a53", fillColor: "#ffffff", fillOpacity: 1, weight: 1.5 } },
  collection_centre: { radius: 3, style: { color: "#8a7a4a", fillColor: "#E3A72F", fillOpacity: 0.7, weight: 1 } },
  warehouse: { radius: 4, style: { color: "#8a7a4a", fillColor: "#E3A72F", fillOpacity: 0.9, weight: 1.5 } },
  cold_storage: { radius: 4, style: { color: "#2f6f8f", fillColor: "#9cc9dc", fillOpacity: 1, weight: 1.5 } },
  veterinary: { radius: 4, style: { color: "#8f3b2f", fillColor: "#ffffff", fillOpacity: 1, weight: 2 } },
};
const PLACE_NAME: Record<LocationType, string> = {
  mandi: "Mandi", village: "Village", collection_centre: "Collection centre", warehouse: "Warehouse",
  cold_storage: "Cold storage", veterinary: "Vet hospital",
};

function FitBounds({ locations }: { locations: Location[] }) {
  const map = useMap();
  useEffect(() => {
    if (!locations.length) return;
    const lats = locations.map((l) => l.lat);
    const lons = locations.map((l) => l.lon);
    const b: LatLngBoundsExpression = [
      [Math.min(...lats), Math.min(...lons)],
      [Math.max(...lats), Math.max(...lons)],
    ];
    map.fitBounds(b, { padding: [24, 24] });
  }, [locations, map]);
  return null;
}

interface Props {
  locations: Location[];
  geojson: PlanGeoJSON | null;
  selectedTrip: string | null;
  onSelectTrip: (id: string | null) => void;
}

export default function TripMap({ locations, geojson, selectedTrip, onSelectTrip }: Props) {
  const legs = useMemo(
    () =>
      geojson
        ? { ...geojson, features: geojson.features.filter((f) => f.geometry.type === "LineString") }
        : null,
    [geojson],
  );

  const style = (f?: GeoJSON.Feature): PathOptions => {
    const p = f?.properties as LegProps;
    const base = LEG_STYLE[p.leg];
    if (!selectedTrip) return base;
    return p.trip_id === selectedTrip
      ? { ...base, weight: (base.weight ?? 3) + 2, opacity: 1 }
      : { ...base, opacity: 0.12 };
  };

  return (
    <MapContainer center={[26.9, 75.5]} zoom={10} className="map" scrollWheelZoom>
      <TileLayer
        attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'
        url="https://tile.openstreetmap.org/{z}/{x}/{y}.png"
      />
      <FitBounds locations={locations} />
      {legs && (
        <GeoJSON
          // re-mount when the plan or the highlighted trip changes so styles refresh
          key={`${geojson?.properties.method}-${geojson?.properties.day}-${legs.features.length}-${selectedTrip}`}
          data={legs as GeoJSON.FeatureCollection}
          style={style}
          onEachFeature={(f, layer) => {
            const p = f.properties as LegProps;
            const what =
              p.leg === "empty"
                ? "empty"
                : `${p.load_qtl} qtl ${p.leg === "return" ? "(return load)" : p.livestock ? "(livestock)" : ""}`;
            layer.bindTooltip(`${p.vehicle_id} · trip ${p.trip_id}<br/>${p.from_id} → ${p.to_id}: ${what}`, {
              sticky: true,
            });
            layer.on("click", () => onSelectTrip(p.trip_id === selectedTrip ? null : p.trip_id));
          }}
        />
      )}
      {locations.map((l) => {
        const look = PLACE_STYLE[l.type] ?? PLACE_STYLE.village;
        const label = l.type === "mandi";
        return (
          <CircleMarker key={l.id} center={[l.lat, l.lon]} radius={look.radius} pathOptions={look.style}>
            <Tooltip direction="top" permanent={label} className={label ? "town-label" : ""}>
              {label ? (
                shortName(l.name, l.id)
              ) : (
                <>
                  {l.name}
                  <br />
                  <small>{PLACE_NAME[l.type] ?? l.type} · {l.source_label ?? "Real (PMGSY)"}</small>
                </>
              )}
            </Tooltip>
          </CircleMarker>
        );
      })}
    </MapContainer>
  );
}
