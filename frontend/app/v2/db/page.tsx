"use client";
// S2 database check (moved from /v2 in S3): pick a user -> roles -> "my loads" (farmer) and/or
// "open loads" (rider), straight from /v2. Plain on purpose.
import { useEffect, useState } from "react";
import { API } from "@/lib/api";
import { v2, type V2Load, type V2User } from "@/lib/v2";

function LoadTable({ rows }: { rows: V2Load[] }) {
  if (!rows.length) return <p>कोई लोड नहीं · No loads</p>;
  return (
    <table border={1} cellPadding={4} style={{ borderCollapse: "collapse", fontSize: 14 }}>
      <thead>
        <tr><th>#</th><th>Item</th><th>qtl</th><th>From → To</th><th>km · vehicle</th><th>Price</th><th>Ready</th><th>Status</th><th>Farmer / rider</th></tr>
      </thead>
      <tbody>
        {rows.map((x) => (
          <tr key={x.id}>
            <td>{x.id}</td><td>{x.item}</td><td>{x.quantity_qtl}</td><td>{x.pickup} → {x.drop}</td>
            <td>{x.breakdown ? `${x.breakdown.km} km · ${x.breakdown.vehicle_type}` : "–"}</td>
            <td>₹{x.price_rs?.toLocaleString("en-IN") ?? "–"}{x.breakdown?.min_fare_applied ? " (min)" : ""}</td>
            <td>{x.ready_at.replace("T", " ").slice(0, 16)}</td><td>{x.status}</td>
            <td>{x.farmer_name}{x.rider ? ` / ${x.rider.name} 📞 ${x.rider.phone}` : ""}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

export default function DbCheck() {
  const [users, setUsers] = useState<V2User[]>([]);
  const [phone, setPhone] = useState("");
  const [me, setMe] = useState<V2User | null>(null);
  const [mine, setMine] = useState<V2Load[] | null>(null);
  const [open, setOpen] = useState<V2Load[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => { v2.users().then(setUsers).catch((e: Error) => setError(e.message)); }, []);
  useEffect(() => {
    if (!phone) return;
    setError(null);
    (async () => {
      try {
        const u = await v2.login(phone);
        setMe(u);
        setMine(u.roles.includes("farmer") ? await v2.myLoads(u.id) : null);
        setOpen(u.roles.includes("rider") ? await fetch(`${API}/v2/loads/open`).then((r) => r.json()) : null);
      } catch (e) {
        setError((e as Error).message);
      }
    })();
  }, [phone]);

  return (
    <main style={{ padding: 16, fontFamily: "system-ui, sans-serif" }}>
      <h1>RuralLoad v2 – database check</h1>
      <p>Demo data (synthetic) from SQLite <code>data/app.db</code> via <code>{API}/v2</code>. The app itself is at <a href="/v2">/v2</a>.</p>
      <label>
        User:{" "}
        <select value={phone} onChange={(e) => setPhone(e.target.value)}>
          <option value="">– choose a user –</option>
          {users.map((u) => <option key={u.id} value={u.phone}>{u.name} · {u.roles.join(" + ")} · {u.phone}</option>)}
        </select>
      </label>
      {error && <p style={{ color: "crimson" }}>{error}</p>}
      {me && (
        <section>
          <h2>{me.name}</h2>
          <p>
            Roles: <b>{me.roles.join(", ")}</b> · Village: {me.village ?? "–"} · Phone: {me.phone}
            {me.vehicles.length > 0 && <> · Vehicle: {me.vehicles.map((v) => `${v.type} ${v.capacity_qtl} qtl (#${v.id})`).join(", ")}</>}
          </p>
          {mine && (<><h3>मेरे लोड · My loads (farmer)</h3><LoadTable rows={mine} /></>)}
          {open && (<><h3>खुले लोड · Open loads (rider)</h3><LoadTable rows={open} /></>)}
        </section>
      )}
    </main>
  );
}
