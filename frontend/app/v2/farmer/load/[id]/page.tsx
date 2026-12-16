"use client";
// S3 load status for the farmer: ड्राइवर ढूँढ रहे हैं… -> ड्राइवर मिल गया (name, phone, vehicle, rating; cancel
// within 15 min) -> रास्ते में -> पहुँच गया -> rate the driver (1-5 stars + comment). Polls every 3 s.
// S5: map with the vehicle (SIMULATED tracking, no GPS) + "📍 गाड़ी कहाँ है?" card; 🔊 on the driver and
// where cards; "ड्राइवर मिल गया" is read out by itself when it happens (toggle "अपने-आप बोलें", saved).
import dynamic from "next/dynamic";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";
import SpeakButton from "@/components/SpeakButton";
import PriceBreakdown from "@/components/v2/PriceBreakdown";
import Shell, { useMe } from "@/components/v2/Shell";
import { leftLabel, useSecondsLeft } from "@/lib/countdown";
import { driverFoundText, speak, v2WhereText } from "@/lib/speech";
import { itemName, place, rs, STATUS, v2, VEHICLE, when, type V2Load, type V2Status, type V2Track } from "@/lib/v2";

const V2Map = dynamic(() => import("@/components/v2/V2Map"), { ssr: false, loading: () => <div className="v2-map v2-map-loading">नक्शा…</div> });
const AUTO_KEY = "rl_v2_autospeak";
const PHASE: Record<string, string> = {
  waiting: "ड्राइवर ने अभी यात्रा शुरू नहीं की · Not started yet",
  to_pickup: "🚚 आपकी ओर आ रही है · Coming to you",
  to_drop: "🚚 माल मंडी जा रहा है · Going to the mandi",
  at_drop: "📍 मंडी पहुँच गई · At the mandi",
  delivered: "✓ पहुँच गया · Delivered",
};

const STEPS: V2Status[] = ["open", "accepted", "started", "delivered"];
const POLL_MS = 3000;

