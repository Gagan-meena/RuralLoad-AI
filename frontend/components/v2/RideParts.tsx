"use client";
// Ride pieces shared by the rider page (S4/S5) and the farmer's "मेरी गाड़ी खाली जा रही है" page (S6):
// OfferCard (one open load + accept), GoingForm (from / to / when / free space + 🎤), TripCard (my trip:
// start / delivered / give back / rate + simulated position), acceptLoad (smallest own vehicle that fits).
import dynamic from "next/dynamic";
import { useEffect, useState } from "react";
import SpeakButton from "@/components/SpeakButton";
import VoiceBox from "@/components/v2/VoiceBox";
import { leftLabel, useSecondsLeft } from "@/lib/countdown";
import { driverLoadText, v2TripText, v2WhereText } from "@/lib/speech";
import {
  itemName, nextHalfHour, place, rs, STATUS, v2, when,
  type V2Load, type V2Place, type V2Track, type V2User, type V2Voice,
} from "@/lib/v2";

export const V2Map = dynamic(() => import("@/components/v2/V2Map"), { ssr: false, loading: () => <div className="v2-map v2-map-loading">नक्शा…</div> });

/** Accept with the smallest own vehicle that fits; throws a Hindi + English message on failure. */
export async function acceptLoad(me: V2User, x: V2Load): Promise<void> {
  const veh = [...me.vehicles].sort((a, b) => a.capacity_qtl - b.capacity_qtl).find((v) => v.capacity_qtl >= x.quantity_qtl);
  if (!veh) throw new Error("यह लोड आपकी गाड़ी में नहीं आएगा · Doesn't fit your vehicle");
  try {
    await v2.accept(x.id, me.id, veh.id);
  } catch (e) {
    const m = (e as Error).message;
    throw new Error(m.includes("already accepted") ? "किसी और राइडर ने पहले ले लिया · Another rider was faster" : m);
  }
}

/** One open load for a rider: what, where, when, earnings, distance; Accept. */
export function OfferCard({ x, selected, busy, disabled, onSelect, onAccept }: {
  x: V2Load; selected: boolean; busy: boolean; disabled: boolean; onSelect: () => void; onAccept: () => void;
}) {
  return (
    <div className={`v2-loadcard${selected ? " sel" : ""}${x.fits === false ? " nofit" : ""}`} onClick={onSelect}>
      <div className="v2-row">
        <b>{itemName(x.item)} · {x.quantity_qtl} qtl</b>
        <span className="v2-earn"><small>आप कमाएँगे</small>{rs(x.earn_rs)}</span>
      </div>
      <div>{place(x.pickup, x.pickup_id)} → {place(x.drop, x.drop_id)} · {x.breakdown?.km} km</div>
      <div className="v2-muted">
        तैयार · Ready {when(x.ready_at)}
        {x.pickup_km != null && <> · आपसे · from you {x.pickup_km} km</>}
        {x.detour_km != null && <> · अतिरिक्त · detour {x.detour_km} km</>}
        {" "}· {x.farmer_name}{x.farmer_rating_avg ? ` ★ ${x.farmer_rating_avg}` : ""}
      </div>
      <SpeakButton text={driverLoadText({ qtl: x.quantity_qtl, commodity: x.item, from: place(x.pickup, x.pickup_id),
        to: [place(x.drop, x.drop_id)], earnRs: x.earn_rs }) + (x.pickup_km != null ? ` आपसे ${x.pickup_km} किलोमीटर दूर।` : "")} />
      {x.fits === false ? (
        <p className="v2-note">⚠ आपकी गाड़ी में नहीं आएगा · Doesn&apos;t fit your vehicle</p>
      ) : (
        <button className="v2-btn" disabled={disabled} onClick={(e) => { e.stopPropagation(); onAccept(); }}>
          {busy ? "…" : `✓ स्वीकार करें · Accept ${rs(x.earn_rs)}`}
        </button>
      )}
    </div>
  );
}

