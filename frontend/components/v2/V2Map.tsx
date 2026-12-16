"use client";
// S4 rider map: open loads as pins at their pickup (🌾 crop / 📦 goods; grey if it doesn't fit), the
// rider's home, the tapped load's pickup -> drop line, and a ride's A -> B line. Straight lines, not roads.
// S5 tracking: rider's village -> pickup dashed (empty), pickup -> drop solid, 🚚 at the simulated position.
import "leaflet/dist/leaflet.css";
import { useEffect } from "react";
import { CircleMarker, MapContainer, Marker, Polyline, TileLayer, Tooltip, useMap } from "react-leaflet";
import L from "leaflet";
import type { V2Load, V2Track } from "@/lib/v2";

const CROPS = new Set(["wheat", "mustard", "bajra", "onion", "potato", "tomato"]);
const truck = L.divIcon({ className: "", html: '<div class="truck-pin">🚚</div>', iconSize: [40, 40], iconAnchor: [20, 20] });
const pin = (x: V2Load, selected: boolean) => L.divIcon({
  className: "",
  html: `<div class="req-pin ${CROPS.has(x.item) ? "produce" : "goods"}${x.fits === false ? " nofit" : ""}${selected ? " sel" : ""}">${CROPS.has(x.item) ? "🌾" : "📦"}</div>`,
  iconSize: [34, 34], iconAnchor: [17, 17],
});

function Fit({ points }: { points: [number, number][] }) {
  const map = useMap();
  const key = points.map((p) => p.join(",")).join(";");
  useEffect(() => {
    if (!points.length) return;
    if (points.length === 1) { map.setView(points[0], 11); return; }
    const lats = points.map((p) => p[0]), lons = points.map((p) => p[1]);
    map.fitBounds([[Math.min(...lats), Math.min(...lons)], [Math.max(...lats), Math.max(...lons)]], { padding: [30, 30], maxZoom: 12 });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key, map]);
  return null;
}

export default function V2Map({ loads = [], home, selected, onSelect, route, track }: {
  loads?: V2Load[]; home?: [number, number] | null; selected?: number | null; onSelect?: (id: number) => void;
  route?: { from: [number, number]; to: [number, number] } | null; track?: V2Track | null;
}) {
  const sel = loads.find((x) => x.id === selected);
  const tr = track?.home && track.pickup_at && track.drop_at ? track : null;
  const fit: [number, number][] = tr ? [tr.home!, tr.pickup_at!, tr.drop_at!]
    : sel?.pickup_at && sel.drop_at ? [sel.pickup_at, sel.drop_at, ...(home ? [home] : [])]
    : route ? [route.from, route.to] : [...loads.flatMap((x) => (x.pickup_at ? [x.pickup_at] : [])), ...(home ? [home] : [])];
  return (
    <MapContainer center={home ?? [26.9, 75.75]} zoom={10} className="v2-map" scrollWheelZoom>
      <TileLayer url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png" attribution="&copy; OpenStreetMap" />
      <Fit points={fit} />
      {tr && (
        <>
          <Polyline positions={[tr.home!, tr.pickup_at!]} pathOptions={{ color: "#5E6560", weight: 3, dashArray: "7 7" }} />
          <Polyline positions={[tr.pickup_at!, tr.drop_at!]} pathOptions={{ color: "#1F4D3A", weight: 5 }} />
          <CircleMarker center={tr.pickup_at!} radius={8} pathOptions={{ color: "#1F4D3A", fillColor: "#5fb37e", fillOpacity: 1 }}>
            <Tooltip direction="top">↑ माल यहाँ से · Pickup</Tooltip>
          </CircleMarker>
          <CircleMarker center={tr.drop_at!} radius={9} pathOptions={{ color: "#8a5a00", fillColor: "#E3A72F", fillOpacity: 1 }}>
            <Tooltip direction="top">↓ मंडी · Drop</Tooltip>
          </CircleMarker>
          {tr.at && <Marker position={tr.at} icon={truck} zIndexOffset={1000} />}
        </>
      )}
      {route && <Polyline positions={[route.from, route.to]} pathOptions={{ color: "#5E6560", weight: 4, dashArray: "8 8" }} />}
      {sel?.pickup_at && sel.drop_at && (
        <>
          <Polyline positions={[sel.pickup_at, sel.drop_at]} pathOptions={{ color: "#1F4D3A", weight: 5 }} />
          <CircleMarker center={sel.drop_at} radius={9} pathOptions={{ color: "#8a5a00", fillColor: "#E3A72F", fillOpacity: 1 }}>
            <Tooltip permanent direction="top">↓ {sel.drop.replace(/^Notified mandi, /, "").replace(/ \(.*\)$/, "")}</Tooltip>
          </CircleMarker>
        </>
      )}
      {home && (
        <CircleMarker center={home} radius={9} pathOptions={{ color: "#1F4D3A", fillColor: "#fff", fillOpacity: 1, weight: 3 }}>
          <Tooltip direction="bottom">घर · Home</Tooltip>
        </CircleMarker>
      )}
      {loads.filter((x) => x.pickup_at).map((x) => (
        <Marker key={x.id} position={x.pickup_at!} icon={pin(x, x.id === selected)} eventHandlers={{ click: () => onSelect?.(x.id) }}>
          <Tooltip direction="top">{x.quantity_qtl} qtl · ₹{x.earn_rs}</Tooltip>
        </Marker>
      ))}
    </MapContainer>
  );
}
