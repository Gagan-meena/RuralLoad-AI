"use client";
// S4 rider screens (one page, three tabs):
//   🔍 लोड खोजें        open loads on a map + list, nearest to my village first; tap -> route; ✓ स्वीकार करें
//   🛣️ मैं ___ जा रहा हूँ  from / to / when / free space -> POST /v2/rides -> loads along the way (≤ 15 km detour)
//   🚚 मेरी ट्रिप        my accepted loads: ▶ start, 📞 farmer, cancel (15 min), ✓ delivered, rate the farmer
// First come, first served: if another rider was faster the accept returns 409 and the list refreshes.
// S5: 🔊 on offer and trip cards, 🎤 in "मैं जा रहा हूँ", simulated position + map on the started trip.
// S6: the cards and the form live in components/v2/RideParts.tsx (also used by /v2/farmer/empty);
// ?tab=trips&got=<id> opens My trip with a "load is yours" note (after accepting from the farmer page).
import Link from "next/link";
import { useCallback, useEffect, useMemo, useState } from "react";
import { acceptLoad, GoingForm, OfferCard, TripCard, V2Map } from "@/components/v2/RideParts";
import ForecastCard from "@/components/v2/ForecastCard";
import Shell, { useMe } from "@/components/v2/Shell";
import { place, v2, VEHICLE, type V2Load, type V2Place, type V2Ride } from "@/lib/v2";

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
  useEffect(() => {
    const q = new URLSearchParams(window.location.search);
    const t = q.get("tab");
    if (t === "find" || t === "going" || t === "trips") setTab(t);
    if (q.get("got")) setNotice(`✓ लोड #${q.get("got")} आपका हुआ · Load ${q.get("got")} is yours`);
  }, []);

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
    setBusy(`acc${x.id}`);
    setError(null);
    try {
      await acceptLoad(me, x);
      setNotice(`✓ लोड #${x.id} आपका हुआ – मेरी ट्रिप में देखें · Load is yours – see My trip`);
      setSelected(null);
      setTab("trips");
    } catch (e) {
      setError((e as Error).message);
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

      {tab === "find" && <ForecastCard who="rider" />}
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