/** "मैं ___ जा रहा हूँ": from (home pre-filled), to, when, free space (default: whole vehicle). */
export function GoingForm({ me, places, busy, onRide }: {
  me: V2User; places: V2Place[]; busy: boolean;
  onRide: (b: { user_id: number; vehicle_id: number; from_id: string; to_id: string; depart_at: string; free_qtl: number }) => void;
}) {
  const veh = me.vehicles[0];
  const [from, setFrom] = useState(me.village_id ?? "");
  const [fromText, setFromText] = useState("");
  const [to, setTo] = useState("mandi-muhana");
  const [depart, setDepart] = useState(nextHalfHour());
  const [free, setFree] = useState(veh?.capacity_qtl ?? 10);
  const label = (id: string) => place(places.find((p) => p.id === id)?.name, id);
  useEffect(() => { if (places.length && from) setFromText(label(from)); },
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [places.length]);
  const onVoice = (v: V2Voice) => {
    if (v.from_id) { setFrom(v.from_id); setFromText(label(v.from_id)); }
    if (v.to_id) setTo(v.to_id);
    if (v.quantity_qtl) setFree(Math.min(veh?.capacity_qtl ?? v.quantity_qtl, v.quantity_qtl));
    if (v.when) setDepart(v.when);
    if (v.to_id) return "रास्ते के लोड दिखाएँ दबाएँ।";
  };
  const sorted = [...places].sort((a, b) => Number(b.type === "mandi") - Number(a.type === "mandi") || label(a.id).localeCompare(label(b.id)));
  if (!veh) return <p className="v2-error">आपके नाम कोई गाड़ी नहीं · No vehicle registered</p>;
  return (
    <>
    <VoiceBox mode="rider" userId={me.id} onResult={onVoice} example="मैं मुहाना मंडी जा रहा हूँ, 15 क्विंटल जगह है, शाम 5 बजे" />
    <div className="v2-card">
      <label className="v2-field">
        <span>📍 कहाँ से · From</span>
        <input list="v2-from" value={fromText} onChange={(e) => {
          setFromText(e.target.value);
          const hit = places.find((p) => label(p.id) === e.target.value);
          if (hit) setFrom(hit.id);
        }} />
        <datalist id="v2-from">{places.map((p) => <option key={p.id} value={label(p.id)} />)}</datalist>
      </label>
      <label className="v2-field">
        <span>🏁 मैं कहाँ जा रहा हूँ · I&apos;m going to</span>
        <select value={to} onChange={(e) => setTo(e.target.value)}>
          {sorted.map((p) => <option key={p.id} value={p.id}>{p.type === "mandi" ? "🏪 " : ""}{label(p.id)}</option>)}
        </select>
      </label>
      <div className="v2-two-col">
        <label className="v2-field">
          <span>⏰ कब · When</span>
          <input type="datetime-local" value={depart} onChange={(e) => setDepart(e.target.value)} />
        </label>
        <label className="v2-field">
          <span>📦 खाली जगह (qtl) · Free space</span>
          <input type="number" min={1} max={veh.capacity_qtl} value={free} onChange={(e) => setFree(Number(e.target.value) || 0)} />
        </label>
      </div>
      <button className="v2-btn" disabled={busy || !from || !to || from === to || free <= 0 || free > veh.capacity_qtl}
        onClick={() => onRide({ user_id: me.id, vehicle_id: veh.id, from_id: from, to_id: to, depart_at: depart, free_qtl: free })}>
        {busy ? "…" : "🛣️ रास्ते के लोड दिखाएँ · Show loads on my way"}
      </button>
    </div>
    </>
  );
}

