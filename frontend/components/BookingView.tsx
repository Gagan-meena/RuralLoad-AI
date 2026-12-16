"use client";
// Shipper booking (farmer / FPO / merchant / input dealer): one drop or several mandis with a quantity
// per drop, produce / goods / livestock. Get price -> POST /shipments + POST /orders/{id}/quote (planned
// into the day) -> matched trip on the map + "कीमत कैसे बनी" breakdown -> Confirm (RULES rule 3)
// -> "ड्राइवर ढूँढ रहे हैं…" (pulsing pickup, drivers asked, free Cancel; GET /orders/{id}/status every 3 s)
// -> "ड्राइवर मिल गया" with the driver's name, vehicle, rating and phone (shown only to this shipper).
import dynamic from "next/dynamic";
import { useEffect, useMemo, useRef, useState } from "react";
import TopBar from "./TopBar";
import type { DriverLeg, DriverMark } from "./DriverMap";
import {
  cancelOrder, confirmOrder, createOrder, DEMO_LABEL, fmtTime, getLocations, getOrderStatus, getSettings, getShipments,
  getTripPosition, getUsers, getVehicles, km, quoteOrder, rs, shortName,
  type LoadType, type Location, type OrderQuote, type OrderStatus, type PriceShare, type TripPosition, type User,
  type Vehicle,
} from "@/lib/api";
import { leftLabel, useSecondsLeft } from "@/lib/countdown";
import SpeedSwitch from "./SpeedSwitch";
import SpeakButton from "./SpeakButton";
import { driverFoundText, NO_VOICE, priceText, speak, whereText } from "@/lib/speech";

const BookMap = dynamic(() => import("./DriverMap"), {
  ssr: false,
  loading: () => <div className="map map-loading">Loading map…</div>,
});

const ROLES = ["farmer", "fpo", "merchant", "input_dealer"];
const ROLE_NAME: Record<string, string> = {
  farmer: "किसान · Farmer", fpo: "FPO", merchant: "व्यापारी · Merchant", input_dealer: "खाद-बीज विक्रेता · Input dealer",
};
const TYPE_NAME: Record<LoadType, string> = { produce: "उपज · Produce", goods: "सामान · Goods", livestock: "पशु · Livestock" };
const GOODS = ["fertilizer", "seed", "cattle_feed", "construction_material"];
const MAX_DROPS = 3;
const POLL_MS = 3000;
const VEHICLE_NAME: Record<string, string> = {
  tempo: "टेम्पो · Tempo", pickup: "पिकअप · Pickup", small_truck: "छोटा ट्रक · Small truck", tractor_trolley: "ट्रैक्टर-ट्रॉली · Tractor-trolley",
};

type Drop = { location_id: string; qty: string };
const toMin = (hhmm: string) => {
  const [h, m] = hhmm.split(":").map(Number);
  return h * 60 + (m || 0);
};

