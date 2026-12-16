"use client";
// S7a "📈 मंडी में आने वाला माल": next 4 weeks of arrivals per crop at the Jaipur mandis (GET /v2/forecast).
// The model (XGBoost or 4-week average, whichever won the real back-test per crop) is real; the recent weeks
// it starts from are SYNTHETIC (made from real past seasons) because the real CEDA data ends Nov 2025.
import { useEffect, useState } from "react";
import SpeakButton from "@/components/SpeakButton";
import { sayCommodity } from "@/lib/speech";
import { v2, type V2Forecast } from "@/lib/v2";

const LEVEL = {
  busy: ["🔺 ज़्यादा", "Busy"], normal: ["➖ सामान्य", "Normal"], quiet: ["🔻 कम", "Quiet"],
} as const;

export default function ForecastCard({ who }: { who: "farmer" | "rider" }) {
  const [f, setF] = useState<V2Forecast | null>(null);
  useEffect(() => { v2.forecast().then(setF).catch(() => setF(null)); }, []);
  if (!f?.available) return null;
  const busy = f.crops.filter((c) => c.level === "busy").map((c) => sayCommodity(c.crop));
  const quiet = f.crops.filter((c) => c.level === "quiet").map((c) => sayCommodity(c.crop));
  const hint = who === "rider"
    ? (busy.length ? `${busy.join(", ")} की आवक ज़्यादा – मंडी के रास्ते ज़्यादा लोड मिलेंगे।` : "आवक सामान्य रहेगी।")
    : (busy.length ? `${busy.join(", ")} की आवक ज़्यादा – मंडी में भीड़ और गाड़ियों की माँग ज़्यादा, जल्दी बुक करें।` : "आवक सामान्य रहेगी।");
  const wapes = f.crops.map((c) => Math.round(c.model_wape * 100));
  const said = `अगले ${f.weeks} हफ़्ते जयपुर की मंडियों में: ${hint}${quiet.length ? ` ${quiet.join(", ")} की आवक कम।` : ""} यह डेमो अनुमान है।`;
  return (
    <details className="v2-card v2-forecast" open={who === "rider"}>
      <summary>
        <b>📈 मंडी में आने वाला माल · Mandi arrivals, next {f.weeks} weeks</b>
        <span className="v2-ai-tag">AI अनुमान · AI forecast</span>
      </summary>
      <p className="v2-forecast-hint">{hint}</p>
      <ul className="v2-forecast-list">
        {f.crops.map((c) => (
          <li key={c.crop}>
            <span>{sayCommodity(c.crop)} <small>{c.crop}</small></span>
            <span className={`v2-level ${c.level}`}>{LEVEL[c.level][0]} <small>{LEVEL[c.level][1]}</small></span>
            <span className="v2-muted">{c.avg_tonnes_per_week.toLocaleString("en-IN")} t/wk <small>(सामान्य {c.normal_tonnes_per_week.toLocaleString("en-IN")})</small></span>
          </li>
        ))}
      </ul>
      <SpeakButton text={said} />
      <p className="v2-muted v2-forecast-note">
        मॉडल: XGBoost / 4-हफ़्ते औसत (जो असली 2024-25 जाँच में बेहतर रहा), गलती {Math.min(...wapes)}–{Math.max(...wapes)}% ·
        असली डेटा CEDA जयपुर ({f.real_data_until} तक) + उसके बाद के {f.synthetic_weeks} हफ़्ते <b>नकली (synthetic)</b> ·
        Model and error are real; recent weeks are synthetic, built from real past seasons.
      </p>
    </details>
  );
}
