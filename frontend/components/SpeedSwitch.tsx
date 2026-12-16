"use client";
// Demo speed of the simulated truck (no GPS): ×10 / ×30 / ×60, drawn over the map.
import { setDemoSpeed, type TripPosition } from "@/lib/api";

export default function SpeedSwitch({ pos, userId, onChange }: {
  pos: TripPosition; userId: string; onChange: (p: TripPosition) => void;
}) {
  return (
    <div className="speed-switch" role="group" aria-label="Demo speed">
      <span>डेमो गति · Demo speed</span>
      {pos.speed_options.map((x) => (
        <button key={x} className={x === pos.demo_speedup ? "on" : ""} aria-pressed={x === pos.demo_speedup}
          onClick={async () => onChange(await setDemoSpeed(pos.trip_id, userId, x))}>
          ×{x}
        </button>
      ))}
    </div>
  );
}