/** My trip card: status, farmer contact, the next action, cancel window, rating after delivery. */
export function TripCard({ x, me, onChange }: { x: V2Load; me: V2User; onChange: () => Promise<void> | void }) {
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [stars, setStars] = useState(0);
  const left = useSecondsLeft(x.status === "accepted" && x.cancel_left_s != null ? Date.now() + x.cancel_left_s * 1000 : null);
  const [track, setTrack] = useState<V2Track | null>(null);
  useEffect(() => {   // x is a new object on every 5 s refresh: re-read the position then
    if (x.status !== "accepted" && x.status !== "started") { setTrack(null); return; }
    let stop = false;
    v2.track(x.id, me.id).then((t) => { if (!stop) setTrack(t); }).catch(() => {});
    return () => { stop = true; };
  }, [x, me.id]);
  const drop = place(x.drop, x.drop_id);
  const where = track?.phase ? v2WhereText({ phase: track.phase, kmLeft: track.km_left, etaMin: track.eta_min, drop, who: "rider" }) : "";
  const act = async (kind: "start" | "deliver" | "cancel" | "rate") => {
    setBusy(kind);
    setError(null);
    try {
      if (kind === "start") await v2.start(x.id, me.id);
      else if (kind === "deliver") await v2.deliver(x.id, me.id);
      else if (kind === "cancel") await v2.cancel(x.id, me.id);
      else await v2.rate({ load_id: x.id, from_user: me.id, stars });
      await onChange();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(null);
    }
  };
  return (
    <div className={`v2-card v2-trip ${x.status}`}>
      <div className="v2-row">
        <b>#{x.id} · {itemName(x.item)} · {x.quantity_qtl} qtl</b>
        <span className={`v2-chip ${x.status}`}>{x.status === "accepted" ? "पक्का · Confirmed" : STATUS[x.status][0]}</span>
      </div>
      <div>↑ {place(x.pickup, x.pickup_id)} → ↓ {place(x.drop, x.drop_id)} · {x.breakdown?.km} km</div>
      <div className="v2-muted">तैयार · Ready {when(x.ready_at)} · आप कमाएँगे <b>{rs(x.earn_rs)}</b></div>
      <div>👨‍🌾 {x.farmer_name}{x.farmer_rating_avg ? ` ★ ${x.farmer_rating_avg}` : ""}</div>
      {track?.phase && (track.phase === "to_pickup" || track.phase === "to_drop" || track.phase === "at_drop") && (
        <div className="v2-where">
          <b>{track.phase === "to_pickup" ? `↑ माल उठाने ${place(x.pickup, x.pickup_id)} · To pickup`
            : track.phase === "to_drop" ? `↓ ${drop} · To drop` : `📍 ${drop} पहुँच गए · Arrived`}</b>
          {track.phase !== "at_drop" && <div className="v2-where-big">{track.km_left} km · ~{track.eta_min} min</div>}
          <div className="v2-progress" aria-hidden><i style={{ width: `${Math.round((track.progress ?? 0) * 100)}%` }} /></div>
          <V2Map track={track} />
          <p className="v2-muted">डेमो: नकली ट्रैकिंग, {track.speedup}× तेज़ · Demo: simulated, {track.speedup}× speed</p>
        </div>
      )}
      {(x.status === "accepted" || x.status === "started") && (
        <SpeakButton text={[v2TripText({ farmer: x.farmer_name ?? "", phone: x.farmer_phone, qtl: x.quantity_qtl, item: x.item,
          from: place(x.pickup, x.pickup_id), to: drop, earnRs: x.earn_rs }), where].filter(Boolean).join(" ")} />
      )}
      {error && <p className="v2-error">{error}</p>}
      {(x.status === "accepted" || x.status === "started") && x.farmer_phone && (
        <a className="v2-btn v2-call" href={`tel:${x.farmer_phone}`}>📞 किसान · Farmer {x.farmer_phone}</a>
      )}
      {x.status === "accepted" && (
        <button className="v2-btn" onClick={() => act("start")} disabled={busy !== null}>{busy === "start" ? "…" : "▶ यात्रा शुरू करें · Start ride"}</button>
      )}
      {x.status === "started" && (
        <button className="v2-btn" onClick={() => act("deliver")} disabled={busy !== null}>{busy === "deliver" ? "…" : "✓ माल पहुँचा दिया · Delivered"}</button>
      )}
      {x.status === "accepted" && left != null && left > 0 && (
        <button className="v2-btn v2-btn-plain" onClick={() => act("cancel")} disabled={busy !== null}>
          {busy === "cancel" ? "…" : `छोड़ दें (${leftLabel(left)}) · Give back`}
        </button>
      )}
      {x.status === "delivered" && (x.my_rating != null ? (
        <p className="v2-note">✓ पूरा · Done – आपने किसान को {"★".repeat(x.my_rating)} दिए</p>
      ) : (
        <div className="v2-rate">
          <span>किसान को रेटिंग दें · Rate the farmer</span>
          <div className="v2-stars" role="radiogroup" aria-label="Stars">
            {[1, 2, 3, 4, 5].map((n) => (
              <button key={n} role="radio" aria-checked={stars === n} className={n <= stars ? "on" : ""} onClick={() => setStars(n)} aria-label={`${n} star`}>★</button>
            ))}
          </div>
          <button className="v2-btn" onClick={() => act("rate")} disabled={busy !== null || stars === 0}>{busy === "rate" ? "…" : "भेजें · Submit"}</button>
        </div>
      ))}
    </div>
  );
}
