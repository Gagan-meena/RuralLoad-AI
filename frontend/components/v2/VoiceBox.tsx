"use client";
// S5 🎤 "बोलकर भरें": the browser's speech-to-text (Chrome SpeechRecognition, hi-IN) gives a sentence,
// POST /v2/voice turns it into form fields, the reply is shown and read aloud (hi-IN voice).
// The same sentence can be typed (no mic, mic blocked, or a noisy place). Nothing is booked from here:
// the form is filled and the person still presses the buttons.
// Note: Chrome sends the audio to Google's speech service, so the mic needs internet.
import { useCallback, useEffect, useRef, useState } from "react";
import { speak } from "@/lib/speech";
import { v2, type V2Voice } from "@/lib/v2";

// Minimal typing for the Web Speech API (not in the TS DOM lib).
type Rec = {
  lang: string; interimResults: boolean; continuous: boolean; maxAlternatives: number;
  start(): void; stop(): void; abort(): void;
  onresult: ((e: { results: ArrayLike<ArrayLike<{ transcript: string }> & { isFinal: boolean }> }) => void) | null;
  onerror: ((e: { error: string }) => void) | null;
  onend: (() => void) | null;
};
const recCtor = (): (new () => Rec) | null => {
  if (typeof window === "undefined") return null;
  const w = window as unknown as { SpeechRecognition?: new () => Rec; webkitSpeechRecognition?: new () => Rec };
  return w.SpeechRecognition ?? w.webkitSpeechRecognition ?? null;
};

const MIC_ERR: Record<string, string> = {
  "not-allowed": "माइक की अनुमति नहीं मिली – ब्राउज़र में माइक चालू करें, या नीचे लिखें · Mic blocked – allow it or type below",
  "service-not-allowed": "माइक की अनुमति नहीं मिली – नीचे लिखें · Mic blocked – type below",
  "no-speech": "कुछ सुनाई नहीं दिया – फिर से बोलें · Didn't hear anything – try again",
  "audio-capture": "माइक नहीं मिला – नीचे लिखें · No microphone – type below",
  network: "माइक के लिए इंटरनेट चाहिए – नीचे लिखें · Speech needs internet – type below",
};

export default function VoiceBox({ mode, userId, example, onResult, autoStart = false }: {
  mode: "farmer" | "rider"; userId?: number; example: string;
  onResult: (v: V2Voice) => Promise<string | void> | string | void;   // may return extra words to say (e.g. the price)
  autoStart?: boolean;
}) {
  const [supported, setSupported] = useState<boolean | null>(null);
  const [listening, setListening] = useState(false);
  const [text, setText] = useState("");
  const [reply, setReply] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const rec = useRef<Rec | null>(null);
  const started = useRef(false);

  const understand = useCallback(async (sentence: string) => {
    if (!sentence.trim()) return;
    setBusy(true);
    setError(null);
    try {
      const v = await v2.voice(sentence.trim(), mode, userId);
      setReply(v.reply);
      const extra = await onResult(v);
      const say = extra ? `${v.reply} ${extra}` : v.reply;
      setReply(say);
      speak(say);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }, [mode, userId, onResult]);

  const listen = useCallback(() => {
    const Ctor = recCtor();
    if (!Ctor) return;
    if (listening) { rec.current?.stop(); return; }
    const r = new Ctor();
    r.lang = "hi-IN";
    r.interimResults = true;
    r.continuous = false;
    r.maxAlternatives = 1;
    let finalText = "";
    r.onresult = (e) => {
      let all = "";
      for (let i = 0; i < e.results.length; i++) {
        all += e.results[i][0].transcript;
        if (e.results[i].isFinal) finalText = all;
      }
      setText(all);
    };
    r.onerror = (e) => { if (e.error !== "aborted") setError(MIC_ERR[e.error] ?? `माइक: ${e.error}`); };
    r.onend = () => {
      setListening(false);
      if (finalText) understand(finalText);
    };
    setError(null);
    setReply(null);
    setText("");
    rec.current = r;
    try {
      r.start();
      setListening(true);
    } catch (e) {
      setError((e as Error).message);
    }
  }, [listening, understand]);

  useEffect(() => { setSupported(recCtor() !== null); }, []);
  useEffect(() => () => rec.current?.abort(), []);
  useEffect(() => {
    if (autoStart && supported && !started.current) { started.current = true; listen(); }
  }, [autoStart, supported, listen]);

  return (
    <div className="v2-card v2-voice">
      {supported !== false && (
        <button type="button" className={`v2-mic${listening ? " on" : ""}`} onClick={listen} disabled={busy || supported === null}
          aria-label={listening ? "सुनना बंद करें · Stop listening" : "बोलकर भरें · Speak"}>
          <span className="v2-mic-icon" aria-hidden>{listening ? "⏹" : "🎤"}</span>
          <span>{listening ? "सुन रहे हैं… बोलिए · Listening…" : "बोलकर भरें · Speak to fill"}</span>
        </button>
      )}
      {supported === false && <p className="v2-note">इस ब्राउज़र में माइक नहीं चलता – लिखकर बताइए · No speech input here – type instead</p>}
      <p className="v2-muted v2-example">जैसे · e.g. “{example}”</p>
      <form className="v2-voice-type" onSubmit={(e) => { e.preventDefault(); understand(text); }}>
        <input className="v2-input" value={text} onChange={(e) => setText(e.target.value)}
          placeholder="या यहाँ लिखें · or type here" aria-label="Sentence" />
        <button className="v2-btn v2-btn-plain" type="submit" disabled={busy || !text.trim()}>{busy ? "…" : "समझें · Go"}</button>
      </form>
      {error && <p className="v2-error" role="alert">{error}</p>}
      {reply && <p className="v2-reply" role="status">🤖 {reply}</p>}
    </div>
  );
}
