"use client";
// Shipper booking (farmer / FPO / merchant / input dealer): one drop or several mandis with a quantity
// per drop, produce / goods / livestock. Get price -> POST /shipments + POST /orders/{id}/quote (planned
// into the day) -> matched trip on the map + "कीमत कैसे बनी" breakdown -> Confirm (RULES rule 3).
import dynamic from "next/dynamic";
import { useEffect, useMemo, useState } from "react";
import TopBar from "./TopBar";
import type { DriverLeg, DriverMark } from "./DriverMap";
import {
  cancelOrder, confirmOrder, createOrder, DEMO_LABEL, fmtTime, getLocations, getSettings, getShipments, getUsers,
  getVehicles, km, quoteOrder, rs, shortName,
  type LoadType, type Location, type OrderQuote, type PriceShare, type User, type Vehicle,
} from "@/lib/api";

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
  const cancel = async () => {
    if (!quote) return;
    setBusy("cancel");
    try {
      await cancelOrder(quote.order.order_id);
      setQuote(null);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(null);
    }
  };

  // ----- map: matched trip(s); this order's pickup / drops marked -----
  const { legs, marks } = useMemo(() => {
    const legs: DriverLeg[] = [];
    const marks: DriverMark[] = [];
    const pt = (id: string): [number, number] => [byId[id]?.lat ?? 0, byId[id]?.lon ?? 0];
    const mine = new Set(quote?.order.lots.map((l) => l.shipment_id));
    for (const t of quote?.trips ?? []) {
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
  }, [quote, vehicles, byId, pickup, drops]);

  const o = quote?.order;
  return (
    <div className="page">
      <TopBar sub="बुकिंग · Book a load – price before you confirm" />
      <div className="banner"><span>{DEMO_LABEL}: users, vehicles and other loads are synthetic. Places: Real (PMGSY). Prices from settings.json.</span></div>
      <div className="layout">
        <div className="map-wrap">
          <BookMap locations={locations} legs={legs} marks={marks} onPick={quote ? undefined : (id) => {
            if (byId[id]?.type === "mandi" || byId[id]?.type === "veterinary") setDrops((d) => [{ ...d[0], location_id: id }, ...d.slice(1)]);
            else setPickup(id);
          }} />
          <div className="legend">
            <span><i className="sw loaded" /> माल के साथ · Loaded</span>
            <span><i className="sw empty" /> खाली · Empty</span>
          </div>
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
              </div>

              {Object.entries(quote.breakdown).map(([sid, b]) => <Breakdown key={sid} sid={sid} b={b} name={name} lots={o.lots.length} />)}

              {quote.confirmed ? (
                <p className="notice ok" role="status">✓ बुकिंग पक्की · Booking confirmed ({o.order_id}). The driver still has to accept the trip.</p>
              ) : (
                <div className="decide">
                  <button className="big accept" onClick={confirm} disabled={busy !== null || o.lots_planned < o.lots.length}>
                    {busy === "confirm" ? "…" : `✓ पक्का करें · Confirm ${rs(o.price_rs)}`}
                  </button>
                  <button className="big plain" onClick={cancel} disabled={busy !== null}>रद्द करें · Cancel</button>
                </div>
              )}
              {quote.confirmed && (
                <button className="secondary" onClick={() => { setQuote(null); setDrops((d) => [{ location_id: d[0].location_id, qty: "" }]); }}>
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
