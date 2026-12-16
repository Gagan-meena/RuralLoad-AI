"use client";
// S3 load status for the farmer: ड्राइवर ढूँढ रहे हैं… -> ड्राइवर मिल गया (name, phone, vehicle, rating; cancel
// within 15 min) -> रास्ते में -> पहुँच गया -> rate the driver (1-5 stars + comment). Polls every 3 s.
import Link from "next/link";
import { useParams } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";
import PriceBreakdown from "@/components/v2/PriceBreakdown";
import Shell, { useMe } from "@/components/v2/Shell";
import { leftLabel, useSecondsLeft } from "@/lib/countdown";
import { itemName, place, rs, STATUS, v2, VEHICLE, when, type V2Load, type V2Status } from "@/lib/v2";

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

  const refresh = useCallback(async () => {
    if (!me) return;
    try {
      const l = await v2.load(Number(id), me.id);
      setX(l);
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
