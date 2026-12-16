"use client";
// "कीमत कैसे बनी · How was this calculated" for the simple pricing (S2 rule).
import { rs, VEHICLE, type V2Breakdown } from "@/lib/v2";

export default function PriceBreakdown({ b, open = false }: { b: V2Breakdown; open?: boolean }) {
  const row = (label: string, value: string, cls = "") => (
    <div className={`v2-bk ${cls}`}><span>{label}</span><span>{value}</span></div>
  );
  return (
    <details className="v2-card v2-bkcard" open={open}>
      <summary><b>कीमत कैसे बनी? · How was this calculated?</b></summary>
      <p className="v2-muted">
        पिकअप से मंडी तक {b.km} km, {VEHICLE[b.vehicle_type] ?? b.vehicle_type} ({b.vehicle_capacity_qtl} qtl) – आपके {b.quantity_qtl} qtl के लिए सबसे छोटी गाड़ी ·
        Pickup to drop only, on the smallest vehicle that fits.
      </p>
      {row("दूरी · Distance", `${b.km} km · ~${b.minutes} min`)}
      {row("ईंधन · Fuel", rs(b.fuel_rs))}
      {row("ड्राइवर का समय · Driver time", rs(b.driver_time_rs))}
      {row("गाड़ी की घिसाई · Wear", rs(b.wear_rs))}
      {b.min_fare_top_up_rs > 0 && row(`न्यूनतम किराया ₹${b.min_fare_rs} · Minimum fare top-up`, rs(b.min_fare_top_up_rs))}
      {row("= ड्राइवर को · Driver gets", rs(b.driver_gets_rs), "sum")}
      {row(`+ प्लेटफ़ॉर्म शुल्क · Platform fee (${b.margin_pct}%)`, rs(b.platform_fee_rs))}
      {row("= आपकी कीमत · Your price", rs(b.price_rs), "total")}
    </details>
  );
}
