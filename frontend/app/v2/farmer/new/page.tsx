"use client";
// S3 "माल भेजें": pickup (own village pre-filled), mandi, crop/goods, quantity, ready time
// -> price + breakdown (POST /v2/quote, nothing saved) -> "पक्का करें" (POST /v2/loads) -> status page.
// S5: 🎤 VoiceBox fills the form from one sentence and fetches the price; 🔊 reads the price card.
// Booking still needs the green button (nothing is booked by voice).
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useMemo, useState } from "react";
import SpeakButton from "@/components/SpeakButton";
import PriceBreakdown from "@/components/v2/PriceBreakdown";
import Shell, { useMe } from "@/components/v2/Shell";
import VoiceBox from "@/components/v2/VoiceBox";
import { sayRs, v2PriceText } from "@/lib/speech";
import { itemName, nextHalfHour, place, rs, v2, VEHICLE, type V2Breakdown, type V2Place, type V2Voice } from "@/lib/v2";

const QTY_STEPS = [-5, -1, 1, 5];

export default function SendGoods() {
  const router = useRouter();
  const { me } = useMe("farmer");
  const [places, setPlaces] = useState<V2Place[]>([]);
  const [items, setItems] = useState<{ crops: string[]; goods: string[] }>({ crops: [], goods: [] });
  const [pickup, setPickup] = useState("");
  const [pickupText, setPickupText] = useState("");
  const [drop, setDrop] = useState("mandi-muhana");
  const [item, setItem] = useState("onion");
  const [qty, setQty] = useState(10);
  const [ready, setReady] = useState(nextHalfHour());
  const [quote, setQuote] = useState<V2Breakdown | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [autoVoice, setAutoVoice] = useState(false);
  useEffect(() => { setAutoVoice(new URLSearchParams(window.location.search).get("voice") === "1"); }, []);

  useEffect(() => {
    Promise.all([v2.places(), v2.items()]).then(([p, i]) => { setPlaces(p); setItems(i); })
      .catch((e: Error) => setError(e.message));
  }, []);
  const byId = useMemo(() => Object.fromEntries(places.map((p) => [p.id, p])), [places]);
  const label = (id: string) => place(byId[id]?.name, id);
  useEffect(() => { if (me?.village_id && !pickup) setPickup(me.village_id); }, [me, pickup]);
  useEffect(() => { setPickupText(pickup && byId[pickup] ? label(pickup) : ""); },
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [pickup, byId]);
  useEffect(() => setQuote(null), [pickup, drop, qty]);   // any change: ask for the price again

  const pickups = places.filter((p) => p.type !== "mandi");
  const mandis = places.filter((p) => p.type === "mandi").sort((a, b) => label(a.id).localeCompare(label(b.id)));

  const getPrice = async () => {
    setBusy("quote");
    setError(null);
    try { setQuote(await v2.quote({ pickup_id: pickup, drop_id: drop, quantity_qtl: qty })); }
    catch (e) { setError((e as Error).message); }
    finally { setBusy(null); }
  };
  /** Voice: put what was heard into the form; when everything is there, get the price and say it. */
  const onVoice = useCallback(async (v: V2Voice) => {
    const p = v.from_id ?? pickup, d = v.to_id ?? drop, q = v.quantity_qtl ?? qty;
    if (v.from_id) setPickup(v.from_id);
    if (v.to_id) setDrop(v.to_id);
    if (v.item) setItem(v.item);
    if (v.quantity_qtl) setQty(Math.min(40, v.quantity_qtl));
    if (v.when) setReady(v.when);
    if (!v.to_id || !v.quantity_qtl) return;
    if (q > 40) return "40 क्विंटल से ज़्यादा एक गाड़ी में नहीं जाता।";
    try {
      const b = await v2.quote({ pickup_id: p, drop_id: d, quantity_qtl: q });
      setQuote(b);
      return `कीमत ${sayRs(b.price_rs)}। बुक करने के लिए हरा बटन दबाएँ।`;
    } catch (e) {
      setError((e as Error).message);
    }
  }, [pickup, drop, qty]);

  const confirm = async () => {
    if (!me) return;
    setBusy("confirm");
    setError(null);
    try {
      const x = await v2.postLoad({ farmer_id: me.id, pickup_id: pickup, drop_id: drop, item, quantity_qtl: qty, ready_at: ready });
      router.replace(`/v2/farmer/load/${x.id}`);
    } catch (e) {
      setError((e as Error).message);
      setBusy(null);
    }
  };

  return (
    <Shell title="माल भेजें · Send goods" me={me} back="/v2/farmer">
      {me && (
        <VoiceBox mode="farmer" userId={me.id} onResult={onVoice} autoStart={autoVoice}
          example="जलसू से मुहाना मंडी 12 क्विंटल प्याज़, कल सुबह" />
      )}
      <div className="v2-card">
        <label className="v2-field">
          <span>📍 कहाँ से · Pickup</span>
          <input list="v2-pickups" value={pickupText} onChange={(e) => {
            setPickupText(e.target.value);
            const hit = pickups.find((p) => label(p.id) === e.target.value);
            if (hit) setPickup(hit.id);
          }} />
          <datalist id="v2-pickups">{pickups.map((p) => <option key={p.id} value={label(p.id)} />)}</datalist>
        </label>
        <label className="v2-field">
          <span>🏪 कहाँ तक (मंडी) · Drop (mandi)</span>
          <select value={drop} onChange={(e) => setDrop(e.target.value)}>
            {mandis.map((m) => <option key={m.id} value={m.id}>{label(m.id)}</option>)}
          </select>
        </label>
        <label className="v2-field">
          <span>🌾 क्या भेजना है · What</span>
          <select value={item} onChange={(e) => setItem(e.target.value)}>
            <optgroup label="फसल · Crops">{items.crops.map((c) => <option key={c} value={c}>{itemName(c)}</option>)}</optgroup>
            <optgroup label="सामान · Goods">{items.goods.map((c) => <option key={c} value={c}>{itemName(c)}</option>)}</optgroup>
          </select>
        </label>
        <div className="v2-field">
          <span>⚖️ कितना (क्विंटल) · Quantity (qtl)</span>
          <div className="v2-stepper">
            {QTY_STEPS.slice(0, 2).map((d) => <button key={d} type="button" onClick={() => setQty((q) => Math.max(1, q + d))}>{d}</button>)}
            <input type="number" min={1} max={40} step={0.5} value={qty} aria-label="Quantity in quintals"
              onChange={(e) => setQty(Number(e.target.value) || 0)} />
            {QTY_STEPS.slice(2).map((d) => <button key={d} type="button" onClick={() => setQty((q) => Math.min(40, q + d))}>+{d}</button>)}
          </div>
          <small className="v2-muted">ज़्यादा से ज़्यादा 40 qtl एक गाड़ी में · Max 40 qtl in one vehicle</small>
        </div>
        <label className="v2-field">
          <span>⏰ कब तैयार · Ready at</span>
          <input type="datetime-local" value={ready} onChange={(e) => setReady(e.target.value)} />
        </label>
        {!quote && (
          <button className="v2-btn" onClick={getPrice} disabled={busy !== null || !pickup || !drop || qty <= 0 || qty > 40}>
            {busy === "quote" ? "…" : "💰 कीमत देखें · See price"}
          </button>
        )}
      </div>

      {error && <p className="v2-error" role="alert">{error}</p>}

      {quote && (
        <>
          <div className="v2-card v2-pricecard">
            <div className="v2-muted">आपकी कीमत · Your price</div>
            <div className="v2-price">{rs(quote.price_rs)}</div>
            <div className="v2-muted">
              {itemName(item)} · {qty} qtl · {label(pickup)} → {label(drop)} · {quote.km} km · {VEHICLE[quote.vehicle_type] ?? quote.vehicle_type}
            </div>
            {quote.min_fare_applied && <p className="v2-note">न्यूनतम किराया ₹{quote.min_fare_rs} · Minimum fare</p>}
            <SpeakButton text={v2PriceText({ qtl: qty, item, from: label(pickup), to: label(drop), km: quote.km, vehicle: quote.vehicle_type, priceRs: quote.price_rs })} />
          </div>
          <PriceBreakdown b={quote} />
          <p className="v2-lead">क्या बुक करें? · Book this?</p>
          <div className="v2-two">
            <button className="v2-btn" onClick={confirm} disabled={busy !== null}>
              {busy === "confirm" ? "…" : `✓ हाँ, बुक करें · Yes, book ${rs(quote.price_rs)}`}
            </button>
            <button className="v2-btn v2-btn-plain" onClick={() => setQuote(null)} disabled={busy !== null}>
              ✕ नहीं, बदलें · No, change
            </button>
          </div>
        </>
      )}
    </Shell>
  );
}
