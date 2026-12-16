"use client";
// Split-screen demo for the video / jury: two phones side by side in one window (each an iframe with its own
// demo login, see session in lib/v2.ts) + the demo speed switch for the simulated tracking.
// /v2/demo?left=9000000002&right=9000000009 (defaults: farmer Prakash Kumawat, rider Kailash Jat).
import { useEffect, useState } from "react";
import { SPEED_KEY } from "@/lib/v2";

const SPEEDS = [10, 30, 60];

export default function Demo() {
  const [phones, setPhones] = useState<{ left: string; right: string } | null>(null);
  const [speed, setSpeed] = useState(10);
  useEffect(() => {
    const q = new URLSearchParams(window.location.search);
    setPhones({ left: q.get("left") ?? "9000000002", right: q.get("right") ?? "9000000009" });
    setSpeed(Number(localStorage.getItem(SPEED_KEY)) || 10);
  }, []);
  const pick = (s: number) => { setSpeed(s); localStorage.setItem(SPEED_KEY, String(s)); };
  if (!phones) return null;
  return (
    <div className="demo">
      <header className="demo-head">
        <div>
          <b>🚜 RuralLoad AI</b>
          <span>गाँव का माल, खाली जाती गाड़ी में · Rural loads, in vehicles already going that way</span>
        </div>
        <div className="demo-speed" role="group" aria-label="Demo speed">
          <small>ट्रैकिंग गति · Tracking speed</small>
          {SPEEDS.map((s) => (
            <button key={s} className={speed === s ? "on" : ""} onClick={() => pick(s)}>{s}×</button>
          ))}
        </div>
      </header>
      <main className="demo-phones">
        <figure>
          <figcaption>🌾 किसान · Farmer</figcaption>
          <iframe name={`rl-as-${phones.left}`} src="/v2/farmer" title="Farmer phone" />
        </figure>
        <figure>
          <figcaption>🚚 राइडर · Rider</figcaption>
          <iframe name={`rl-as-${phones.right}`} src="/v2/rider" title="Rider phone" />
        </figure>
      </main>
      <footer className="demo-foot">डेमो डेटा: यूज़र, गाड़ियाँ, बुकिंग नकली (synthetic) · जगहें असली (PMGSY) · मंडी आवक असली (CEDA) + नकली हाल के हफ़्ते</footer>
    </div>
  );
}
