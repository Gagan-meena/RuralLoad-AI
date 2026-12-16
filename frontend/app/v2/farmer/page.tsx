"use client";
// S3 farmer home: big "🎤 बोलकर बुक करें" (S5, opens the form listening) and "माल भेजें" buttons + my loads with their status (refreshed every 5 s).
import Link from "next/link";
import { useEffect, useState } from "react";
import Shell, { useMe } from "@/components/v2/Shell";
import { itemName, place, rs, STATUS, v2, when, type V2Load } from "@/lib/v2";

export default function FarmerHome() {
  const { me } = useMe("farmer");
  const [loads, setLoads] = useState<V2Load[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!me) return;
    let stop = false;
    const tick = () => v2.myLoads(me.id)
      .then((ls) => { if (!stop) setLoads(ls.filter((x) => x.farmer_id === me.id)); })
      .catch((e: Error) => !stop && setError(e.message));
    tick();
    const id = setInterval(tick, 5000);
    return () => { stop = true; clearInterval(id); };
  }, [me]);

  return (
    <Shell title="किसान · Farmer" me={me}>
      <Link href="/v2/farmer/new?voice=1" className="v2-btn v2-btn-big v2-btn-mic">🎤 बोलकर बुक करें · Book by voice</Link>
      <Link href="/v2/farmer/new" className="v2-btn v2-btn-big">📦 माल भेजें · Send goods</Link>
      {me?.roles.includes("rider") && <Link href="/v2/rider" className="v2-link">🚚 राइडर मोड · Switch to rider</Link>}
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
