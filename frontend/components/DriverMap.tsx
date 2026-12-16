"use client";
// Driver map: places (click one to choose it as the destination), the chosen route with loaded legs
// solid and empty legs dashed (DESIGN.md §3), and pickup / drop markers. Straight lines, not roads.
import "leaflet/dist/leaflet.css";
import { useEffect } from "react";
import { CircleMarker, MapContainer, Polyline, TileLayer, Tooltip, useMap } from "react-leaflet";
import type { LatLngBoundsExpression, PathOptions } from "leaflet";
import { shortName, type Location } from "@/lib/api";

export interface DriverLeg {
  from: [number, number];
  to: [number, number];
  loaded: boolean;
}
export interface DriverMark {
  at: [number, number];
  kind: "start" | "end" | "pickup" | "drop";
  label: string;
}

const LEG: Record<"loaded" | "empty", PathOptions> = {
  loaded: { color: "#1F4D3A", weight: 5, opacity: 0.95 },
  empty: { color: "#5E6560", weight: 3, opacity: 0.9, dashArray: "7 7" },
};
const MARK: Record<DriverMark["kind"], PathOptions & { radius: number }> = {
  start: { radius: 9, color: "#1F4D3A", fillColor: "#ffffff", fillOpacity: 1, weight: 3 },
  end: { radius: 10, color: "#1F4D3A", fillColor: "#1F4D3A", fillOpacity: 1, weight: 2 },
  pickup: { radius: 8, color: "#1F4D3A", fillColor: "#5fb37e", fillOpacity: 1, weight: 2 },
  drop: { radius: 8, color: "#8a5a00", fillColor: "#E3A72F", fillOpacity: 1, weight: 2 },
};

function Fit({ points }: { points: [number, number][] }) {
  const map = useMap();
  const key = points.map((p) => p.join(",")).join(";");
  useEffect(() => {
    if (points.length < 2) return;
    const lats = points.map((p) => p[0]);
    const lons = points.map((p) => p[1]);
    const b: LatLngBoundsExpression = [
      [Math.min(...lats), Math.min(...lons)],
      [Math.max(...lats), Math.max(...lons)],
    ];
    map.fitBounds(b, { padding: [40, 40], maxZoom: 12 });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key, map]);
  return null;
}

interface Props {
  locations: Location[];
  legs: DriverLeg[];
  marks: DriverMark[];
  onPick?: (id: string) => void;
}

export default function DriverMap({ locations, legs, marks, onPick }: Props) {
  const pts = marks.map((m) => m.at);
  return (
    <MapContainer center={[26.95, 75.6]} zoom={10} className="map" scrollWheelZoom>
      <TileLayer
        attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'
        url="https://tile.openstreetmap.org/{z}/{x}/{y}.png"
      />
      <Fit points={pts.length >= 2 ? pts : locations.filter((l) => l.type === "mandi").map((l) => [l.lat, l.lon])} />
      {locations.map((l) => {
        const mandi = l.type === "mandi";
        return (
          <CircleMarker
            key={l.id}
            center={[l.lat, l.lon]}
            radius={mandi ? 6 : 3}
            pathOptions={mandi
              ? { color: "#1F4D3A", fillColor: "#ffffff", fillOpacity: 1, weight: 2 }
              : { color: "#8a948e", fillColor: "#ffffff", fillOpacity: 1, weight: 1 }}
            eventHandlers={onPick ? { click: () => onPick(l.id) } : undefined}
          >
            <Tooltip direction="top">{shortName(l.name, l.id)}{onPick ? " · tap to go here" : ""}</Tooltip>
          </CircleMarker>
        );
      })}
      {legs.map((g, i) => (
        <Polyline key={`leg-${i}`} positions={[g.from, g.to]} pathOptions={g.loaded ? LEG.loaded : LEG.empty} />
      ))}
      {marks.map((m, i) => (
        <CircleMarker key={`m-${i}`} center={m.at} radius={MARK[m.kind].radius} pathOptions={MARK[m.kind]}>
          <Tooltip direction="top" permanent={m.kind === "start" || m.kind === "end"} className="town-label">
            {m.label}
          </Tooltip>
        </CircleMarker>
      ))}
    </MapContainer>
  );
}
