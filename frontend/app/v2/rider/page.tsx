"use client";
// S4 rider screens (one page, three tabs):
//   🔍 लोड खोजें        open loads on a map + list, nearest to my village first; tap -> route; ✓ स्वीकार करें
//   🛣️ मैं ___ जा रहा हूँ  from / to / when / free space -> POST /v2/rides -> loads along the way (≤ 15 km detour)
//   🚚 मेरी ट्रिप        my accepted loads: ▶ start, 📞 farmer, cancel (15 min), ✓ delivered, rate the farmer
// First come, first served: if another rider was faster the accept returns 409 and the list refreshes.
// S5: 🔊 on offer and trip cards, 🎤 in "मैं जा रहा हूँ", simulated position + map on the started trip.
import dynamic from "next/dynamic";
import Link from "next/link";
import { useCallback, useEffect, useMemo, useState } from "react";
import SpeakButton from "@/components/SpeakButton";
import Shell, { useMe } from "@/components/v2/Shell";
import VoiceBox from "@/components/v2/VoiceBox";
import { leftLabel, useSecondsLeft } from "@/lib/countdown";
import { driverLoadText, v2TripText, v2WhereText } from "@/lib/speech";
import {
  itemName, nextHalfHour, place, rs, STATUS, v2, VEHICLE, when,
  type V2Load, type V2Place, type V2Ride, type V2Track, type V2User, type V2Voice,
} from "@/lib/v2";

const V2Map = dynamic(() => import("@/components/v2/V2Map"), { ssr: false, loading: () => <div className="v2-map v2-map-loading">नक्शा…</div> });
type Tab = "find" | "going" | "trips";
const POLL_MS = 5000;