export default function BookingView() {
  const [locations, setLocations] = useState<Location[]>([]);
  const [vehicles, setVehicles] = useState<Vehicle[]>([]);
  const [users, setUsers] = useState<User[]>([]);
  const [crops, setCrops] = useState<string[]>([]);
  const [animals, setAnimals] = useState<string[]>([]);
  const [lotMax, setLotMax] = useState(30);
  const [days, setDays] = useState<string[]>([]);

  const [userId, setUserId] = useState("");
  const [day, setDay] = useState("");
  const [pickup, setPickup] = useState("");
  const [pickupText, setPickupText] = useState("");
  const [loadType, setLoadType] = useState<LoadType>("produce");
  const [commodity, setCommodity] = useState("onion");
  const [qty, setQty] = useState("10");
  const [heads, setHeads] = useState("5");
  const [drops, setDrops] = useState<Drop[]>([{ location_id: "mandi-muhana", qty: "" }]);
  const [ready, setReady] = useState("06:00");
  const [deadline, setDeadline] = useState("18:00");

  const [quote, setQuote] = useState<OrderQuote | null>(null);
  const [status, setStatus] = useState<OrderStatus | null>(null);
  const [cancelBy, setCancelBy] = useState<number | null>(null);   // end of the cancel window (ms), from the server
  const cancelLeft = useSecondsLeft(cancelBy);
  const [pos, setPos] = useState<TripPosition | null>(null);   // demo tracking (no GPS)
  const [showWhere, setShowWhere] = useState(false);
  const [whereNoVoice, setWhereNoVoice] = useState(false);
  const [autoSpeak, setAutoSpeak] = useState(true);   // "अपने-आप बोलें": read "driver found" once when it happens
  const spokenFor = useRef<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    Promise.all([getLocations(), getVehicles(), getUsers(), getSettings(), getShipments()])
      .then(([locs, vehs, us, st, ships]) => {
        setLocations(locs);
        setVehicles(vehs);
        const shippers = us.filter((u) => ROLES.includes(u.role));
        setUsers(shippers);
        setUserId((x) => x || shippers.find((u) => u.role === "farmer")?.id || "");
        setCrops(Object.keys(st.crop_yield_qtl_per_acre).filter((k) => !k.startsWith("_")));
        setAnimals(Object.keys(st.livestock_kg_per_head).filter((k) => k !== "assumption"));
        setLotMax(st.fpo_lot_max_qtl.value);
        const ds = [...new Set(ships.map((s) => s.day))].sort();
        setDays(ds);
        setDay((d) => d || ds[0] || "");
      })
      .catch((e: Error) => setError(e.message));
  }, []);

  const byId = useMemo(() => Object.fromEntries(locations.map((l) => [l.id, l])), [locations]);
  const name = (id: string) => shortName(byId[id]?.name, id);
  const user = users.find((u) => u.id === userId);
  const mandis = locations.filter((l) => l.type === "mandi" || (loadType === "livestock" && l.type === "veterinary"));
  const pickups = locations.filter((l) => ["village", "collection_centre", "warehouse", "cold_storage"].includes(l.type));

  // the shipper's own village as the default pickup
  useEffect(() => {
    if (user?.village_id && byId[user.village_id]) setPickup(user.village_id);
  }, [user, byId]);
  useEffect(() => setPickupText(pickup && byId[pickup] ? name(pickup) : ""),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [pickup, byId]);
  useEffect(() => {
    setCommodity(loadType === "produce" ? crops[3] ?? crops[0] ?? "onion" : loadType === "goods" ? GOODS[0] : animals[2] ?? "goat");
    if (loadType === "livestock") setDrops((d) => d.slice(0, 1));
  }, [loadType, crops, animals]);

  const total = Number(qty) || 0;
  const multi = drops.length > 1;
  const dropSum = drops.reduce((a, d) => a + (Number(d.qty) || 0), 0);
  const dropError = multi && loadType !== "livestock" && Math.abs(dropSum - total) > 0.01
    ? `ड्रॉप की मात्रा ${dropSum} क्विंटल है, कुल ${total} नहीं · Drop quantities add up to ${dropSum} qtl, not ${total}`
    : null;

  const submit = async () => {
    if (!user || !pickup || !day) return;
    if (dropError) { setError(dropError); return; }
    setBusy("quote");
    setError(null);
    setQuote(null);
    try {
      const created = await createOrder({
        day, shipper_id: user.id, load_type: loadType, pickup_id: pickup, commodity,
        destinations: drops.map((d) => (multi ? { location_id: d.location_id, quantity_qtl: Number(d.qty) } : { location_id: d.location_id })),
        ...(loadType === "livestock" ? { heads: Number(heads) } : { quantity_qtl: total }),
        ready_min: toMin(ready), deadline_min: toMin(deadline),
      });
      setQuote(await quoteOrder(created.order_id));
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(null);
    }
  };

  const confirm = async () => {
    if (!quote) return;
    setBusy("confirm");
    try {
      setQuote(await confirmOrder(quote.order.order_id));
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(null);
    }
  };
  // after Confirm: ask for the order's status every 3 s until it is delivered (or the booking is left)
  const watching = quote?.confirmed ? quote.order.order_id : null;
  useEffect(() => {
    if (!watching || !userId) return;
    let stop = false;
    const tick = async () => {
      try {
        const s = await getOrderStatus(watching, userId);
        if (!stop) {
          setStatus(s);
          setCancelBy(s.cancel_left_s != null ? Date.now() + s.cancel_left_s * 1000 : null);
        }
        const tripId = s.drivers?.[0]?.trip_id;
        if (tripId && s.status !== "searching") {
          const p = await getTripPosition(tripId, userId);   // the truck moves every 3 s
          if (!stop) setPos(p);
        } else if (!stop) setPos(null);
        if (s.status === "delivered") stop = true;
      } catch (e) {
        if (!stop) setError((e as Error).message);
      }
    };
    tick();
    const id = setInterval(() => { if (!stop) tick(); }, POLL_MS);
    return () => { stop = true; clearInterval(id); };
  }, [watching, userId]);

  const cancel = async () => {
    if (!quote) return;
    setBusy("cancel");
    try {
      await cancelOrder(quote.order.order_id);
      setQuote(null);
      setStatus(null);
      setPos(null);
      setShowWhere(false);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(null);
    }
  };

  // ----- read aloud: "driver found" (once, automatically) -----
  const d0 = status?.drivers?.[0];
  const foundText = d0 ? driverFoundText({
    name: d0.name, vehicleType: d0.vehicle_type, capacityQtl: d0.capacity_qtl, rating: d0.rating_avg, phone: d0.phone,
    etaMin: pos?.pickup?.eta_min, started: pos?.status === "started",
  }) : "";
  useEffect(() => {
    // wait for the position too, so the spoken text has the ETA; once per order
    if (!autoSpeak || status?.status !== "driver_found" || !pos || !foundText) return;
    if (spokenFor.current === status.order_id) return;
    spokenFor.current = status.order_id;
    speak(foundText).catch(() => undefined);   // no Hindi voice: the card is on screen anyway
  }, [autoSpeak, status?.status, status?.order_id, pos, foundText]);
  const whereSpeech = (p: TripPosition) => whereText({
    phase: p.phase, pickupKm: p.pickup?.km, pickupEta: p.pickup?.eta_min, dropKm: p.drop?.km, dropEta: p.drop?.eta_min,
    dropName: p.drop ? name(p.drop.location_id) : undefined, stopsBefore: p.stops_before,
  });
  const pressWhere = async () => {
    const open = !showWhere;
    setShowWhere(open);
    if (open && pos) setWhereNoVoice((await speak(whereSpeech(pos))) !== "ok");
  };
  const autoToggle = (
    <label className="auto-speak">
      <input type="checkbox" checked={autoSpeak} onChange={(e) => setAutoSpeak(e.target.checked)} />
      🔊 अपने-आप बोलें · Speak automatically
    </label>
  );

  // ----- map: matched trip(s); this order's pickup / drops marked -----
  const { legs, marks } = useMemo(() => {
    const legs: DriverLeg[] = [];
    const marks: DriverMark[] = [];
    const pt = (id: string): [number, number] => [byId[id]?.lat ?? 0, byId[id]?.lon ?? 0];
    const mine = new Set(quote?.order.lots.map((l) => l.shipment_id));
    const searching = quote?.confirmed && (!status || status.status === "searching");
    for (const t of searching ? [] : quote?.trips ?? []) {   // no route drawn while no driver has said yes
      const home = vehicles.find((v) => v.id === t.vehicle_id)?.home_id;
      if (!home) continue;
      const path = [home, ...t.stops.map((s) => s.location_id), home];
      let onBoard = 0;
      for (let i = 0; i + 1 < path.length; i++) {
        legs.push({ from: pt(path[i]), to: pt(path[i + 1]), loaded: onBoard > 0.01 });
        const s = t.stops[i];
        if (s) onBoard += s.action === "pickup" ? s.quantity_qtl : -s.quantity_qtl;
      }
      marks.push({ at: pt(home), kind: "start", label: `${t.vehicle_id}` });
      t.stops.filter((s) => mine.has(s.shipment_id)).forEach((s) =>
        marks.push({ at: pt(s.location_id), kind: s.action, label: `${s.action === "pickup" ? "↑" : "↓"} ${name(s.location_id)} ${fmtTime(s.eta_min)}` }));
    }
    if (!quote && pickup) marks.push({ at: pt(pickup), kind: "pickup", label: `↑ ${name(pickup)}` });
    if (!quote) drops.forEach((d) => d.location_id && marks.push({ at: pt(d.location_id), kind: "drop", label: `↓ ${name(d.location_id)}` }));
    return { legs, marks };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [quote, status, vehicles, byId, pickup, drops]);

  const searching = !!quote?.confirmed && (!status || status.status === "searching");
  const pulse: [number, number] | null = searching && byId[pickup] ? [byId[pickup].lat, byId[pickup].lon] : null;

  const o = quote?.order;
  return (
    <div className="page">
      <TopBar sub="बुकिंग · Book a load – price before you confirm" />
      <div className="banner"><span>{DEMO_LABEL}: users, vehicles and other loads are synthetic. Places: Real (PMGSY). Prices from settings.json.</span></div>
      <div className="layout">
        <div className="map-wrap">
          <BookMap locations={locations} legs={legs} marks={marks} pulse={pulse}
            truck={pos ? { at: [pos.lat, pos.lon], label: pos.status === "accepted" ? "यात्रा शुरू नहीं हुई · Ride not started" : `🚚 ${status?.drivers?.[0]?.vehicle_id ?? ""}` } : null}
            onPick={quote ? undefined : (id) => {
            if (byId[id]?.type === "mandi" || byId[id]?.type === "veterinary") setDrops((d) => [{ ...d[0], location_id: id }, ...d.slice(1)]);
            else setPickup(id);
          }} />
          <div className="legend">
            <span><i className="sw loaded" /> माल के साथ · Loaded</span>
            <span><i className="sw empty" /> खाली · Empty</span>
          </div>
          {pos && <SpeedSwitch pos={pos} userId={userId} onChange={setPos} />}
        </div>

        <aside className="panel">
          {!quote && (
            <div className="card controls">
              <label className="field"><span>कौन भेज रहा है · Who is sending</span>
                <select value={userId} onChange={(e) => setUserId(e.target.value)}>
                  {ROLES.map((r) => (
                    <optgroup key={r} label={ROLE_NAME[r]}>
                      {users.filter((u) => u.role === r).slice(0, 25).map((u) => <option key={u.id} value={u.id}>{u.name} · {ROLE_NAME[r].split(" · ").pop()}</option>)}
                    </optgroup>
                  ))}
                </select>
              </label>
              <label className="field"><span>दिन · Day</span>
                <select value={day} onChange={(e) => setDay(e.target.value)}>{days.map((d) => <option key={d}>{d}</option>)}</select>
              </label>
              <label className="field"><span>कहाँ से उठाना है · Pickup <small className="muted">(search or tap map)</small></span>
                <input list="bk-pickups" value={pickupText} onChange={(e) => {
                  setPickupText(e.target.value);
                  const hit = pickups.find((l) => name(l.id) === e.target.value);
                  if (hit) setPickup(hit.id);
                }} />
                <datalist id="bk-pickups">{pickups.map((l) => <option key={l.id} value={name(l.id)} />)}</datalist>
              </label>
              <div className="seg" role="radiogroup" aria-label="Load type">
                {(["produce", "goods", "livestock"] as LoadType[]).map((t) => (
                  <button key={t} role="radio" aria-checked={loadType === t} className={loadType === t ? "on" : ""} onClick={() => setLoadType(t)}>
                    {TYPE_NAME[t]}
                  </button>
                ))}
              </div>
              <div className="bk-row">
                <label className="field"><span>{loadType === "livestock" ? "पशु · Animal" : loadType === "goods" ? "सामान · Goods" : "फसल · Crop"}</span>
                  <select value={commodity} onChange={(e) => setCommodity(e.target.value)}>
                    {(loadType === "produce" ? crops : loadType === "goods" ? GOODS : animals).map((c) => <option key={c}>{c}</option>)}
                  </select>
                </label>
                {loadType === "livestock" ? (
                  <label className="field"><span>कितने पशु · How many</span>
                    <input type="number" min={1} value={heads} onChange={(e) => setHeads(e.target.value)} /></label>
                ) : (
                  <label className="field"><span>कुल वज़न (क्विंटल) · Total qtl</span>
                    <input type="number" min={0.5} step={0.5} value={qty} onChange={(e) => setQty(e.target.value)} /></label>
                )}
              </div>
              {user?.role === "fpo" && total > lotMax && loadType !== "livestock" && (
                <p className="muted small">FPO: {total} qtl &gt; {lotMax} → {Math.ceil(total / lotMax)} lots under one order, one price.</p>
              )}

              <div className="field"><span>कहाँ पहुँचाना है · Deliver to</span>
                {drops.map((d, i) => (
                  <div className="bk-drop" key={i}>
                    <select value={d.location_id} onChange={(e) => setDrops((ds) => ds.map((x, j) => (j === i ? { ...x, location_id: e.target.value } : x)))}>
                      {mandis.map((l) => <option key={l.id} value={l.id}>{name(l.id)}</option>)}
                    </select>
                    {multi && (
                      <input type="number" min={0.5} step={0.5} placeholder="qtl" aria-label={`Quantity for drop ${i + 1}`} value={d.qty}
                        onChange={(e) => setDrops((ds) => ds.map((x, j) => (j === i ? { ...x, qty: e.target.value } : x)))} />
                    )}
                    {multi && <button className="link" aria-label="Remove drop" onClick={() => setDrops((ds) => ds.filter((_, j) => j !== i))}>✕</button>}
                  </div>
                ))}
                {loadType !== "livestock" && drops.length < MAX_DROPS && (
                  <button className="secondary" onClick={() => setDrops((ds) => [...ds, { location_id: mandis.find((m) => !ds.some((x) => x.location_id === m.id))?.id ?? "", qty: "" }])}>
                    + मंडी जोड़ें · Add a mandi
                  </button>
                )}
                {dropError && <p className="error-text small" role="alert">{dropError}</p>}
              </div>
              <div className="bk-row">
                <label className="field"><span>कब से तैयार · Ready from</span><input type="time" value={ready} onChange={(e) => setReady(e.target.value)} /></label>
                <label className="field"><span>कब तक पहुँचे · Deadline</span><input type="time" value={deadline} onChange={(e) => setDeadline(e.target.value)} /></label>
              </div>
              <button className="primary" onClick={submit} disabled={busy !== null || !pickup || !!dropError}>
                {busy === "quote" ? "गाड़ी ढूँढ रहे हैं… · Finding a vehicle…" : "कीमत देखें · Get price"}
              </button>
            </div>
          )}

          {error && <p className="error" role="alert">{error}</p>}

          {o && quote && (
            <>
              <div className="card bk-price">
                <div className="metric-label">आपकी कीमत · Your price ({o.commodity}, {o.quantity_qtl} qtl)</div>
                <div className="offer-rs">{o.lots_planned ? rs(o.price_rs) : "–"}</div>
                <div className="muted small">
                  {name(o.pickup_id)} → {o.destinations.map(name).join(" + ")}
                  {o.solo_price_rs != null && o.lots_planned > 0 && <> · अकेले भेजने पर · alone {rs(o.solo_price_rs)} · बचत · saving <b>{rs(o.saving_vs_solo_rs)}</b></>}
                </div>
                {o.lots.length > 1 && (
                  <ul className="bk-lots">
                    {o.lots.map((l) => (
                      <li key={l.shipment_id}>Lot {l.shipment_id}: {l.quantity_qtl} qtl · {l.vehicle_id ?? "no vehicle yet"} · {rs(l.price_rs)}</li>
                    ))}
                    <li className="muted">एक ऑर्डर, एक कीमत · One order, one price: {rs(o.price_rs)}</li>
                  </ul>
                )}
                {o.lots_planned < o.lots.length && <p className="error-text small">No vehicle for every lot yet (time window). Try a later deadline.</p>}
                {o.lots_planned > 0 && (
                  <SpeakButton text={priceText({ loadType: o.load_type, commodity: o.commodity, qtl: o.quantity_qtl,
                    from: name(o.pickup_id), to: o.destinations.map(name), priceRs: o.price_rs,
                    soloRs: o.solo_price_rs, savingRs: o.saving_vs_solo_rs })} />
                )}
              </div>

              {!quote.confirmed && Object.entries(quote.breakdown).map(([sid, b]) => <Breakdown key={sid} sid={sid} b={b} name={name} lots={o.lots.length} />)}

              {quote.confirmed ? (
                status && status.status !== "searching" && status.drivers ? (
                  <div className="card found-card" role="status">
                    <div className="metric-label">
                      {status.status === "driver_found" ? "✓ ड्राइवर मिल गया · Driver found"
                        : status.status === "started" ? `🚚 रास्ते में · On the way${status.drivers[0]?.started_at ? ` (${fmtTime(new Date(status.drivers[0].started_at).getHours() * 60 + new Date(status.drivers[0].started_at).getMinutes())})` : ""}`
                          : "✓ पहुँच गया · Delivered"}
                    </div>
                    {status.drivers.map((d) => (
                      <div key={d.vehicle_id}>
                        <div className="driver-name">{d.name}</div>
                        <div>{VEHICLE_NAME[d.vehicle_type] ?? d.vehicle_type} · {d.vehicle_id} · {d.capacity_qtl} qtl</div>
                        <div>रेटिंग · Rating: {d.rating_avg ? `★ ${d.rating_avg.toFixed(1)}` : "–"}</div>
                        {d.phone && <a className="big accept call" href={`tel:${d.phone}`}>📞 {d.phone}</a>}
                      </div>
                    ))}
                    {foundText && <SpeakButton text={foundText} />}
                    {autoToggle}
                    {pos && (
                      <button className="big accept where-btn" onClick={pressWhere}>
                        📍 मेरी गाड़ी कहाँ है? · Where is my vehicle?
                      </button>
                    )}
                    {pos && showWhere && <WhereCard pos={pos} name={name} speech={whereSpeech(pos)} noVoice={whereNoVoice} />}
                    {status.can_cancel && cancelLeft != null && cancelLeft > 0 && (
                      <button className="big plain cancel-window" onClick={cancel} disabled={busy !== null}>
                        {busy === "cancel" ? "…" : `रद्द करें (${leftLabel(cancelLeft)}) · Cancel`}
                      </button>
                    )}
                    {status.status === "driver_found" && !(status.can_cancel && cancelLeft) && (
                      <p className="muted small">रद्द करने का समय निकल गया · Cancel window over ({status.cancel_window_min} min after accept)</p>
                    )}
                    <p className="muted small">बुकिंग {o.order_id} · Pickup ETA on the map. Demo data: synthetic driver.</p>
                  </div>
                ) : (
                  <div className="card search-card" role="status">
                    <div className="driver-name">ड्राइवर ढूँढ रहे हैं… · Looking for a driver…</div>
                    <p>
                      पास के <b>{status?.drivers_asked ?? "…"}</b> ड्राइवरों को दिखाया गया ({status?.radius_km ?? 25} km) ·
                      Shown to <b>{status?.drivers_asked ?? "…"}</b> nearby drivers
                    </p>
                    {status && status.lots > 1 && <p className="muted small">{status.lots_with_driver} / {status.lots} lots have a driver</p>}
                    <p className="muted small">हर 3 सेकंड में जाँच · Checking every 3 s · {o.order_id}</p>
                    {autoToggle}
                    <button className="big plain" onClick={cancel} disabled={busy !== null}>
                      {busy === "cancel" ? "…" : "रद्द करें (मुफ़्त) · Cancel (free before a driver accepts)"}
                    </button>
                  </div>
                )
              ) : (
                <div className="decide">
                  <button className="big accept" onClick={confirm} disabled={busy !== null || o.lots_planned < o.lots.length}>
                    {busy === "confirm" ? "…" : `✓ पक्का करें · Confirm ${rs(o.price_rs)}`}
                  </button>
                  <button className="big plain" onClick={cancel} disabled={busy !== null}>रद्द करें · Cancel</button>
                </div>
              )}
              {quote.confirmed && (
                <button className="secondary" onClick={() => { setQuote(null); setStatus(null); setDrops((d) => [{ location_id: d[0].location_id, qty: "" }]); }}>
                  + नई बुकिंग · New booking
                </button>
              )}
            </>
          )}
        </aside>
      </div>
    </div>
  );
}

