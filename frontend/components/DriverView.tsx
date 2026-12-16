"use client";
// Driver screen – three ways to find work (SCOPE_V2 §1):
//   D1 "कहीं जा रहे हैं"  going somewhere: loads on the way (POST /driver/route-loads)
//   D2 "लोड खोजें"        find loads near me, best ₹/km first (GET /driver/nearby-loads)
//   D3 "जगह खाली है"      already loaded, space left: like D1 with used capacity
//   MAP "नक्शे पर लोड"    every open request on the map (GET /requests/open?bbox): village only, no names
//   MY  "मेरी ट्रिप"      the driver's accepted trip: Start ride, Next stop reached, Delivered, Cancel (15-min window),
//                        demo tracking (no GPS); a banner when a farmer cancels a booked load
// Accept creates a proposed trip and accepts it through POST /trips/{id}/accept (RULES rule 2);
// Reject hides the card and is logged, with no penalty. No login yet: pick a seeded driver.
import dynamic from "next/dynamic";
import { useCallback, useEffect, useMemo, useState } from "react";
import TopBar from "./TopBar";
import type { DriverLeg, DriverMark } from "./DriverMap";
import {
  ackNotice, addLoadToTrip, arriveNextStop, cancelTrip, deliverTrip, DEMO_LABEL, fmtTime, getDriverTrips, getLocations, getOpenRequests,
  getMoreLoads, getShipments, getTripPosition, getUsers, getVehicles, km, nearbyLoads, offerAndAccept, rejectLoad, routeLoads, rs,
  shortName, startTrip,
  type DriverNotice, type Location, type MoreLoads, type MyTrip, type NearbyLoad, type OpenRequest, type RouteLoadsResult, type Stop,
  type TripPosition, type User, type Vehicle,
} from "@/lib/api";
import { leftLabel, useSecondsLeft } from "@/lib/countdown";
import SpeedSwitch from "./SpeedSwitch";
import SpeakButton from "./SpeakButton";
import { driverLoadText } from "@/lib/speech";

const DriverMap = dynamic(() => import("./DriverMap"), {
  ssr: false,
  loading: () => <div className="map map-loading">Loading map…</div>,
});

type Tab = "D1" | "D2" | "D3" | "MAP" | "MY";
type Lang = "hi" | "en";

const T: Record<string, [string, string]> = {
  D1: ["कहीं जा रहे हैं", "Going somewhere"],
  D2: ["लोड खोजें", "Find loads"],
  D3: ["जगह खाली है", "I have space"],
  MAP: ["नक्शे पर लोड", "Loads map"],
  MY: ["मेरी ट्रिप", "My trip"],
  noTrip: ["आज कोई पक्की ट्रिप नहीं – लोड स्वीकार करें", "No confirmed trip today – accept a load first"],
  start: ["यात्रा शुरू करें", "Start ride"],
  arrive: ["अगले पड़ाव पर पहुँचा", "Next stop reached"],
  deliver: ["माल पहुँचा दिया", "Delivered"],
  cancelTrip: ["रद्द करें", "Cancel"],
  next: ["अगला पड़ाव", "Next stop"],
  delivered: ["ट्रिप पूरी", "Trip complete"],
  ok: ["ठीक है", "OK"],
  more: ["रास्ते में और लोड", "More loads on the way"],
  freeNow: ["अभी खाली जगह", "Free space now"],
  onBoard: ["लदा है", "on board"],
  of: ["में से", "of"],
  noMore: ["अभी बचे रास्ते पर कोई लोड नहीं", "No load fits the rest of the route right now"],
  addLoad: ["इस ट्रिप में जोड़ें", "Add to this trip"],
  adding: ["जोड़ रहे हैं…", "Adding…"],
  extraKm: ["अतिरिक्त दूरी", "Extra distance"],
  notStarted: ["यात्रा शुरू नहीं हुई", "Ride not started"],
  added: ["लोड ट्रिप में जुड़ गया – पहले वाले पड़ाव और दाम वही", "Load added – earlier stops and prices unchanged"],
  deadline: ["कब तक पहुँचाना है", "Deliver by"],
  tapHint: ["नक्शे पर किसी लोड को टैप करें", "Tap a load on the map"],
  open: ["खुले लोड इस नक्शे में", "open loads in view"],
  noFit: ["आपकी गाड़ी में नहीं आएगा", "Doesn't fit your vehicle"],
  village: ["सिर्फ़ गाँव दिखाया गया है – नाम और फ़ोन ट्रिप पक्की होने के बाद", "Village only – name and phone after the trip is confirmed"],
  driver: ["ड्राइवर", "Driver"],
  day: ["दिन", "Day"],
  from: ["कहाँ से", "From"],
  to: ["कहाँ जाना है", "Destination"],
  toHint: ["खोजें या नक्शे पर टैप करें", "Search or tap a place on the map"],
  depart: ["निकलने का समय", "Departure"],
  used: ["गाड़ी में पहले से (क्विंटल)", "Already on board (qtl)"],
  radius: ["कितनी दूर तक (km)", "Search radius (km)"],
  find: ["लोड दिखाएँ", "Show loads"],
  earn: ["आप कमाएँगे", "You earn"],
  price: ["किसान/व्यापारी देगा", "Shipper pays"],
  detour: ["अतिरिक्त दूरी", "Detour"],
  away: ["आपसे दूरी", "From you"],
  qty: ["वज़न", "Load"],
  rating: ["रेटिंग", "Rating"],
  noRating: ["अभी कोई रेटिंग नहीं", "No rating yet"],
  accept: ["स्वीकार करें", "Accept"],
  acceptAll: ["सभी स्वीकार करें", "Accept all"],
  onTrip: ["आपकी ट्रिप पर", "On your trip"],
  newLoads: ["नए लोड", "new loads"],
  reject: ["मना करें", "Reject"],
  none: ["इस रास्ते पर कोई लोड नहीं मिला", "No loads on this route"],
  noneNear: ["पास में कोई लोड नहीं", "No loads nearby"],
  total: ["इस यात्रा पर कुल कमाई", "Total on this trip"],
  extraCost: ["लोड का अतिरिक्त खर्च", "Extra cost of the loads"],
  perKm: ["₹/km", "₹/km"],
  accepted: ["ट्रिप पक्की हो गई", "Trip confirmed"],
  rejected: ["लोड हटा दिया (कोई जुर्माना नहीं)", "Load hidden (no penalty)"],
  lang: ["English", "हिंदी"],
};

