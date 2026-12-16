"use client";
// S3 farmer home: big "🎤 बोलकर बुक करें" (S5, opens the form listening) and "माल भेजें" buttons;
// S6: a farmer who owns a vehicle also gets "🚚 मेरी गाड़ी खाली जा रही है" and their trips as driver + my loads with their status (refreshed every 5 s).
import Link from "next/link";
import { useEffect, useState } from "react";
import ForecastCard from "@/components/v2/ForecastCard";
import Shell, { useMe } from "@/components/v2/Shell";
import { itemName, place, rs, STATUS, v2, VEHICLE, when, type V2Load } from "@/lib/v2";

export default function FarmerHome() {
  const { me } = useMe("farmer");
  const [loads, setLoads] = useState<V2Load[] | null>(null);
  const [driving, setDriving] = useState(0);   // loads I carry (accepted or started) with my own vehicle
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!me) return;
    let stop = false;
    const tick = () => v2.myLoads(me.id)
      .then((ls) => {
        if (stop) return;
        setLoads(ls.filter((x) => x.farmer_id === me.id));
        setDriving(ls.filter((x) => x.rider_id === me.id && (x.status === "accepted" || x.status === "started")).length);
      })
      .catch((e: Error) => !stop && setError(e.message));
    tick();
    const id = setInterval(tick, 5000);
    return () => { stop = true; clearInterval(id); };
  }, [me]);

  return (
    <Shell title="किसान · Farmer" me={me}>
      <Link href="/v2/farmer/new?voice=1" className="v2-btn v2-btn-big v2-btn-mic">🎤 बोलकर बुक करें · Book by voice</Link>
      <Link href="/v2/farmer/new" className="v2-btn v2-btn-big">📦 माल भेजें · Send goods</Link>
      {me && me.vehicles.length > 0 && (
        <Link href="/v2/farmer/empty" className="v2-card v2-empty-cta">
          <span className="v2-empty-cta-icon" aria-hidden>🚚</span>
          <span>
            <b>मेरी गाड़ी खाली जा रही है</b>
            <small>My vehicle is going empty · रास्ते के लोड लेकर कमाएँ · earn on the way</small>
            <small className="v2-muted">{me.vehicles.map((v) => `${VEHICLE[v.type] ?? v.type} · ${v.capacity_qtl} qtl`).join(", ")}</small>
          </span>
        </Link>
      )}
      {driving > 0 && (
        <Link href="/v2/rider?tab=trips" className="v2-ok v2-drive-note">🚚 आप {driving} लोड ले जा रहे हैं – मेरी ट्रिप खोलें · You are carrying {driving} load(s) – open My trip</Link>
      )}
      {me?.roles.includes("rider") && <Link href="/v2/rider" className="v2-link">🔍 सारे खुले लोड देखें (राइडर मोड) · All open loads (rider mode)</Link>}
      <ForecastCard who="farmer" />
      <h2 className="v2-h2">मेरे लोड · My loads</h2>
      {error && <p className="v2-error">{error}</p>}
      {loads && loads.length === 0 && <p className="v2-empty">अभी कोई लोड नहीं · No loads yet</p>}
      <ul className="v2-list">
        {loads?.map((x) => (
          <li key={x.id}>
            <Link href={`/v2/farmer/load/${x.id}`} className="v2-loadcard">
              <div className="v2-row">
                <b>{itemName(x.item)} · {x.quantity_qtl} qtl</b>
                <span className={`v2-chip ${x.status}`}>{STATUS[x.status][0]}</span>
              </div>
              <div className="v2-muted">{place(x.pickup, x.pickup_id)} → {place(x.drop, x.drop_id)}</div>
              <div className="v2-row">
                <span className="v2-muted">तैयार · Ready {when(x.ready_at)}</span>
                <b className="v2-price-sm">{rs(x.price_rs)}</b>
              </div>
            </Link>
          </li>
        ))}
      </ul>
    </Shell>
  );
}
