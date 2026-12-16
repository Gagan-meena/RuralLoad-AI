"use client";
// Transporter – "My trips" (DESIGN.md §4.2): proposed trips for my vehicle as cards,
// stop list + small map, and Accept / Reject. Reject takes the vehicle off today's plan
// and re-plans the other loads (SECURITY.md §5). No login yet (T32): pick a vehicle.
import dynamic from "next/dynamic";
import { useCallback, useEffect, useMemo, useState } from "react";
import TopBar from "./TopBar";
import {
  acceptTrip, ApiError, cancelTrip, deliverTrip, startTrip, fmtTime, getGeoJSON, getLocations, getPlan, getShipments, getVehicles, km,
  makePlan, rejectTrip, rs, shortName,
  type LegProps, type Location, type Plan, type PlanGeoJSON, type Shipment, type Trip, type Vehicle,
} from "@/lib/api";
import { leftLabel, useSecondsLeft } from "@/lib/countdown";

const TripMap = dynamic(() => import("./TripMap"), {
  ssr: false,
  loading: () => <div className="map map-loading">Loading map…</div>,
});

const REASONS = ["Vehicle busy", "Route too long", "Pay too low", "Load not suitable"];

type Notice = { kind: "ok" | "info"; text: string } | null;

export default function TransporterView() {
  const [locations, setLocations] = useState<Location[]>([]);
  const [vehicles, setVehicles] = useState<Vehicle[]>([]);
  const [days, setDays] = useState<string[]>([]);
  const [day, setDay] = useState("");
  const [vehicleId, setVehicleId] = useState("");
  const [plan, setPlan] = useState<Plan | null>(null);
  const [noPlan, setNoPlan] = useState(false);
  const [geo, setGeo] = useState<PlanGeoJSON | null>(null);
  const [shipments, setShipments] = useState<Shipment[]>([]);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<Notice>(null);
  const [openTrip, setOpenTrip] = useState<string | null>(null);
  const [offPlan, setOffPlan] = useState<Set<string>>(new Set());

  useEffect(() => {
    Promise.all([getLocations(), getVehicles(), getShipments()])
      .then(([locs, vehs, ships]) => {
        setLocations(locs);
        setVehicles(vehs);
        const ds = [...new Set(ships.map((s) => s.day))].sort();
        setDays(ds);
        setDay((d) => d || ds[0] || "");
      })
      .catch((e: Error) => setError(e.message));
  }, []);

  const loadPlan = useCallback(async (d: string) => {
    setError(null);
    try {
      const p = await getPlan(d);
      setPlan(p);
      setNoPlan(false);
      setGeo(await getGeoJSON(d));
    } catch (e) {
      setPlan(null);
      setGeo(null);
      if (e instanceof ApiError && e.status === 404) setNoPlan(true);
      else setError((e as Error).message);
    }
  }, []);

  useEffect(() => {
    if (!day) return;
    setNotice(null);
    setOffPlan(new Set());
    setOpenTrip(null);
    loadPlan(day);
    getShipments(day).then(setShipments).catch(() => setShipments([]));
  }, [day, loadPlan]);

  // Default to the most shared proposed trip, so the demo opens on something worth deciding.
  useEffect(() => {
    if (vehicleId || !plan) return;
    const proposed = plan.trips.filter((t) => t.status === "proposed");
    const first = (proposed.length ? proposed : plan.trips)
      .reduce<Trip | undefined>((best, t) => (!best || t.shipment_ids.length > best.shipment_ids.length ? t : best), undefined);
    if (first) setVehicleId(first.vehicle_id);
  }, [plan, vehicleId]);

  const names = useMemo(() => Object.fromEntries(locations.map((l) => [l.id, l.name])), [locations]);
  const shipById = useMemo(() => Object.fromEntries(shipments.map((s) => [s.id, s])), [shipments]);
  const vehicle = vehicles.find((v) => v.id === vehicleId);
  const tripCount = useMemo(() => {
    const c: Record<string, number> = {};
    plan?.trips.forEach((t) => (c[t.vehicle_id] = (c[t.vehicle_id] ?? 0) + 1));
    return c;
  }, [plan]);
  const myTrips = useMemo(
    () =>
      (plan?.trips ?? [])
        .filter((t) => t.vehicle_id === vehicleId)
        .sort((a, b) => Number(b.status === "proposed") - Number(a.status === "proposed")),
    [plan, vehicleId],
  );

  const planDay = async () => {
    setBusy("plan");
    setError(null);
    try {
      await makePlan(day, "ortools");
      await loadPlan(day);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(null);
    }
  };

  const accept = async (trip: Trip) => {
    setBusy(trip.id);
    setError(null);
    try {
      const t = await acceptTrip(trip.id);
      setPlan((p) => (p ? { ...p, trips: p.trips.map((x) => (x.id === t.id ? t : x)) } : p));
      setNotice({ kind: "ok", text: `Trip ${t.id} accepted. It will not change unless you agree.` });
    } catch (e) {
      setError((e as Error).message);
      loadPlan(day);
    } finally {
      setBusy(null);
    }
  };

  /** Start / deliver / cancel (within the window) the vehicle's own accepted trip. */
  const act = async (trip: Trip, kind: "start" | "deliver" | "cancel") => {
    setBusy(trip.id);
    setError(null);
    try {
      if (kind === "cancel") {
        await cancelTrip(trip.id, trip.vehicle_id);
        setNotice({ kind: "ok", text: `Trip ${trip.id} cancelled. Its loads are being re-planned.` });
        await loadPlan(day);
      } else {
        const t = await (kind === "start" ? startTrip : deliverTrip)(trip.id, trip.vehicle_id);
        setPlan((p) => (p ? { ...p, trips: p.trips.map((x) => (x.id === t.id ? t : x)) } : p));
        setNotice({ kind: "ok", text: kind === "start" ? `Trip ${t.id} started – it can no longer be cancelled.` : `Trip ${t.id} delivered.` });
      }
    } catch (e) {
      setError((e as Error).message);
      loadPlan(day);
    } finally {
      setBusy(null);
    }
  };

  const reject = async (trip: Trip, reason: string) => {
    setBusy(trip.id);
    setError(null);
    try {
      const out = await rejectTrip(trip.id, reason);
      setPlan(out);
      setOffPlan((s) => new Set(s).add(out.rejected_vehicle_id));
      setOpenTrip(null);
      setGeo(await getGeoJSON(day));
      const waiting = out.needs_confirmation?.length ?? 0;
      setNotice({
        kind: "info",
        text:
          `Trip ${trip.id} rejected. ${out.rejected_vehicle_id} is off today's plan; the other loads were re-planned ` +
          `(${out.trips.length} trips, ${waiting} waiting for their transporter, ${out.unserved_ids.length} loads unserved).`,
      });
    } catch (e) {
      setError((e as Error).message);
      loadPlan(day);
    } finally {
      setBusy(null);
    }
  };

  const withTrips = vehicles.filter((v) => tripCount[v.id]);
  const withoutTrips = vehicles.filter((v) => !tripCount[v.id]);
  const vLabel = (v: Vehicle) =>
    `${v.id} · ${v.type.replace("_", " ")} ${v.capacity_qtl} qtl · ${shortName(names[v.home_id], v.home_id)}` +
    (tripCount[v.id] ? ` – ${tripCount[v.id]} trip${tripCount[v.id] > 1 ? "s" : ""}` : "");

  return (
    <div className="page">
      <TopBar sub="मेरी ट्रिप · My trips – transporter" />
      <div className="banner">Demo data (synthetic trips) on real PMGSY places. Demo: pick any vehicle (no login yet).</div>

      <main className="tp">
        <div className="card controls tp-controls">
          <label className="field">
            <span>Day</span>
            <select value={day} onChange={(e) => setDay(e.target.value)}>
              {days.map((d) => (
                <option key={d} value={d}>{d}</option>
              ))}
            </select>
          </label>
          <label className="field">
            <span>My vehicle</span>
            <select value={vehicleId} onChange={(e) => { setVehicleId(e.target.value); setOpenTrip(null); setNotice(null); }}>
              {!vehicleId && <option value="">Choose…</option>}
              {withTrips.length > 0 && (
                <optgroup label="Trips proposed today">
                  {withTrips.map((v) => <option key={v.id} value={v.id}>{vLabel(v)}</option>)}
                </optgroup>
              )}
              <optgroup label={withTrips.length ? "No trips today" : "Vehicles"}>
                {withoutTrips.map((v) => <option key={v.id} value={v.id}>{vLabel(v)}</option>)}
              </optgroup>
            </select>
          </label>
          {vehicle && (
            <p className="muted small tp-veh">
              {vehicle.owner} · {vehicle.example_model ?? vehicle.type} · capacity {vehicle.capacity_qtl} qtl
              {vehicle.allows_livestock ? ` · livestock ${vehicle.max_livestock_units} units` : ""} · running cost ₹
              {vehicle.rs_per_km?.toFixed(1)}/km + ₹{Math.round((vehicle.rs_per_min ?? 0) * 60)}/h driver · available{" "}
              {fmtTime(vehicle.available_from_min)}–{fmtTime(vehicle.available_to_min)}
            </p>
          )}
        </div>

        {error && <div className="error card">{error}</div>}
        {notice && <div className={`card notice ${notice.kind}`} role="status">{notice.text}</div>}
        {plan?.replanned_because && !notice && (
          <div className="note">Re-planned: {plan.replanned_because}. Changed trips need confirming again.</div>
        )}
        {plan && plan.method !== "ortools" && (
          <div className="note">
            Today&apos;s plan was made with the {plan.method.toUpperCase()} baseline on the dashboard, not shared trips.
          </div>
        )}

        {noPlan && (
          <div className="card empty-state">
            <p>No trips planned for {day} yet.</p>
            <button className="primary" onClick={planDay} disabled={busy === "plan"}>
              {busy === "plan" ? "Finding shared trips…" : "Plan this day"}
            </button>
          </div>
        )}

        {plan && vehicleId && (
          <>
            <div className="tp-head">
              <h2 className="h2">Trips for {vehicleId} ({myTrips.length})</h2>
              <button className="secondary" onClick={() => loadPlan(day)} disabled={!!busy}>Refresh</button>
            </div>
            {myTrips.length === 0 && (
              <div className="card empty-state">
                {offPlan.has(vehicleId)
                  ? "You rejected today's trip, so this vehicle is off the plan for the day."
                  : "No trips proposed for this vehicle today. Pick a vehicle marked with trips."}
              </div>
            )}
            <ul className="offers">
              {myTrips.map((t) => (
                <TripOffer
                  key={t.id}
                  trip={t}
                  vehicle={vehicle}
                  names={names}
                  shipById={shipById}
                  locations={locations}
                  geo={geo}
                  open={openTrip === t.id}
                  onToggle={() => setOpenTrip(openTrip === t.id ? null : t.id)}
                  busy={busy === t.id}
                  locked={!!busy}
                  onAccept={() => accept(t)}
                  onReject={(r) => reject(t, r)}
                  onAct={(kind) => act(t, kind)}
                />
              ))}
            </ul>
          </>
        )}
      </main>
    </div>
  );
}

