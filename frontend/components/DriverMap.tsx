"use client";
// Driver map: places (click one to choose it as the destination), the chosen route with loaded legs
// solid and empty legs dashed (DESIGN.md §3), and pickup / drop markers. Straight lines, not roads.
// N2: open requests as markers at their pickup village (icon by load type), a pulsing marker while a
// farmer waits for a driver, and the visible area reported as a bbox (min_lon,min_lat,max_lon,max_lat).
import "leaflet/dist/leaflet.css";
import { useEffect } from "react";
import { CircleMarker, MapContainer, Marker, Polyline, TileLayer, Tooltip, useMap, useMapEvents } from "react-leaflet";
import L, { type LatLngBoundsExpression, type PathOptions } from "leaflet";
import { shortName, type LoadType, type Location, type OpenRequest } from "@/lib/api";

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

const ICON: Record<LoadType, string> = { produce: "🌾", goods: "📦", livestock: "🐄" };
const requestIcon = (r: OpenRequest, selected: boolean) =>
  L.divIcon({
    className: "",
    html: `<div class="req-pin ${r.load_type}${r.fits ? "" : " nofit"}${selected ? " sel" : ""}">${ICON[r.load_type]}</div>`,
    iconSize: [34, 34],
    iconAnchor: [17, 17],
  });
const truckIcon = L.divIcon({ className: "", html: '<div class="truck-pin">🚚</div>', iconSize: [40, 40], iconAnchor: [20, 20] });
const pulseIcon = L.divIcon({ className: "", html: '<div class="pulse-pin"><i></i></div>', iconSize: [24, 24], iconAnchor: [12, 12] });

/** Several requests from one village: fan them out a little so each can be tapped. */
function spread(reqs: OpenRequest[], i: number): [number, number] {
  const r = reqs[i];
  const same = reqs.filter((x) => x.pickup.id === r.pickup.id);
  const j = same.indexOf(r);
  if (same.length < 2) return [r.pickup.lat, r.pickup.lon];
  const a = (2 * Math.PI * j) / same.length;
  return [r.pickup.lat + 0.006 * Math.sin(a), r.pickup.lon + 0.007 * Math.cos(a)];
}

/** Reports the visible area after every pan / zoom (and once at start). */
function Bounds({ onBounds }: { onBounds: (bbox: string) => void }) {
  const send = (m: L.Map) => {
    const b = m.getBounds();
    onBounds([b.getWest(), b.getSouth(), b.getEast(), b.getNorth()].map((x) => x.toFixed(4)).join(","));
  };
  const map = useMapEvents({ moveend: () => send(map) });
  useEffect(() => send(map), [map]); // eslint-disable-line react-hooks/exhaustive-deps
  return null;
}

interface Props {
  locations: Location[];
  legs: DriverLeg[];
  marks: DriverMark[];
  onPick?: (id: string) => void;
  requests?: OpenRequest[];
  selected?: string | null;
  onRequest?: (id: string) => void;
  onBounds?: (bbox: string) => void;
  pulse?: [number, number] | null;
  truck?: { at: [number, number]; label: string } | null;   // demo tracking (no GPS)
}

export default function DriverMap({ locations, legs, marks, onPick, requests, selected, onRequest, onBounds, pulse, truck }: Props) {
  const pts = pulse ? [...marks.map((m) => m.at), pulse] : marks.map((m) => m.at);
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
      {onBounds && <Bounds onBounds={onBounds} />}
      {requests?.map((r, i) => (
        <Marker key={r.shipment_id} position={spread(requests, i)} icon={requestIcon(r, r.shipment_id === selected)}
          zIndexOffset={r.shipment_id === selected ? 1000 : 0}
          eventHandlers={onRequest ? { click: () => onRequest(r.shipment_id) } : undefined}>
          <Tooltip direction="top" offset={[0, -14]}>
            {r.quantity_qtl} qtl {r.commodity} · {shortName(r.pickup.name, r.pickup.id)}
          </Tooltip>
        </Marker>
      ))}
      {pulse && <Marker position={pulse} icon={pulseIcon} />}
      {truck && (
        <Marker position={truck.at} icon={truckIcon} zIndexOffset={2000}>
          <Tooltip direction="top" offset={[0, -16]} permanent className="town-label">{truck.label}</Tooltip>
        </Marker>
      )}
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
