"use client";
// Solo vs FCFS vs Optimized on the same day (GET /compare/{day}). Numbers are measured, never assumed.
import { useEffect, useState } from "react";
import { compareMethods, pct, rs, type CompareRow } from "@/lib/api";

const LABEL: Record<string, string> = {
  solo: "Solo (cheapest vehicle)",
  fcfs: "FCFS",
  ortools: "Optimized",
  ortools_no_return_loads: "Optimized, no return loads",
};

export default function CompareTable({ day }: { day: string }) {
  const [rows, setRows] = useState<CompareRow[] | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => setRows(null), [day]); // results belong to one day

  const run = async () => {
    setBusy(true);
    setError(null);
    try {
      setRows(await compareMethods(day));
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const main = rows?.filter((r) => r.method !== "ortools_no_return_loads") ?? [];
  const solo = rows?.find((r) => r.method === "solo");
  const opt = rows?.find((r) => r.method === "ortools");
  const eff = opt?.return_load_effect;
  const best = (key: "cost_per_quintal_rs" | "empty_share", lowIsGood = true) => {
    const vals = main.map((r) => r[key] ?? Infinity);
    return lowIsGood ? Math.min(...vals) : Math.max(...vals);
  };
  const saving =
    solo?.cost_per_quintal_rs && opt?.cost_per_quintal_rs
      ? 1 - opt.cost_per_quintal_rs / solo.cost_per_quintal_rs
      : null;

  return (
    <div className="card compare">
      <div className="compare-head">
        <b>Compare methods</b>
        <button className="secondary" onClick={run} disabled={busy || !day}>
          {busy ? "Running all methods… (~15 s)" : rows ? "Run again" : "Compare all methods"}
        </button>
      </div>
      {error && <div className="error-text">{error}</div>}
      {rows && (
        <>
          <div className="table-scroll">
            <table>
              <thead>
                <tr>
                  <th>Method</th><th>₹/qtl</th><th>Util.</th><th>Empty</th><th>Veh.</th><th>Served</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((r) => (
                  <tr key={r.method} className={r.method === "ortools_no_return_loads" ? "dim" : ""}>
                    <td>{LABEL[r.method] ?? r.method}</td>
                    <td className={r.method !== "ortools_no_return_loads" && r.cost_per_quintal_rs === best("cost_per_quintal_rs") ? "best" : ""}>
                      {rs(r.cost_per_quintal_rs)}
                    </td>
                    <td>{pct(r.utilization)}</td>
                    <td className={r.method !== "ortools_no_return_loads" && r.empty_share === best("empty_share") ? "best" : ""}>
                      {pct(r.empty_share)}
                    </td>
                    <td>{r.vehicles_used}</td>
                    <td>{r.served}/{r.requests}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {saving != null && (
            <p className="compare-note">
              Optimized costs <b>{Math.round(saving * 100)}% less per quintal</b> than everyone booking alone on {day}.
            </p>
          )}
          {eff && (
            <p className="compare-note">
              Return loads: carried {eff.return_loads_served} on shared trips for <b>{rs(eff.extra_cost_rs)}</b> extra,
              vs {rs(eff.separate_trips_cost_rs)} as separate trips.
            </p>
          )}
          <p className="muted small">Synthetic data, straight-line distances, 5 s solver limit.</p>
        </>
      )}
    </div>
  );
}