const toMin = (hhmm: string) => {
  const [h, m] = hhmm.split(":").map(Number);
  return h * 60 + (m || 0);
};

/** Legs between consecutive points, loaded when something is on board (multi-drop loads leave in parts). */
function legsFor(points: [number, number][], stops: Stop[]): DriverLeg[] {
  const legs: DriverLeg[] = [];
  let onBoard = 0;
  for (let i = 0; i + 1 < points.length; i++) {
    legs.push({ from: points[i], to: points[i + 1], loaded: onBoard > 0.01 });
    const s = stops[i];
    if (s) onBoard += s.action === "pickup" ? s.quantity_qtl : -s.quantity_qtl;
  }
  return legs;
}

export default function DriverView() {
  const [lang, setLang] = useState<Lang>("hi");
  const t = (k: string) => T[k]?.[lang === "hi" ? 0 : 1] ?? k;
  const [locations, setLocations] = useState<Location[]>([]);
  const [vehicles, setVehicles] = useState<Vehicle[]>([]);
  const [drivers, setDrivers] = useState<User[]>([]);
  const [days, setDays] = useState<string[]>([]);
  const [day, setDay] = useState("");
  const [driverId, setDriverId] = useState("");
  const [tab, setTab] = useState<Tab>("D1");
  const [fromId, setFromId] = useState("");
  const [toId, setToId] = useState("mandi-muhana");
  const [toText, setToText] = useState("");
  const [depart, setDepart] = useState("07:00");
  const [used, setUsed] = useState(10);
  const [radius, setRadius] = useState(25);
  const [route, setRoute] = useState<RouteLoadsResult | null>(null);
  const [nearby, setNearby] = useState<NearbyLoad[] | null>(null);
  const [requests, setRequests] = useState<OpenRequest[] | null>(null);
  const [bbox, setBbox] = useState("");
  const [myTrips, setMyTrips] = useState<MyTrip[]>([]);
  const [notices, setNotices] = useState<DriverNotice[]>([]);
  const [seen, setSeen] = useState<Set<string>>(new Set());   // banners the driver closed
  const [myPos, setMyPos] = useState<TripPosition | null>(null);
  const [focus, setFocus] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  useEffect(() => {
    Promise.all([getLocations(), getVehicles(), getUsers("driver"), getShipments()])
      .then(([locs, vehs, drv, ships]) => {
        setLocations(locs);
        setVehicles(vehs);
        const withVehicle = drv.filter((d) => vehs.some((v) => v.driver_id === d.id));
        setDrivers(withVehicle);
        const ds = [...new Set(ships.map((s) => s.day))].sort();
        setDays(ds);
        setDay((d) => d || ds[0] || "");
        // open on veh022 (3 loads on its way to Muhana on 1 Dec: shows Accept all), else the first driver
        const demo = vehs.find((v) => v.id === "veh022");
        setDriverId(demo?.driver_id ?? withVehicle[0]?.id ?? "");
      })
      .catch((e: Error) => setError(e.message));
  }, []);

  const byId = useMemo(() => Object.fromEntries(locations.map((l) => [l.id, l])), [locations]);
  const name = useCallback((id: string) => shortName(byId[id]?.name, id), [byId]);
  const vehicle = vehicles.find((v) => v.driver_id === driverId);
  const pt = useCallback((id: string): [number, number] => [byId[id]?.lat ?? 0, byId[id]?.lon ?? 0], [byId]);

  useEffect(() => {
    // the demo truck starts on the Chomu -> Muhana corridor (cc099 stands in for Chomu); others at home
    if (vehicle) setFromId(vehicle.id === "veh021" ? "cc099" : vehicle.home_id);
    if (vehicle?.available_from_min != null) setDepart(fmtTime(vehicle.available_from_min));
  }, [vehicle]);
  useEffect(() => setToText(toId && byId[toId] ? name(toId) : ""), [toId, byId, name]);

  const search = useCallback(async () => {
    if (!vehicle || !day || tab === "MY") return;   // my trip refreshes on its own
    setBusy("search");
    setError(null);
    if (tab !== "MAP") setFocus(null);   // on the map a pan / refit refetches: keep the tapped card
    try {
      if (tab === "MAP") {
        setRoute(null);
        setNearby(null);
        setRequests((await getOpenRequests(day, vehicle.id, bbox || undefined)).requests);
      } else if (tab === "D2") {
        setRoute(null);
        setNearby(await nearbyLoads(vehicle.id, day, radius));
      } else {
        setNearby(null);
        setRoute(await routeLoads({
          day, vehicle_id: vehicle.id, from_id: fromId, to_id: toId, depart_min: toMin(depart),
          used_capacity_qtl: tab === "D3" ? used : 0,
        }));
      }
    } catch (e) {
      setRoute(null);
      setNearby(null);
      setError((e as Error).message);
    } finally {
      setBusy(null);
    }
  }, [vehicle, day, tab, radius, fromId, toId, depart, used, bbox]);

  useEffect(() => {
    if (vehicle && day && fromId && locations.length) search();
    // re-run when the driver, day or tab changes; form fields run on "Show loads"
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [vehicle?.id, day, tab, fromId, locations.length]);
  useEffect(() => {
    if (tab === "MAP" && vehicle && day && bbox) search();
    // the map was panned or zoomed: fetch the requests in view
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [bbox]);

  const myTrip = myTrips.find((x) => x.status !== "delivered") ?? myTrips[0];
  // my trips + notices (banner) every 3 s; position of my trip while it is on screen
  useEffect(() => {
    if (!vehicle || !day) return;
    let stop = false;
    const tick = async () => {
      try {
        const out = await getDriverTrips(vehicle.id, day);
        if (stop) return;
        setMyTrips(out.trips);
        setNotices(out.notices);
        const cur = out.trips.find((x) => x.status !== "delivered") ?? out.trips[0];
        if (cur && tab === "MY") {
          const p = await getTripPosition(cur.id, driverId);
          if (!stop) setMyPos(p);
        } else setMyPos(null);
      } catch {
        /* keep the last view; the next tick tries again */
      }
    };
    tick();
    const id = setInterval(tick, 3000);
    return () => { stop = true; clearInterval(id); };
  }, [vehicle, day, tab, driverId]);

  const tripAct = async (kind: "start" | "arrive" | "deliver" | "cancel") => {
    if (!vehicle || !myTrip) return;
    setBusy(kind);
    setError(null);
    try {
      if (kind === "arrive") setMyPos(await arriveNextStop(myTrip.id, vehicle.id));
      else await { start: startTrip, deliver: deliverTrip, cancel: cancelTrip }[kind](myTrip.id, vehicle.id);
      const out = await getDriverTrips(vehicle.id, day);
      setMyTrips(out.trips);
      if (kind === "cancel") setNotice(lang === "hi" ? "ट्रिप रद्द – ये लोड अब आपको नहीं दिखेंगे" : "Trip cancelled – these loads are hidden for you");
      const cur = out.trips.find((x) => x.status !== "delivered") ?? out.trips[0];
      if (cur && kind !== "arrive") setMyPos(await getTripPosition(cur.id, driverId));
      if (!cur) setMyPos(null);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(null);
    }
  };

  /** One offer for all given loads -> ONE proposed trip -> accept. Loads already on the accepted trip ride along. */
  const accept = async (sids: string[]) => {
    if (!vehicle || !sids.length) return;
    setBusy(sids.length > 1 ? "all" : sids[0]);
    setError(null);
    try {
      const n = nearby?.find((x) => x.shipment_id === sids[0]);
      const q = requests?.find((x) => x.shipment_id === sids[0]);
      const lastDrop = n ? n.destinations[n.destinations.length - 1] : q?.destinations[q.destinations.length - 1].id;
      const body = n || q
        ? { day, vehicle_id: vehicle.id, from_id: vehicle.home_id, to_id: lastDrop ?? toId,
            depart_min: toMin(depart), shipment_ids: sids }
        : { day, vehicle_id: vehicle.id, from_id: fromId, to_id: toId, depart_min: toMin(depart),
            used_capacity_qtl: tab === "D3" ? used : 0, shipment_ids: sids };
      const trip = await offerAndAccept(body);
      setNotice(`${t("accepted")}: ${trip.id} · ${trip.shipment_ids.length} ${lang === "hi" ? "लोड" : "loads"} · ${t("earn")} ${rs(trip.earnings_rs)}`);
      await search();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(null);
    }
  };

  const reject = async (sid: string) => {
    if (!vehicle) return;
    setBusy(sid);
    setError(null);
    try {
      await rejectLoad(sid, vehicle.id);
      setRoute((r) => (r ? { ...r, loads: r.loads.filter((l) => l.shipment_id !== sid) } : r));
      setNearby((n) => (n ? n.filter((l) => l.shipment_id !== sid) : n));
      setRequests((n) => (n ? n.filter((l) => l.shipment_id !== sid) : n));
      setNotice(t("rejected"));
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(null);
    }
  };

  // ----- map content -----
  const { legs, marks } = useMemo(() => {
    const legs: DriverLeg[] = [];
    const marks: DriverMark[] = [];
    const q = tab === "MAP" ? requests?.find((x) => x.shipment_id === focus) : undefined;
    if (tab === "MY") {
      if (myPos && myTrip && myPos.path.length === myTrip.stops.length + 2) {   // start -> stops -> end (same version)
        legs.push(...legsFor(myPos.path, myTrip.stops));
        marks.push({ at: myPos.path[0], kind: "start", label: name(myTrip.from_id ?? vehicle?.home_id ?? "") });
        myTrip.stops.forEach((s, i) => marks.push({ at: myPos.path[i + 1], kind: s.action, label: `${s.action === "pickup" ? "↑" : "↓"} ${name(s.location_id)}` }));
        marks.push({ at: myPos.path[myPos.path.length - 1], kind: "end", label: name(myTrip.to_id ?? vehicle?.home_id ?? "") });
      }
    } else if (q && vehicle) {   // the tapped request: from home (dashed) to the pickup, then loaded to the drop(s)
      marks.push({ at: pt(vehicle.home_id), kind: "start", label: name(vehicle.home_id) });
      let prev = q.pickup.id;
      legs.push({ from: pt(vehicle.home_id), to: pt(prev), loaded: false });
      for (const d of q.destinations) {
        legs.push({ from: pt(prev), to: pt(d.id), loaded: true });
        prev = d.id;
      }
      q.destinations.forEach((d) => marks.push({ at: pt(d.id), kind: "drop", label: `↓ ${name(d.id)}` }));
    } else if (tab === "MAP") {
      // nothing tapped yet: only the markers
    } else if (route && tab !== "D2") {
      legs.push(...legsFor(route.polyline, route.stops));
      if (tab === "D3" && legs.length) legs.forEach((g) => (g.loaded = true)); // already carrying something
      marks.push({ at: pt(route.from_id), kind: "start", label: name(route.from_id) });
      route.stops.forEach((s) => marks.push({ at: pt(s.location_id), kind: s.action, label: `${s.action === "pickup" ? "↑" : "↓"} ${name(s.location_id)} ${fmtTime(s.eta_min)}` }));
      marks.push({ at: pt(route.to_id), kind: "end", label: name(route.to_id) });
    } else if (nearby && vehicle) {
      const n = nearby.find((x) => x.shipment_id === focus) ?? nearby[0];
      marks.push({ at: pt(vehicle.home_id), kind: "start", label: name(vehicle.home_id) });
      if (n) {
        legs.push({ from: pt(vehicle.home_id), to: pt(n.pickup_id), loaded: false });
        let prev = n.pickup_id;
        for (const d of n.destinations) {
          legs.push({ from: pt(prev), to: pt(d), loaded: true });
          prev = d;
        }
        marks.push({ at: pt(n.pickup_id), kind: "pickup", label: `↑ ${name(n.pickup_id)}` });
        n.destinations.forEach((d) => marks.push({ at: pt(d), kind: "drop", label: `↓ ${name(d)}` }));
      }
    }
    return { legs, marks };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [route, nearby, requests, focus, tab, vehicle, pt, name, myTrip?.id, myTrip?.stops.length, myPos?.path.length]);

  const stars = (avg?: number | null, n?: number) =>
    avg ? `★ ${avg.toFixed(1)} (${n ?? 0})` : t("noRating");

  return (
    <div className="page">
      <TopBar sub="ड्राइवर · Driver – loads on your way" />
      <div className="banner">
        <span>{DEMO_LABEL}: loads, drivers and ratings are synthetic. Places: Real (PMGSY). Straight lines, not roads.</span>
      </div>
      <div className="layout">
        <div className="map-wrap">
          <DriverMap
            locations={locations}
            legs={legs}
            marks={marks}
            onPick={tab === "D2" || tab === "MAP" ? undefined : (id) => setToId(id)}
            requests={tab === "MAP" ? requests ?? [] : undefined}
            selected={focus}
            onRequest={(id) => setFocus(id)}
            onBounds={tab === "MAP" ? setBbox : undefined}
            truck={tab === "MY" && myPos ? { at: [myPos.lat, myPos.lon],
              label: myPos.status === "accepted" ? `${t("notStarted")}` : `🚚 ${vehicle?.id ?? ""}` } : null}
          />
          {tab === "MY" && myPos && <SpeedSwitch pos={myPos} userId={driverId} onChange={setMyPos} />}
          <div className="legend">
            <span><i className="sw loaded" /> {lang === "hi" ? "माल के साथ" : "Loaded"}</span>
            <span><i className="sw empty" /> {lang === "hi" ? "खाली" : "Empty"}</span>
            {tab === "MAP" && <span className="req-legend">🌾 {lang === "hi" ? "उपज" : "Produce"} · 📦 {lang === "hi" ? "सामान" : "Goods"} · 🐄 {lang === "hi" ? "पशु" : "Livestock"}</span>}
          </div>
        </div>

        <aside className="panel">
          <div className="dv-head">
            <label className="field">
              <span>{t("driver")}</span>
              <select value={driverId} onChange={(e) => setDriverId(e.target.value)}>
                {drivers.map((d) => {
                  const v = vehicles.find((x) => x.driver_id === d.id);
                  return <option key={d.id} value={d.id}>{d.name} · {v?.id} {v?.type} {v?.capacity_qtl} qtl</option>;
                })}
              </select>
            </label>
            <button className="secondary" onClick={() => setLang(lang === "hi" ? "en" : "hi")}>{t("lang")}</button>
          </div>

          {notices.filter((n) => !seen.has(n.id)).map((n) => (
            <div key={n.id} className="banner-warn" role="alert">
              <span>⚠ {n.text} · {n.shipment_ids.join(", ")}</span>
              <button className="secondary" onClick={() => {
                setSeen((x) => new Set(x).add(n.id));
                if (vehicle) ackNotice(n.id, vehicle.id).catch(() => undefined);   // saved: no banner after reload
              }}>{t("ok")}</button>
            </div>
          ))}

          <div className="seg dv-tabs" role="tablist">
            {(["D1", "D2", "D3", "MAP", "MY"] as Tab[]).map((k) => (
              <button key={k} role="tab" aria-selected={tab === k} className={tab === k ? "on" : ""} onClick={() => { setTab(k); setFocus(null); }}>
                {t(k)}{k === "MY" && myTrips.some((x) => x.status !== "delivered") ? " ●" : ""}
              </button>
            ))}
          </div>

          <div className="card controls">
            <label className="field">
              <span>{t("day")}</span>
              <select value={day} onChange={(e) => setDay(e.target.value)}>
                {days.map((d) => <option key={d} value={d}>{d}</option>)}
              </select>
            </label>
            {tab === "MAP" || tab === "MY" ? null : tab === "D2" ? (
              <label className="field">
                <span>{t("radius")}</span>
                <input type="number" min={5} max={100} value={radius} onChange={(e) => setRadius(Number(e.target.value))} />
              </label>
            ) : (
              <>
                <label className="field">
                  <span>{t("from")}</span>
                  <select value={fromId} onChange={(e) => setFromId(e.target.value)}>
                    {vehicle && <option value={vehicle.home_id}>{name(vehicle.home_id)} (home)</option>}
                    <option value="cc099">{name("cc099")} (Chomu)</option>
                  </select>
                </label>
                <label className="field">
                  <span>{t("to")} <small className="muted">· {t("toHint")}</small></span>
                  <input
                    list="dv-places"
                    value={toText}
                    onChange={(e) => {
                      setToText(e.target.value);
                      const hit = locations.find((l) => name(l.id) === e.target.value);
                      if (hit) setToId(hit.id);
                    }}
                  />
                  <datalist id="dv-places">
                    {locations.filter((l) => l.type === "mandi").map((l) => <option key={l.id} value={name(l.id)} />)}
                  </datalist>
                </label>
                <label className="field">
                  <span>{t("depart")}</span>
                  <input type="time" value={depart} onChange={(e) => setDepart(e.target.value)} />
                </label>
                {tab === "D3" && (
                  <label className="field">
                    <span>{t("used")} {vehicle && <small className="muted">/ {vehicle.capacity_qtl}</small>}</span>
                    <input type="number" min={1} max={(vehicle?.capacity_qtl ?? 40) - 1} value={used}
                      onChange={(e) => setUsed(Number(e.target.value))} />
                  </label>
                )}
              </>
            )}
            {tab !== "MY" && (
              <button className="primary" onClick={search} disabled={busy !== null || !vehicle}>
                {busy === "search" ? "…" : t("find")}
              </button>
            )}
          </div>

          {error && <p className="error" role="alert">{error}</p>}
          {notice && <p className="notice ok" role="status">{notice}</p>}

          {route && (tab === "D1" || tab === "D3") && (
            <>
              <div className="dv-sum card">
                <div><span className="metric-label">{t("total")}</span><b className="offer-rs">{rs(route.earnings_rs)}</b></div>
                <div className="muted small">
                  {name(route.from_id)} → {name(route.to_id)} · {km(route.km)} ({km(route.direct_km)} + {km(route.extra_km)}) ·{" "}
                  {t("extraCost")} {rs(route.extra_cost_rs)} · {t("detour")} ≤ {route.max_detour_km} km
                  {tab === "D3" && <> · {route.free_capacity_qtl} qtl free</>}
                </div>
              </div>
              {route.loads.length === 0 && <p className="empty-state">{t("none")}</p>}
              {route.loads.filter((l) => !l.accepted).length > 1 && (
                <button className="big accept dv-all" disabled={busy !== null}
                  onClick={() => accept(route.loads.filter((l) => !l.accepted).map((l) => l.shipment_id))}>
                  {busy === "all" ? "…" : `✓ ${t("acceptAll")} (${route.loads.filter((l) => !l.accepted).length} ${t("newLoads")} · ${rs(route.loads.filter((l) => !l.accepted).reduce((a, l) => a + l.base_rs, 0))})`}
                </button>
              )}
              <ul className="offers">
                {route.loads.map((l) => (
                  <LoadCard key={l.shipment_id} t={t} busy={busy === l.shipment_id} disabled={busy !== null}
                    done={l.accepted}
                    route={`${name(l.pickup_id)} → ${l.destinations.map(name).join(" + ")}`}
                    what={`${l.quantity_qtl} qtl ${l.commodity}${l.load_type === "livestock" ? " (livestock)" : ""}`}
                    distLabel={t("detour")} dist={km(l.detour_km)} earn={l.base_rs} price={l.price_rs}
                    rating={stars(l.shipper_rating_avg, l.shipper_rating_count)}
                    speech={driverLoadText({ qtl: l.quantity_qtl, commodity: l.commodity, from: name(l.pickup_id),
                      to: l.destinations.map(name), deadlineMin: l.deadline_min, earnRs: l.base_rs })}
                    onAccept={() => accept([l.shipment_id])} onReject={() => reject(l.shipment_id)} />
                ))}
              </ul>
            </>
          )}

          {tab === "MY" && (myTrip ? (
            <MyTripPanel t={t} trip={myTrip} pos={myPos} name={name} busy={busy} onAct={tripAct}
              onAdded={async () => {
                if (!vehicle) return;
                const [out, p] = await Promise.all([getDriverTrips(vehicle.id, day), getTripPosition(myTrip.id, driverId)]);
                setMyTrips(out.trips);   // trip and position together: the map pairs stops with path points
                setMyPos(p);
                setNotice(t("added"));
              }} />
          ) : <p className="empty-state">{t("noTrip")}</p>)}

          {requests && tab === "MAP" && (() => {
            const q = requests.find((x) => x.shipment_id === focus);
            return (
              <>
                <p className="muted small">{requests.length} {t("open")} · {t("tapHint")}</p>
                {q && (
                  <ul className="offers">
                    <LoadCard t={t} busy={busy === q.shipment_id} disabled={busy !== null || !q.fits} selected
                      route={`${name(q.pickup.id)} → ${q.destinations.map((d) => name(d.id)).join(" + ")}`}
                      what={`${q.load_type === "livestock" && q.heads ? `${q.heads} ${q.commodity} (${q.quantity_qtl} qtl)` : `${q.quantity_qtl} qtl ${q.commodity}`}`}
                      distLabel={t("deadline")} dist={fmtTime(q.deadline_min)} earn={q.earnings_rs} price={q.price_rs}
                      extra={q.fits ? `${t("away")}: ${km(q.pickup_km ?? 0)}` : `⚠ ${t("noFit")}`}
                      note={t("village")}
                      speech={driverLoadText({ qtl: q.quantity_qtl, commodity: q.commodity, heads: q.load_type === "livestock" ? q.heads : null,
                        from: name(q.pickup.id), to: q.destinations.map((d) => name(d.id)), deadlineMin: q.deadline_min, earnRs: q.earnings_rs })}
                      onAccept={() => accept([q.shipment_id])} onReject={() => reject(q.shipment_id)} />
                  </ul>
                )}
              </>
            );
          })()}

          {nearby && tab === "D2" && (
            <>
              {nearby.length === 0 && <p className="empty-state">{t("noneNear")}</p>}
              <p className="muted small">{lang === "hi" ? "₹/km के हिसाब से, सबसे अच्छा ऊपर" : "Best ₹/km first"} ·{" "}
                {lang === "hi" ? "घर से" : "from home"} {vehicle && name(vehicle.home_id)}{" "}
                ({lang === "hi" ? "GPS नहीं, घर का पता" : "no GPS yet: home location"})</p>
              <ul className="offers">
                {nearby.map((l) => (
                  <LoadCard key={l.shipment_id} t={t} busy={busy === l.shipment_id} disabled={busy !== null}
                    selected={focus === l.shipment_id} onSelect={() => setFocus(l.shipment_id)}
                    route={`${name(l.pickup_id)} → ${l.destinations.map(name).join(" + ")}`}
                    what={`${l.quantity_qtl} qtl ${l.commodity} · ${fmtTime(l.ready_min)}–${fmtTime(l.deadline_min)}`}
                    distLabel={t("away")} dist={km(l.pickup_km)} earn={l.earnings_rs} price={l.price_rs}
                    extra={`${l.earnings_per_km_rs ?? "–"} ${t("perKm")} · ${km(l.trip_km)}`}
                    rating={stars(l.shipper_rating_avg, l.shipper_rating_count)}
                    speech={driverLoadText({ qtl: l.quantity_qtl, commodity: l.commodity, heads: l.load_type === "livestock" ? l.heads : null,
                      from: name(l.pickup_id), to: l.destinations.map(name), deadlineMin: l.deadline_min, earnRs: l.earnings_rs })}
                    onAccept={() => accept([l.shipment_id])} onReject={() => reject(l.shipment_id)} />
                ))}
              </ul>
            </>
          )}
        </aside>
      </div>
    </div>
  );
}

/** मेरी ट्रिप: status, stops (done / next), demo tracking, and the driver's buttons. */
function MyTripPanel({ t, trip, pos, name, busy, onAct, onAdded }: {
  t: (k: string) => string; trip: MyTrip; pos: TripPosition | null; name: (id: string) => string;
  busy: string | null; onAct: (kind: "start" | "arrive" | "deliver" | "cancel") => void; onAdded: () => Promise<void>;
}) {
  // live D3: loads on the remaining route, refreshed when the trip changes and every 15 s
  const [more, setMore] = useState<MoreLoads | null>(null);
  const [adding, setAdding] = useState<string | null>(null);
  const [addErr, setAddErr] = useState<string | null>(null);
  const done0 = pos?.stops_done ?? 0;
  useEffect(() => {
    if (trip.status !== "started") { setMore(null); return; }
    let stop = false;
    const load = () => getMoreLoads(trip.id, trip.vehicle_id).then((m) => { if (!stop) setMore(m); }).catch(() => undefined);
    load();
    const id = setInterval(load, 15000);
    return () => { stop = true; clearInterval(id); };
  }, [trip.id, trip.vehicle_id, trip.status, trip.stops.length, done0]);
  const add = async (sid: string) => {
    setAdding(sid);
    setAddErr(null);
    try {
      await addLoadToTrip(trip.id, trip.vehicle_id, sid);
      await onAdded();
      setMore(await getMoreLoads(trip.id, trip.vehicle_id));
    } catch (e) {
      setAddErr((e as Error).message);
    } finally {
      setAdding(null);
    }
  };
  const left = useSecondsLeft(trip.status === "accepted" && trip.cancel_until ? Date.parse(trip.cancel_until) : null);
  const done = pos?.stops_done ?? 0;
  const earn = trip.earnings_rs ?? trip.money?.driver_gets_rs;
  return (
    <div className="card mytrip">
      <div className="dv-head">
        <b>{t("MY")} · {trip.id}</b>
        <span className={`chip ${trip.status}`}>{trip.status}</span>
      </div>
      {earn != null && <div><span className="metric-label">{t("earn")}</span> <b className="offer-rs">{rs(earn)}</b></div>}
      <ol className="stop-list">
        {trip.stops.map((s, i) => (
          <li key={`${s.shipment_id}-${i}`} className={i < done ? "done" : i === done && trip.status === "started" ? "next" : ""}>
            {s.action === "pickup" ? "↑" : "↓"} {name(s.location_id)} · {s.quantity_qtl} qtl {fmtTime(s.eta_min)}
          </li>
        ))}
      </ol>
      {pos?.next_stop && trip.status === "started" && (
        <p>{t("next")}: <b>{name(pos.next_stop.location_id)}</b> – {pos.next_stop.km} km, ~{pos.next_stop.eta_min} min</p>
      )}
      {pos && <p className="small"><span className="track-label">{pos.label} · ×{pos.demo_speedup}</span></p>}
      <div className="decide">
        {trip.status === "accepted" && (
          <button className="big accept" onClick={() => onAct("start")} disabled={busy !== null}>
            {busy === "start" ? "…" : `▶ ${t("start")}`}
          </button>
        )}
        {trip.status === "started" && pos?.next_stop && (
          <button className="big accept" onClick={() => onAct("arrive")} disabled={busy !== null}>
            {busy === "arrive" ? "…" : `📍 ${t("arrive")}`}
          </button>
        )}
        {trip.status === "started" && (
          <button className="big accept" onClick={() => onAct("deliver")} disabled={busy !== null}>
            {busy === "deliver" ? "…" : `✓ ${t("deliver")}`}
          </button>
        )}
        {trip.status === "accepted" && left != null && left > 0 && (
          <button className="big plain cancel-window" onClick={() => onAct("cancel")} disabled={busy !== null}>
            {busy === "cancel" ? "…" : `${t("cancelTrip")} (${leftLabel(left)})`}
          </button>
        )}
      </div>
      {trip.status === "delivered" && <p className="accepted-note">✓ {t("delivered")}</p>}
      {trip.status === "started" && more && (
        <section className="live-d3">
          <h3>➕ {t("more")}</h3>
          <div className="free-space">
            <div className="free-bar"><i style={{ width: `${Math.min(100, (100 * more.on_board_qtl) / more.capacity_qtl)}%` }} /></div>
            <span>{t("freeNow")}: <b>{more.free_capacity_qtl} qtl</b> ({more.capacity_qtl} {t("of")} · {more.on_board_qtl} qtl {t("onBoard")})</span>
          </div>
          {addErr && <p className="error">{addErr}</p>}
          {more.loads.length === 0 && <p className="empty-state">{more.note ?? t("noMore")}</p>}
          {more.loads.slice(0, 5).map((x) => (
            <div key={x.shipment_id} className="card more-load">
              <div className="dv-head">
                <b>{name(x.pickup_id)} → {x.destinations.map(name).join(", ")}</b>
                <span className="small">{x.quantity_qtl} qtl {x.commodity}</span>
              </div>
              <div className="more-row">
                <span><span className="metric-label">{t("earn")}</span> <b className="offer-rs">{rs(x.earnings_rs)}</b></span>
                <span className="small">{t("extraKm")}: {x.extra_km} km · +{x.extra_min} min</span>
              </div>
              <button className="big accept" disabled={adding !== null} aria-busy={adding === x.shipment_id} onClick={() => add(x.shipment_id)}>
                {adding === x.shipment_id ? <><span className="spinner" aria-hidden />{t("adding")}</> : `✓ ${t("addLoad")}`}
              </button>
              <SpeakButton text={driverLoadText({ qtl: x.quantity_qtl, commodity: x.commodity, from: name(x.pickup_id),
                to: x.destinations.map(name), deadlineMin: x.deadline_min, earnRs: x.earnings_rs })} />
            </div>
          ))}
        </section>
      )}
    </div>
  );
}

function LoadCard(p: {
  t: (k: string) => string; route: string; what: string; distLabel: string; dist: string; earn: number | null;
  price: number | null; rating?: string; extra?: string; note?: string; speech?: string; busy: boolean; disabled: boolean; selected?: boolean; done?: boolean;
  onSelect?: () => void; onAccept: () => void; onReject: () => void;
}) {
  return (
    <li className={`offer card${p.selected ? " sel" : ""}`} onClick={p.onSelect}>
      <div className="offer-route">{p.route}</div>
      <div className="muted small">{p.what}</div>
      <div className="offer-pay">
        <div>
          <div className="metric-label">{p.t("earn")}</div>
          <div className="offer-rs">{rs(p.earn)}</div>
        </div>
        <div className="dv-facts small">
          <div>{p.distLabel}: <b>{p.dist}</b></div>
          <div>{p.t("price")}: {rs(p.price)}</div>
          {p.extra && <div>{p.extra}</div>}
          {p.rating && <div>{p.t("rating")}: {p.rating}</div>}
        </div>
      </div>
      {p.note && <p className="muted small">🔒 {p.note}</p>}
      {p.done ? (
        <p className="accepted-note">✓ {p.t("onTrip")}</p>
      ) : (
      <div className="decide">
        <button className="big accept" onClick={(e) => { e.stopPropagation(); p.onAccept(); }} disabled={p.disabled}>
          {p.busy ? "…" : `✓ ${p.t("accept")}`}
        </button>
        <button className="big reject" onClick={(e) => { e.stopPropagation(); p.onReject(); }} disabled={p.disabled}>
          ✕ {p.t("reject")}
        </button>
      </div>
      )}
      {p.speech && <SpeakButton text={p.speech} />}
    </li>
  );
}