/** "Where is my vehicle?" – simulated position (demo tracking, no GPS); minutes are demo minutes. */
function WhereCard({ pos, name, speech, noVoice }: { pos: TripPosition; name: (id: string) => string; speech: string; noVoice: boolean }) {
  let text: string;
  if (pos.phase === "not_started") text = "ड्राइवर ने अभी यात्रा शुरू नहीं की · The driver has not started the ride yet";
  else if (pos.phase === "to_pickup" && pos.pickup)
    text = `ड्राइवर ${pos.pickup.km} km दूर, लगभग ${pos.pickup.eta_min} मिनट में पहुँचेगा · Driver is ${pos.pickup.km} km away, about ${pos.pickup.eta_min} min`;
  else if (pos.phase === "to_drop" && pos.drop)
    text = `आपका माल मंडी से ${pos.drop.km} km दूर, ${pos.drop.eta_min} मिनट · Your goods are ${pos.drop.km} km from ${name(pos.drop.location_id)}, ${pos.drop.eta_min} min`;
  else text = "✓ आपका माल पहुँच गया · Your goods have been delivered";
  const before = pos.stops_before ?? 0;
  return (
    <div className="card where-card" role="status">
      <div className="where-text">{text}</div>
      {before > 0 && (pos.phase === "to_pickup" || pos.phase === "to_drop") && (
        <p className="stops-before">आपसे पहले {before} पड़ाव · {before} stop{before > 1 ? "s" : ""} before yours</p>
      )}
      <p className="small"><span className="track-label">{pos.label} · ×{pos.demo_speedup}</span></p>
      {noVoice && <p className="speak-fallback"><b>{NO_VOICE}</b> · Hindi voice not available</p>}
      <SpeakButton text={speech} />
    </div>
  );
}

