"use client";
// "Today in the cluster" (DESIGN.md §4.3): map left, controls + metrics + trips right.
import dynamic from "next/dynamic";
import CompareTable from "./CompareTable";
import { useCallback, useEffect, useMemo, useState } from "react";
import TopBar from "./TopBar";
import {
  DEMO_LABEL, fmtTime, getGeoJSON, getLocations, getShipments, km, makePlan, pct, REAL_LABEL, rs, shortName,
  type Location, type Method, type Plan, type PlanGeoJSON, type Shipment, type Trip,
} from "@/lib/api";

// Leaflet touches `window`, so the map renders only in the browser.
const TripMap = dynamic(() => import("./TripMap"), {
  ssr: false,
  loading: () => <div className="map map-loading">Loading map…</div>,
});

const METHODS: { id: Method; label: string; hint: string }[] = [
  { id: "solo", label: "Solo", hint: "Everyone books their own trip on the cheapest vehicle that fits" },
  { id: "fcfs", label: "FCFS", hint: "First come, first served, no pooling" },
  { id: "ortools", label: "Optimized", hint: "Shared trips + return loads (OR-Tools)" },
];

export default function Dashboard() {
  const [locations, setLocations] = useState<Location[]>([]);
  const [days, setDays] = useState<string[]>([]);
  const [day, setDay] = useState("");
  const [method, setMethod] = useState<Method>("ortools");
  const [plan, setPlan] = useState<Plan | null>(null);
  const [geo, setGeo] = useState<PlanGeoJSON | null>(null);
  const [shipments, setShipments] = useState<Shipment[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [selected, setSelected] = useState<string | null>(null);

  useEffect(() => {
    Promise.all([getLocations(), getShipments()])
      .then(([locs, ships]) => {
        setLocations(locs);
        const ds = [...new Set(ships.map((s) => s.day))].sort();
        setDays(ds);
        setDay((d) => d || ds[0] || "");
      })
      .catch((e: Error) => setError(e.message));
  }, []);

  useEffect(() => {
    if (!day) return;
    getShipments(day).then(setShipments).catch(() => setShipments([]));
  }, [day]);

  const runPlan = useCallback(async () => {
    if (!day) return;
    setBusy(true);
    setError(null);
    setSelected(null);
    try {
      const p = await makePlan(day, method);
      setPlan(p);
      setGeo(await getGeoJSON(day));
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }, [day, method]);

  const names = useMemo(() => Object.fromEntries(locations.map((l) => [l.id, l.name])), [locations]);
  const shipById = useMemo(() => Object.fromEntries(shipments.map((s) => [s.id, s])), [shipments]);
  const count = (f: (s: Shipment) => boolean) => shipments.filter(f).length;
  const m = plan?.metrics;
  const stale = plan && (plan.day !== day || plan.method !== method);

  return (
    <div className="page">
      <TopBar sub="आज का क्लस्टर · Today in the cluster – Jaipur pilot" />
      <div className="banner">
        Places: <b>Real (PMGSY)</b> · Bookings, vehicles, trips: <b>{DEMO_LABEL}</b> (synthetic) · Sources: {REAL_LABEL}.
        Distances are straight-line estimates; costs from diesel, mileage, wear and driver time.
      </div>

      <main className="layout">
        <section className="map-wrap">
          <TripMap locations={locations} geojson={stale ? null : geo} selectedTrip={selected} onSelectTrip={setSelected} />
          <div className="legend">
            <span><i className="sw loaded" /> Loaded</span>
            <span><i className="sw return" /> Return load</span>
            <span><i className="sw empty" /> Empty</span>
            <span><i className="dot mandi" /> Mandi</span>
            <span><i className="dot village" /> Village</span>
            <span><i className="dot centre" /> Collection centre</span>
            <span><i className="dot vet" /> Vet hospital</span>
            <span className="muted">Places: Real (PMGSY)</span>
          </div>
        </section>

        <aside className="panel">
          <div className="controls card">
            <label className="field">
              <span>Day</span>
              <select value={day} onChange={(e) => setDay(e.target.value)}>
                {days.map((d) => (
                  <option key={d} value={d}>{d}</option>
                ))}
              </select>
            </label>
            <div className="field">
              <span>Method</span>
              <div className="seg" role="radiogroup" aria-label="Planning method">
                {METHODS.map((x) => (
                  <button
                    key={x.id}
                    role="radio"
                    aria-checked={method === x.id}
                    className={method === x.id ? "on" : ""}
                    title={x.hint}
                    onClick={() => setMethod(x.id)}
                  >
                    {x.label}
                  </button>
                ))}
              </div>
              <small className="muted">{METHODS.find((x) => x.id === method)?.hint}</small>
            </div>
            <button className="primary" onClick={runPlan} disabled={busy || !day}>
              {busy ? "Finding shared trips…" : "Plan day"}
            </button>
            <small className="muted">
              {shipments.length} requests on {day || "–"} ({count((s) => s.load_type === "goods")} return loads,{" "}
              {count((s) => s.load_type === "livestock")} livestock, {count((s) => s.destinations.length > 1)} multi-drop) ·{" "}
              {DEMO_LABEL}
            </small>
          </div>

          {error && <div className="error card">{error}</div>}

          <CompareTable day={day} />

          {!plan && !busy && !error && (
            <div className="card empty-state">Pick a day and press <b>Plan day</b> to see shared trips on the map.</div>
          )}

          {m && (
            <>
              {stale && <div className="note">Showing the last plan ({plan.method}, {plan.day}). Press Plan day to update.</div>}
              <div className="metrics">
                <Metric label="Cost per quintal" value={rs(m.cost_per_quintal_rs)} />
                <Metric label="Utilization" value={pct(m.utilization)} hint="load-km ÷ capacity-km" />
                <Metric label="Empty km share" value={pct(m.empty_share)} hint={km(m.empty_km)} />
                <Metric label="Served" value={`${m.served} / ${m.requests}`} hint={m.unserved ? `${m.unserved} unserved` : "all served"} />
                <Metric label="Vehicles used" value={String(m.vehicles_used)} hint={km(m.total_km)} />
                <Metric label="Return loads" value={`${m.return_loads_served} / ${m.return_loads_requested}`} hint="carried" />
              </div>

              <h2 className="h2">Trips ({plan.trips.length})</h2>
              <ul className="trips">
                {plan.trips.map((t) => (
                  <TripCard
                    key={t.id}
                    trip={t}
                    names={names}
                    hasReturn={t.shipment_ids.some((id) => shipById[id]?.load_type === "goods")}
                    hasLivestock={t.shipment_ids.some((id) => shipById[id]?.load_type === "livestock")}
                    hasMulti={t.shipment_ids.some((id) => (shipById[id]?.destinations.length ?? 0) > 1)}
                    selected={selected === t.id}
                    onClick={() => setSelected(selected === t.id ? null : t.id)}
                  />
                ))}
              </ul>
            </>
          )}
        </aside>
      </main>
    </div>
  );
}

function Metric({ label, value, hint }: { label: string; value: string; hint?: string }) {
  return (
    <div className="metric">
      <div className="metric-label">{label}</div>
      <div className="metric-value">{value}</div>
      {hint && <div className="metric-hint">{hint}</div>}
    </div>
  );
}

function TripCard({ trip, names, hasReturn, hasLivestock, hasMulti, selected, onClick }: {
  trip: Trip; names: Record<string, string>; hasReturn: boolean; hasLivestock: boolean; hasMulti: boolean;
  selected: boolean; onClick: () => void;
}) {
  const route = trip.stops.map((s) => shortName(names[s.location_id], s.location_id));
  const compact = route.filter((r, i) => r !== route[i - 1]);
  return (
    <li className={`trip ${selected ? "sel" : ""}`} onClick={onClick}>
      <div className="trip-head">
        <b>{trip.vehicle_id}</b>
        <span className={`chip ${trip.status}`}>{trip.status}</span>
        {hasReturn && <span className="chip ret">return load</span>}
        {hasLivestock && <span className="chip">livestock</span>}
        {hasMulti && <span className="chip">multi-drop</span>}
      </div>
      <div className="trip-route">{compact.join(" → ")}</div>
      <div className="trip-meta">
        {trip.shipment_ids.length} shipments · {km(trip.km)} ({km(trip.empty_km)} empty) · {rs(trip.cost_rs)}
        {trip.stops[0]?.eta_min != null && ` · starts ${fmtTime(trip.stops[0].eta_min)}`}
      </div>
    </li>
  );
}