function TripOffer({ trip, vehicle, names, shipById, locations, geo, open, onToggle, busy, locked, onAccept, onReject, onAct }: {
  trip: Trip; vehicle?: Vehicle; names: Record<string, string>; shipById: Record<string, Shipment>;
  locations: Location[]; geo: PlanGeoJSON | null; open: boolean; onToggle: () => void;
  busy: boolean; locked: boolean; onAccept: () => void; onReject: (reason: string) => void;
  onAct: (kind: "start" | "deliver" | "cancel") => void;
}) {
  const cancelLeft = useSecondsLeft(trip.status === "accepted" && trip.cancel_until ? Date.parse(trip.cancel_until) : null);
  const [rejecting, setRejecting] = useState(false);
  const [reason, setReason] = useState("");

  const qty = (sid: string) => trip.price_shares[sid]?.quantity_qtl ?? shipById[sid]?.quantity_qtl ?? 0;
  let onBoard = 0;
  let peak = 0;
  for (const s of trip.stops) {
    onBoard += s.action === "pickup" ? s.quantity_qtl : -s.quantity_qtl; // multi-drop loads leave in parts
    peak = Math.max(peak, Math.round(onBoard * 10) / 10);
  }
  const shares = Object.values(trip.price_shares).reduce((a, s) => a + s.share_rs, 0);
  // The driver always gets the full trip cost: what capped shippers can't cover comes from the platform fee.
  const paid = trip.money?.driver_gets_rs ?? shares;
  const uncovered = trip.money?.trip_uncovered_rs ?? trip.cost_rs - Math.round(shares);
  const route = trip.stops.map((s) => shortName(names[s.location_id], s.location_id));
  const compact = route.filter((r, i) => r !== route[i - 1]);
  const hasReturn = trip.shipment_ids.some((id) => shipById[id]?.kind === "return_load");
  const last = trip.stops[trip.stops.length - 1];

  return (
    <li className={`offer card ${trip.status}`}>
      <div className="trip-head">
        <span className={`chip ${trip.status}`}>{trip.status}</span>
        {hasReturn && <span className="chip ret">return load</span>}
        <span className="muted small-inline">Trip {trip.id}</span>
      </div>

      <div className="offer-route">{compact.join(" → ")}</div>

      <div className="offer-pay">
        <div>
          <div className="metric-label">आपकी कमाई · You earn</div>
          <div className="offer-rs">{rs(paid)}</div>
        </div>
        <div className="offer-times muted">
          {fmtTime(trip.stops[0]?.eta_min)} – {fmtTime(last?.eta_min)}
        </div>
      </div>
      {uncovered > 0 && (
        <p className="muted small">
          Shippers&apos; shares cover {rs(shares)} (nobody pays more than their solo trip); the platform adds{" "}
          {rs(uncovered)} so you get the full trip cost.
        </p>
      )}

      <div className="offer-stats">
        <Stat label="Total" value={km(trip.km)} />
        <Stat label="Empty" value={km(trip.empty_km)} />
        <Stat label="Max load" value={`${peak} / ${vehicle?.capacity_qtl ?? "?"} qtl`} />
        <Stat label="Loads" value={String(trip.shipment_ids.length)} />
      </div>

      <button className="link" onClick={onToggle} aria-expanded={open}>
        {open ? "Hide stops ▴" : "Stops and map ▾"}
      </button>
      {open && <TripDetail trip={trip} names={names} shipById={shipById} locations={locations} geo={geo} qty={qty} />}

      {trip.status === "proposed" && !rejecting && (
        <div className="decide">
          <button className="big accept" onClick={onAccept} disabled={locked}>
            {busy ? "Saving…" : "✓ स्वीकार · Accept"}
          </button>
          <button className="big reject" onClick={() => setRejecting(true)} disabled={locked}>
            ✕ मना · Reject
          </button>
        </div>
      )}
      {trip.status === "proposed" && rejecting && (
        <div className="reject-box">
          <p className="small"><b>Reject this trip?</b> Your vehicle comes off today&apos;s plan and these loads go to other vehicles.</p>
          <div className="reasons" role="radiogroup" aria-label="Reason (optional)">
            {REASONS.map((r) => (
              <button key={r} role="radio" aria-checked={reason === r} className={reason === r ? "on" : ""}
                onClick={() => setReason(reason === r ? "" : r)} disabled={locked}>
                {r}
              </button>
            ))}
          </div>
          <small className="muted">Reason is optional.</small>
          <div className="decide">
            <button className="big reject" onClick={() => onReject(reason)} disabled={locked}>
              {busy ? "Re-planning other loads…" : "Yes, reject"}
            </button>
            <button className="big plain" onClick={() => { setRejecting(false); setReason(""); }} disabled={locked}>
              Keep trip
            </button>
          </div>
        </div>
      )}
      {trip.status === "accepted" && (
        <>
          <p className="accepted-note">✓ You accepted this trip. It won&apos;t change unless you agree.</p>
          <div className="decide">
            <button className="big accept" onClick={() => onAct("start")} disabled={locked}>
              {busy ? "…" : "▶ यात्रा शुरू करें · Start ride"}
            </button>
            {cancelLeft != null && cancelLeft > 0 && (
              <button className="big plain cancel-window" onClick={() => onAct("cancel")} disabled={locked}>
                रद्द करें ({leftLabel(cancelLeft)})
              </button>
            )}
          </div>
        </>
      )}
      {trip.status === "started" && (
        <div className="decide">
          <button className="big accept" onClick={() => onAct("deliver")} disabled={locked}>
            {busy ? "…" : "✓ माल पहुँचा दिया · Delivered"}
          </button>
        </div>
      )}
      {trip.status === "delivered" && <p className="accepted-note">✓ पहुँच गया · Delivered</p>}
    </li>
  );
}