export default function RiderHome() {
  const { me } = useMe("rider");
  const [tab, setTab] = useState<Tab>("find");
  const [places, setPlaces] = useState<V2Place[]>([]);
  const [open, setOpen] = useState<V2Load[] | null>(null);
  const [trips, setTrips] = useState<V2Load[] | null>(null);
  const [selected, setSelected] = useState<number | null>(null);
  const [ride, setRide] = useState<V2Ride | null>(null);
  const [along, setAlong] = useState<V2Load[] | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const byId = useMemo(() => Object.fromEntries(places.map((p) => [p.id, p])), [places]);
  const at = useCallback((id?: string | null): [number, number] | null => (id && byId[id] ? [byId[id].lat, byId[id].lon] : null), [byId]);
  useEffect(() => { v2.places().then(setPlaces).catch((e: Error) => setError(e.message)); }, []);

  const refresh = useCallback(async () => {
    if (!me) return;
    try {
      const [o, mine] = await Promise.all([v2.openLoads(me.id), v2.myLoads(me.id)]);
      setOpen(o);
      setTrips(mine.filter((x) => x.rider_id === me.id));
      if (ride) setAlong((await v2.rideLoads(ride.id)).loads);
    } catch (e) {
      setError((e as Error).message);
    }
  }, [me, ride]);
  useEffect(() => {
    refresh();
    const t = setInterval(refresh, POLL_MS);
    return () => clearInterval(t);
  }, [refresh]);

  const accept = async (x: V2Load) => {
    if (!me) return;
    const veh = [...me.vehicles].sort((a, b) => a.capacity_qtl - b.capacity_qtl).find((v) => v.capacity_qtl >= x.quantity_qtl);
    if (!veh) { setError("यह लोड आपकी गाड़ी में नहीं आएगा · Doesn't fit your vehicle"); return; }
    setBusy(`acc${x.id}`);
    setError(null);
    try {
      await v2.accept(x.id, me.id, veh.id);
      setNotice(`✓ लोड #${x.id} आपका हुआ – मेरी ट्रिप में देखें · Load is yours – see My trip`);
      setSelected(null);
      setTab("trips");
    } catch (e) {
      const m = (e as Error).message;
      setError(m.includes("already accepted") ? "किसी और राइडर ने पहले ले लिया · Another rider was faster" : m);
    } finally {
      setBusy(null);
      refresh();
    }
  };

  const active = (trips ?? []).filter((x) => x.status === "accepted" || x.status === "started").length;
  const listed = tab === "going" ? along ?? [] : open ?? [];
  const home = at(me?.village_id);

  return (
    <Shell title="राइडर · Rider" me={me}>
      {me && (
        <p className="v2-muted">
          🚚 {me.vehicles.map((v) => `${VEHICLE[v.type] ?? v.type} · ${v.capacity_qtl} qtl`).join(", ")} · 🏠 {place(me.village, me.village_id ?? "")}
          {me.rating_avg ? ` · ★ ${me.rating_avg} (${me.rating_count})` : ""}
        </p>
      )}
      <div className="v2-tabs" role="tablist">
        {([["find", "🔍 लोड खोजें", "Find loads"], ["going", "🛣️ मैं जा रहा हूँ", "I'm going"],
          ["trips", `🚚 मेरी ट्रिप${active ? ` (${active})` : ""}`, "My trip"]] as [Tab, string, string][]).map(([k, hi, en]) => (
          <button key={k} role="tab" aria-selected={tab === k} className={tab === k ? "on" : ""}
            onClick={() => { setTab(k); setSelected(null); setNotice(null); }}>
            {hi}<small>{en}</small>
          </button>
        ))}
      </div>
      {error && <p className="v2-error" role="alert">{error}</p>}
      {notice && <p className="v2-ok" role="status">{notice}</p>}

      {tab !== "trips" && (
        <V2Map loads={listed} home={home} selected={selected} onSelect={setSelected}
          route={tab === "going" && ride ? { from: at(ride.from_id)!, to: at(ride.to_id)! } : null} />
      )}

      {tab === "going" && me && (
        <GoingForm me={me} places={places} busy={busy !== null} onRide={async (b) => {
          setBusy("ride");
          setError(null);
          try {
            const r = await v2.postRide(b);
            setRide(r);
            setAlong((await v2.rideLoads(r.id)).loads);
          } catch (e) {
            setError((e as Error).message);
          } finally {
            setBusy(null);
          }
        }} />
      )}

      {tab !== "trips" && (
        <>
          {tab === "find" && <h2 className="v2-h2">खुले लोड · Open loads ({open?.length ?? "…"})</h2>}
          {tab === "going" && ride && (
            <h2 className="v2-h2">रास्ते में लोड · On your way: {place(ride.from, ride.from_id)} → {place(ride.to, ride.to_id)} ({along?.length ?? "…"})</h2>
          )}
          {tab === "going" && ride && along?.length === 0 && <p className="v2-empty">इस रास्ते पर अभी कोई लोड नहीं · No load on this route right now</p>}
          {tab === "find" && open?.length === 0 && <p className="v2-empty">अभी कोई खुला लोड नहीं · No open loads</p>}
          <ul className="v2-list">
            {listed.map((x) => (
              <li key={x.id}>
                <OfferCard x={x} selected={x.id === selected} busy={busy === `acc${x.id}`} disabled={busy !== null}
                  onSelect={() => setSelected(x.id)} onAccept={() => accept(x)} />
              </li>
            ))}
          </ul>
        </>
      )}

      {tab === "trips" && me && (
        <>
          {trips?.length === 0 && <p className="v2-empty">अभी कोई ट्रिप नहीं – लोड खोजें · No trips yet – find a load</p>}
          <ul className="v2-list">
            {trips?.map((x) => <li key={x.id}><TripCard x={x} me={me} onChange={() => { setNotice(null); return refresh(); }} /></li>)}
          </ul>
        </>
      )}
      {me?.roles.includes("farmer") && <Link href="/v2/farmer" className="v2-link">🌾 किसान मोड · Switch to farmer</Link>}
    </Shell>
  );
}

/** One open load for a rider: what, where, when, earnings, distance; Accept. */
function OfferCard({ x, selected, busy, disabled, onSelect, onAccept }: {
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
function GoingForm({ me, places, busy, onRide }: {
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
function TripCard({ x, me, onChange }: { x: V2Load; me: V2User; onChange: () => Promise<void> | void }) {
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
