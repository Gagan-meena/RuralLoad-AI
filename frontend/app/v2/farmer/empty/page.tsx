"use client";
// S6 "🚚 मेरी गाड़ी खाली जा रही है" for a farmer who owns a vehicle: say where the vehicle is going (form or 🎤)
// -> POST /v2/rides -> other farmers' loads on the way (≤ 15 km detour, own loads hidden) on a map + list
// -> ✓ स्वीकार करें (first come, first served) -> the trip opens in मेरी ट्रिप (/v2/rider?tab=trips).
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useMemo, useState } from "react";
import { acceptLoad, GoingForm, OfferCard, V2Map } from "@/components/v2/RideParts";
import Shell, { useMe } from "@/components/v2/Shell";
import { place, v2, VEHICLE, type V2Load, type V2Place, type V2Ride } from "@/lib/v2";

const POLL_MS = 5000;

export default function EmptyVehicle() {
  const router = useRouter();
  const { me } = useMe("farmer");
  const [places, setPlaces] = useState<V2Place[]>([]);
  const [ride, setRide] = useState<V2Ride | null>(null);
  const [along, setAlong] = useState<V2Load[] | null>(null);
  const [selected, setSelected] = useState<number | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => { v2.places().then(setPlaces).catch((e: Error) => setError(e.message)); }, []);
  const byId = useMemo(() => Object.fromEntries(places.map((p) => [p.id, p])), [places]);
  const at = useCallback((id?: string | null): [number, number] | null => (id && byId[id] ? [byId[id].lat, byId[id].lon] : null), [byId]);

  useEffect(() => {        // loads come and go (others accept them): refresh the list
    if (!ride) return;
    const t = setInterval(() => v2.rideLoads(ride.id).then((r) => setAlong(r.loads)).catch(() => {}), POLL_MS);
    return () => clearInterval(t);
  }, [ride]);

  const accept = async (x: V2Load) => {
    if (!me) return;
    setBusy(`acc${x.id}`);
    setError(null);
    try {
      await acceptLoad(me, x);
      router.push(`/v2/rider?tab=trips&got=${x.id}`);
    } catch (e) {
      setError((e as Error).message);
      setBusy(null);
      if (ride) setAlong((await v2.rideLoads(ride.id)).loads);
    }
  };

  return (
    <Shell title="मेरी गाड़ी खाली जा रही है" me={me} back="/v2/farmer">
      {me && me.vehicles.length === 0 && (
        <p className="v2-error">आपके नाम कोई गाड़ी नहीं · No vehicle registered in your name</p>
      )}
      {me && me.vehicles.length > 0 && (
        <>
          <div className="v2-card v2-empty-intro">
            <b>🚚 {me.vehicles.map((v) => `${VEHICLE[v.type] ?? v.type} · ${v.capacity_qtl} qtl`).join(", ")}</b>
            <span className="v2-muted">
              गाड़ी कहीं जा रही है और जगह खाली है? रास्ते के दूसरे किसानों का माल ले जाकर कमाइए।
              · Going somewhere with free space? Carry other farmers&apos; loads on the way and earn.
            </span>
          </div>
          <GoingForm me={me} places={places} busy={busy !== null} onRide={async (b) => {
            setBusy("ride");
            setError(null);
            try {
              const r = await v2.postRide(b);
              setRide(r);
              setSelected(null);
              setAlong((await v2.rideLoads(r.id)).loads);
            } catch (e) {
              setError((e as Error).message);
            } finally {
              setBusy(null);
            }
          }} />
          {error && <p className="v2-error" role="alert">{error}</p>}
          {ride && (
            <>
              <V2Map loads={along ?? []} home={at(me.village_id)} selected={selected} onSelect={setSelected}
                route={at(ride.from_id) && at(ride.to_id) ? { from: at(ride.from_id)!, to: at(ride.to_id)! } : null} />
              <h2 className="v2-h2">रास्ते में लोड · On your way: {place(ride.from, ride.from_id)} → {place(ride.to, ride.to_id)} ({along?.length ?? "…"})</h2>
              {along?.length === 0 && <p className="v2-empty">इस रास्ते पर अभी कोई लोड नहीं · No load on this route right now</p>}
              <ul className="v2-list">
                {along?.map((x) => (
                  <li key={x.id}>
                    <OfferCard x={x} selected={x.id === selected} busy={busy === `acc${x.id}`} disabled={busy !== null}
                      onSelect={() => setSelected(x.id)} onAccept={() => accept(x)} />
                  </li>
                ))}
              </ul>
            </>
          )}
          <Link href="/v2/rider?tab=trips" className="v2-link">🚚 मेरी ट्रिप · My trips as driver</Link>
        </>
      )}
    </Shell>
  );
}