function TripDetail({ trip, names, shipById, locations, geo, qty }: {
  trip: Trip; names: Record<string, string>; shipById: Record<string, Shipment>;
  locations: Location[]; geo: PlanGeoJSON | null; qty: (sid: string) => number;
}) {
  // Only this trip's legs and the places they touch (home, stops), so the small map fits the trip.
  const tripGeo = useMemo<PlanGeoJSON | null>(() => {
    if (!geo) return null;
    const features = geo.features.filter(
      (f) => f.geometry.type === "LineString" && (f.properties as LegProps).trip_id === trip.id,
    );
    return { ...geo, features };
  }, [geo, trip.id]);
  const tripLocs = useMemo(() => {
    const ids = new Set<string>(trip.stops.map((s) => s.location_id));
    tripGeo?.features.forEach((f) => {
      const p = f.properties as LegProps;
      ids.add(p.from_id);
      ids.add(p.to_id);
    });
    return locations.filter((l) => ids.has(l.id));
  }, [tripGeo, trip.stops, locations]);

  return (
    <div className="detail">
      <ol className="stops">
        {trip.stops.map((s, i) => {
          const sh = shipById[s.shipment_id];
          return (
            <li key={i} className={s.action}>
              <span className="stop-time">{fmtTime(s.eta_min)}</span>
              <span className="stop-act">{s.action === "pickup" ? "↑ Load" : "↓ Unload"}</span>
              <span className="stop-place">{shortName(names[s.location_id], s.location_id)}</span>
              <span className="stop-what muted">
                {sh?.load_type === "livestock" && s.action === "pickup"
                  ? `${sh.heads} ${sh.commodity}`
                  : `${s.quantity_qtl ?? qty(s.shipment_id)} qtl ${sh?.commodity?.replace("_", " ") ?? ""}`}
                {sh?.kind === "return_load" && " · return load"}
                {(sh?.destinations.length ?? 0) > 1 && " · multi-drop"}
                {sh?.perishable && " · perishable"}
              </span>
            </li>
          );
        })}
      </ol>
      <div className="mini-map">
        <TripMap locations={tripLocs} geojson={tripGeo} selectedTrip={null} onSelectTrip={() => {}} />
      </div>
      <p className="muted small">Starts and ends at your home village. Straight lines, not roads.</p>
    </div>
  );
}

function Stat({ label, value }: { label: string; value: string }) {
  return (
    <div className="stat">
      <div className="metric-label">{label}</div>
      <div className="stat-value">{value}</div>
    </div>
  );
}