function Breakdown({ sid, b, name, lots }: { sid: string; b: PriceShare; name: (id: string) => string; lots: number }) {
  const row = (label: string, value: string, cls = "", key?: string) => (
    <div key={key} className={`bk-line ${cls}`}><span>{label}</span><span>{value}</span></div>
  );
  return (
    <details className="card bk-card" open>
      <summary><b>कीमत कैसे बनी · How was this calculated</b>{lots > 1 && <span className="muted"> · lot {sid}</span>}</summary>
      <p className="muted small">
        {b.pricing_mode === "d1_extra_cost"
          ? "ड्राइवर वैसे भी जा रहा था: आप सिर्फ़ अतिरिक्त खर्च + बचत का आधा देते हैं · The driver was going anyway: you pay the extra cost plus half the saving."
          : `ट्रिप ${rs(b.trip_cost_rs)} की, ${b.share_pct}% हिस्सा आपका (वज़न × सीधी दूरी) · Trip cost ${rs(b.trip_cost_rs)}; your share ${b.share_pct}% (quantity × direct km).`}
      </p>
      {row("वज़न · Quantity", `${b.quantity_qtl} qtl`)}
      {row("सीधी दूरी · Direct distance", km(b.direct_km))}
      {b.drops && b.drops.map((d) => row(`  ↓ ${name(d.location_id)}`, `${d.quantity_qtl} qtl · ${km(d.direct_km)}`, "sub", d.location_id))}
      {row("ईंधन · Fuel", rs(b.fuel_rs))}
      {row("ड्राइवर का समय · Driver time", rs(b.driver_time_rs))}
      {row("गाड़ी की घिसाई · Wear", rs(b.wear_rs))}
      {row("= ड्राइवर को · Base (to the driver)", rs(b.base_rs), "sum")}
      {row(`+ प्लेटफ़ॉर्म शुल्क · Platform fee (${b.margin_pct}%)`, rs(b.platform_fee_rs))}
      {row("= आपकी कीमत · Your price", rs(b.price_rs), "total")}
      {row("अकेले भेजने पर · Alone (cheapest vehicle)", rs(b.solo_price_rs))}
      {row("बचत · You save", rs(b.saving_vs_solo_rs), "save")}
      {b.min_fare_applied && <p className="muted small">न्यूनतम किराया लागू · Minimum fare applied (₹200, never above the solo price).</p>}
      {b.capped_at_solo && <p className="muted small">आप अकेले भेजने से ज़्यादा नहीं देंगे · Capped: you never pay more than sending alone.</p>}
    </details>
  );
}
