"use client";
// S3 login (demo: phone only, no OTP). Type a phone or tap a demo user. Someone with both roles picks
// किसान (send goods) or राइडर (find loads). The S2 database check page moved to /v2/db.
// S6: role picker also offers "मेरी गाड़ी खाली जा रही है"; "डेमो फिर से शुरू करें" re-seeds the demo DB (2 taps).
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import Shell from "@/components/v2/Shell";
import { session, v2, type V2User } from "@/lib/v2";

export default function Login() {
  const router = useRouter();
  const [users, setUsers] = useState<V2User[]>([]);
  const [phone, setPhone] = useState("");
  const [me, setMe] = useState<V2User | null>(null);   // logged in with both roles: pick one
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => { v2.users().then(setUsers).catch((e: Error) => setError(e.message)); }, []);

  const go = (u: V2User, role: "farmer" | "rider") => router.push(role === "farmer" ? "/v2/farmer" : "/v2/rider");
  const login = async (p: string) => {
    setBusy(true);
    setError(null);
    try {
      const u = await v2.login(p.replace(/\D/g, ""));
      session.set(u.phone);
      if (u.roles.length > 1) setMe(u);
      else go(u, u.roles[0] as "farmer" | "rider");
    } catch (e) {
      setError((e as Error).message === "No user with this phone" ? "इस नंबर से कोई यूज़र नहीं · No user with this phone" : (e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  if (me) {
    return (
      <Shell title="आप क्या करना चाहते हैं?" me={me}>
        <p className="v2-lead">नमस्ते {me.name} · What do you want to do?</p>
        <button className="v2-tile" onClick={() => go(me, "farmer")}>
          <span className="v2-tile-icon">🌾</span><b>माल भेजें</b><small>किसान · Send goods (farmer)</small>
        </button>
        {me.vehicles.length > 0 && (
          <button className="v2-tile" onClick={() => router.push("/v2/farmer/empty")}>
            <span className="v2-tile-icon">🛣️</span><b>मेरी गाड़ी खाली जा रही है</b><small>My vehicle is going empty – loads on the way</small>
          </button>
        )}
        <button className="v2-tile" onClick={() => go(me, "rider")}>
          <span className="v2-tile-icon">🚚</span><b>लोड खोजें</b><small>राइडर · Find loads (rider)</small>
        </button>
      </Shell>
    );
  }

  const tile = (u: V2User) => (
    <li key={u.id}>
      <button className="v2-user" onClick={() => login(u.phone)} disabled={busy}>
        <b>{u.name}</b>
        <small>{u.roles.map((r) => (r === "farmer" ? "किसान" : "राइडर")).join(" + ")} · {u.village?.replace(/ \(.*\)$/, "") ?? ""} · {u.phone}</small>
      </button>
    </li>
  );
  return (
    <Shell title="RuralLoad · गाड़ी बुक करें">
      <form className="v2-card" onSubmit={(e) => { e.preventDefault(); login(phone); }}>
        <label className="v2-field">
          <span>मोबाइल नंबर · Mobile number</span>
          <input inputMode="numeric" autoComplete="tel" placeholder="90000 000xx" value={phone}
            onChange={(e) => setPhone(e.target.value)} />
        </label>
        <button className="v2-btn" disabled={busy || phone.replace(/\D/g, "").length < 10}>
          {busy ? "…" : "आगे बढ़ें · Continue"}
        </button>
        <p className="v2-note">डेमो: OTP नहीं · Demo: no OTP</p>
      </form>
      {error && <p className="v2-error" role="alert">{error}</p>}
      <h2 className="v2-h2">या डेमो यूज़र चुनें · Or pick a demo user</h2>
      <h3 className="v2-h3">🌾 किसान · Farmers</h3>
      <ul className="v2-users">{users.filter((u) => u.roles.includes("farmer")).map(tile)}</ul>
      <h3 className="v2-h3">🚚 राइडर · Riders</h3>
      <ul className="v2-users">{users.filter((u) => u.roles.join() === "rider").map(tile)}</ul>
      <DemoReset onDone={() => v2.users().then(setUsers)} />
    </Shell>
  );
}

/** "डेमो फिर से शुरू करें": two taps (ask, then confirm) -> POST /v2/demo/reset -> 12 open loads again. */
function DemoReset({ onDone }: { onDone: () => void }) {
  const [step, setStep] = useState<"idle" | "ask" | "busy" | "done">("idle");
  const [msg, setMsg] = useState<string | null>(null);
  const run = async () => {
    setStep("busy");
    setMsg(null);
    try {
      const c = await v2.resetDemo();
      session.clear();
      setMsg(`✓ डेमो फिर से शुरू · Demo reset: ${c.users} users, ${c.vehicles} vehicles, ${c.open_loads} open loads`);
      setStep("done");
      onDone();
    } catch (e) {
      setMsg((e as Error).message);
      setStep("idle");
    }
  };
  return (
    <div className="v2-reset">
      {step === "ask" ? (
        <div className="v2-card">
          <b>सारे बुकिंग, ट्रिप और रेटिंग मिट जाएँगे · All bookings, trips and ratings will be deleted</b>
          <span className="v2-muted">फिर 12 नए खुले लोड · Then 12 fresh open loads (synthetic demo data)</span>
          <div className="v2-two">
            <button className="v2-btn v2-btn-danger" onClick={run}>हाँ, मिटाएँ · Yes, reset</button>
            <button className="v2-btn v2-btn-plain" onClick={() => setStep("idle")}>नहीं · No</button>
          </div>
        </div>
      ) : (
        <button className="v2-link v2-reset-link" onClick={() => setStep("ask")} disabled={step === "busy"}>
          {step === "busy" ? "…" : "↺ डेमो फिर से शुरू करें · Reset demo data"}
        </button>
      )}
      {msg && <p className={step === "done" ? "v2-ok" : "v2-error"} role="status">{msg}</p>}
    </div>
  );
}