export default function LoadStatus() {
  const { id } = useParams<{ id: string }>();
  const { me } = useMe("farmer");
  const [x, setX] = useState<V2Load | null>(null);
  const [cancelBy, setCancelBy] = useState<number | null>(null);
  const left = useSecondsLeft(cancelBy);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [stars, setStars] = useState(0);
  const [comment, setComment] = useState("");
  const done = useRef(false);
  const [track, setTrack] = useState<V2Track | null>(null);
  const [auto, setAuto] = useState(true);
  const prevStatus = useRef<V2Status | null>(null);
  useEffect(() => { setAuto(localStorage.getItem(AUTO_KEY) !== "0"); }, []);

  const refresh = useCallback(async () => {
    if (!me) return;
    try {
      const l = await v2.load(Number(id), me.id);
      setX(l);
      setTrack(l.status === "accepted" || l.status === "started" || l.status === "delivered" ? await v2.track(l.id, me.id) : null);
      if (prevStatus.current === "open" && l.status === "accepted" && l.rider && localStorage.getItem(AUTO_KEY) !== "0") {
        speak(foundText(l));
      }
      prevStatus.current = l.status;
      setCancelBy(l.status === "accepted" && l.cancel_left_s != null ? Date.now() + l.cancel_left_s * 1000 : null);
      done.current = l.status === "cancelled" || (l.status === "delivered" && l.my_rating != null);
    } catch (e) {
      setError((e as Error).message);
    }
  }, [id, me]);
  useEffect(() => {
    refresh();
    const t = setInterval(() => { if (!done.current) refresh(); }, POLL_MS);
    return () => clearInterval(t);
  }, [refresh]);

  const act = async (kind: "cancel" | "rate") => {
    if (!me || !x) return;
    setBusy(kind);
    setError(null);
    try {
      if (kind === "cancel") await v2.cancel(x.id, me.id);
      else await v2.rate({ load_id: x.id, from_user: me.id, stars, comment: comment || undefined });
      await refresh();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(null);
    }
  };

  const step = x ? STEPS.indexOf(x.status) : -1;
  const where = x && track?.phase
    ? v2WhereText({ phase: track.phase, kmLeft: track.km_left, etaMin: track.eta_min, drop: place(x.drop, x.drop_id), who: "farmer" })
    : "";
  return (
    <Shell title={`लोड #${id} · Load`} me={me} back="/v2/farmer">
      {!x && !error && <p className="v2-empty">…</p>}
      {error && <p className="v2-error" role="alert">{error}</p>}
      {x && (
        <>
          <div className="v2-card">
            <div className="v2-row">
              <b>{itemName(x.item)} · {x.quantity_qtl} qtl</b>
              <b className="v2-price-sm">{rs(x.price_rs)}</b>
            </div>
            <div className="v2-muted">{place(x.pickup, x.pickup_id)} → {place(x.drop, x.drop_id)}</div>
            <div className="v2-muted">तैयार · Ready {when(x.ready_at)}</div>
          </div>

          {x.status === "cancelled" ? (
            <div className="v2-card v2-status cancelled"><b>✕ {STATUS.cancelled[0]} · {STATUS.cancelled[1]}</b></div>
          ) : (
            <ol className="v2-steps" aria-label="Status">
              {STEPS.map((s, i) => (
                <li key={s} className={i < step ? "done" : i === step ? "now" : ""}>
                  <span>{i < step ? "✓" : i + 1}</span>{STATUS[s][0]}<small>{STATUS[s][1]}</small>
                </li>
              ))}
            </ol>
          )}

          {x.status === "open" && (
            <div className="v2-card v2-status open" role="status">
              <div className="v2-pulse" aria-hidden />
              <b>ड्राइवर ढूँढ रहे हैं… · Looking for a driver…</b>
              <p className="v2-muted">पास के राइडर आपका लोड देख रहे हैं; जो पहले स्वीकार करेगा, वही आएगा · Nearby riders see your load; the first to accept gets it.</p>
              <button className="v2-btn v2-btn-plain" onClick={() => act("cancel")} disabled={busy !== null}>
                {busy === "cancel" ? "…" : "रद्द करें (मुफ़्त) · Cancel (free)"}
              </button>
            </div>
          )}

          {x.rider && x.status !== "open" && x.status !== "cancelled" && (
            <div className="v2-card v2-status found" role="status">
              <div className="v2-muted">
                {x.status === "accepted" ? "✓ ड्राइवर मिल गया · Driver found"
                  : x.status === "started" ? `🚚 रास्ते में · On the way (${when(x.started_at)})`
                    : `✓ पहुँच गया · Delivered (${when(x.delivered_at)})`}
              </div>
              <div className="v2-driver">{x.rider.name}</div>
              {x.vehicle && <div>{VEHICLE[x.vehicle.type] ?? x.vehicle.type} · {x.vehicle.capacity_qtl} qtl</div>}
              <div>रेटिंग · Rating: {x.rider.rating_avg ? `★ ${x.rider.rating_avg} (${x.rider.rating_count})` : "नया ड्राइवर · New driver"}</div>
              {x.status !== "delivered" && <a className="v2-btn v2-call" href={`tel:${x.rider.phone}`}>📞 {x.rider.phone}</a>}
              {x.status === "accepted" && <SpeakButton text={foundText(x)} />}
              {x.status === "accepted" && (
                <label className="v2-check">
                  <input type="checkbox" checked={auto} onChange={(e) => { setAuto(e.target.checked); localStorage.setItem(AUTO_KEY, e.target.checked ? "1" : "0"); }} />
                  अपने-आप बोलें · Read out by itself
                </label>
              )}
              {x.status === "accepted" && left != null && left > 0 && (
                <button className="v2-btn v2-btn-plain" onClick={() => act("cancel")} disabled={busy !== null}>
                  {busy === "cancel" ? "…" : `रद्द करें (${leftLabel(left)}) · Cancel`}
                </button>
              )}
              {x.status === "accepted" && !(left && left > 0) && (
                <p className="v2-note">रद्द करने का समय निकल गया · Cancel window over (15 min after accept)</p>
              )}
            </div>
          )}

          {track?.phase && track.phase !== "delivered" && (
            <div className="v2-card v2-where" role="status">
              <b>📍 गाड़ी कहाँ है? · Where is it?</b>
              <div>{PHASE[track.phase]}</div>
              {track.phase !== "waiting" && track.phase !== "at_drop" && (
                <div className="v2-where-big">{track.km_left} km · ~{track.eta_min} min</div>
              )}
              {track.phase === "waiting" && <div className="v2-muted">{(track.km_left ?? 0) < 0.5
                ? "ड्राइवर आपके गाँव में ही है · Driver is in your village"
                : `शुरू होने के बाद ~${track.eta_min} min में आपके पास · ~${track.eta_min} min to you after start`}</div>}
              <div className="v2-progress" aria-hidden><i style={{ width: `${Math.round((track.progress ?? 0) * 100)}%` }} /></div>
              <V2Map track={track} />
              <p className="v2-muted">डेमो: नकली ट्रैकिंग (GPS नहीं), {track.speedup}× तेज़ · Demo: simulated tracking, no GPS, {track.speedup}× speed</p>
              <SpeakButton text={where} />
            </div>
          )}

          {x.status === "delivered" && (
            x.my_rating != null ? (
              <div className="v2-card v2-status found"><b>धन्यवाद! आपने {"★".repeat(x.my_rating)} दिए · Thanks for rating</b></div>
            ) : (
              <div className="v2-card">
                <b>ड्राइवर को रेटिंग दें · Rate the driver</b>
                <div className="v2-stars" role="radiogroup" aria-label="Stars">
                  {[1, 2, 3, 4, 5].map((n) => (
                    <button key={n} role="radio" aria-checked={stars === n} className={n <= stars ? "on" : ""}
                      onClick={() => setStars(n)} aria-label={`${n} star`}>★</button>
                  ))}
                </div>
                <input className="v2-input" placeholder="कुछ कहना है? (ज़रूरी नहीं) · Comment (optional)" value={comment}
                  onChange={(e) => setComment(e.target.value)} />
                <button className="v2-btn" onClick={() => act("rate")} disabled={busy !== null || stars === 0}>
                  {busy === "rate" ? "…" : "भेजें · Submit"}
                </button>
              </div>
            )
          )}

          {x.breakdown && <PriceBreakdown b={x.breakdown} />}
          <Link href="/v2/farmer" className="v2-link">← मेरे लोड · My loads</Link>
        </>
      )}
    </Shell>
  );
}

/** What the 🔊 / auto-speak says when the driver is found. */
function foundText(x: V2Load): string {
  return driverFoundText({
    name: x.rider!.name, vehicleType: x.vehicle?.type ?? "", capacityQtl: x.vehicle?.capacity_qtl ?? 0,
    rating: x.rider!.rating_avg, phone: x.rider!.phone,
  });
}
