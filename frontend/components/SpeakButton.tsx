"use client";
// 🔊 read the card aloud in Hindi (N4a). Same big button everywhere. Press again to stop.
// No hi-IN voice on this device: says so ("हिंदी आवाज़ उपलब्ध नहीं") and shows the text instead.
import { useEffect, useRef, useState } from "react";
import { NO_VOICE, speak, stopSpeaking } from "@/lib/speech";

export default function SpeakButton({ text, label = "सुनें · Listen" }: { text: string; label?: string }) {
  const [state, setState] = useState<"idle" | "speaking" | "no-voice">("idle");
  const speaking = useRef(false);   // stop on unmount only if this button is the one reading
  useEffect(() => { speaking.current = state === "speaking"; }, [state]);
  useEffect(() => () => { if (speaking.current) stopSpeaking(); }, []);
  const press = async (e: React.MouseEvent) => {
    e.stopPropagation();   // inside clickable cards: do not select the card
    if (state === "speaking") { stopSpeaking(); setState("idle"); return; }
    const r = await speak(text, () => setState((s) => (s === "speaking" ? "idle" : s)));
    setState(r === "ok" ? "speaking" : "no-voice");
  };
  return (
    <div className="speak">
      <button type="button" className="big speak-btn" onClick={press} aria-label={`🔊 ${label}`} title={text}>
        {state === "speaking" ? "⏹ रोकें · Stop" : `🔊 ${label}`}
      </button>
      {state === "no-voice" && (
        <p className="speak-fallback" role="status"><b>{NO_VOICE}</b> · Hindi voice not available<br />{text}</p>
      )}
    </div>
  );
}
