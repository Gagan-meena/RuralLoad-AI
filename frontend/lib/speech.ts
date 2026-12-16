// Read aloud in Hindi (N4a): the browser's own speechSynthesis, lang hi-IN, rate 0.9.
// No hi-IN voice on the device -> nothing is spoken and the caller shows "हिंदी आवाज़ उपलब्ध नहीं"
// next to the text. All spoken texts are built here, from API fields, in one place.

export const NO_VOICE = "हिंदी आवाज़ उपलब्ध नहीं";
export type SpeakResult = "ok" | "no-voice" | "unsupported";

const LANG = "hi-IN";
const RATE = 0.9;

/** Voices load late in Chrome: wait for `voiceschanged` (at most 1.5 s). */
function voices(): Promise<SpeechSynthesisVoice[]> {
  const synth = window.speechSynthesis;
  const now = synth.getVoices();
  if (now.length) return Promise.resolve(now);
  return new Promise((resolve) => {
    const done = () => { synth.removeEventListener("voiceschanged", done); resolve(synth.getVoices()); };
    synth.addEventListener("voiceschanged", done);
    setTimeout(done, 1500);
  });
}

/** Best Hindi voice: exact hi-IN first (Google हिन्दी before local ones), then any "hi". */
export async function hindiVoice(): Promise<SpeechSynthesisVoice | null> {
  if (typeof window === "undefined" || !("speechSynthesis" in window)) return null;
  const vs = await voices();
  const norm = (l: string) => l.replace("_", "-").toLowerCase();
  const hi = vs.filter((v) => norm(v.lang) === "hi-in" || norm(v.lang).startsWith("hi"));
  hi.sort((a, b) => Number(norm(b.lang) === "hi-in") - Number(norm(a.lang) === "hi-in")
    || Number(/google/i.test(b.name)) - Number(/google/i.test(a.name)));
  return hi[0] ?? null;
}

/** Speak `text` in Hindi; stops anything already being read. Resolves when speaking has started (or failed). */
export async function speak(text: string, onEnd?: () => void): Promise<SpeakResult> {
  if (typeof window === "undefined" || !("speechSynthesis" in window)) return "unsupported";
  const voice = await hindiVoice();
  if (!voice) return "no-voice";
  const synth = window.speechSynthesis;
  synth.cancel();
  const u = new SpeechSynthesisUtterance(text);
  u.lang = LANG;
  u.voice = voice;
  u.rate = RATE;
  u.onend = () => onEnd?.();
  u.onerror = () => onEnd?.();
  synth.speak(u);
  return "ok";
}

export function stopSpeaking() {
  if (typeof window !== "undefined" && "speechSynthesis" in window) window.speechSynthesis.cancel();
}

// ---------- spoken-text helpers ----------

const DIGIT = ["शून्य", "एक", "दो", "तीन", "चार", "पाँच", "छह", "सात", "आठ", "नौ"];

/** "9000000123" -> "नौ शून्य शून्य … तीन": a phone number digit by digit (never "nine hundred crore"). */
export const sayPhone = (phone: string) =>
  phone.replace(/\D/g, "").split("").map((d) => DIGIT[Number(d)]).join(" ");

/** 1905 -> "1,905 रुपये" (Indian grouping, whole rupees). */
export const sayRs = (n: number | null | undefined) =>
  n == null ? "पता नहीं" : `${Math.round(n).toLocaleString("en-IN")} रुपये`;

/** 581 -> "सुबह 9 बजकर 41 मिनट"; 840 -> "दोपहर 2 बजे" (minutes after midnight). */
export function sayTime(min: number | null | undefined): string {
  if (min == null) return "पता नहीं";
  const r = Math.round(min) % (24 * 60);
  const h = Math.floor(r / 60), m = r % 60;
  const part = h < 4 ? "रात" : h < 12 ? "सुबह" : h < 16 ? "दोपहर" : h < 20 ? "शाम" : "रात";
  const h12 = h % 12 === 0 ? 12 : h % 12;
  return m ? `${part} ${h12} बजकर ${m} मिनट` : `${part} ${h12} बजे`;
}

/** 10 -> "10 क्विंटल"; 2.5 -> "2.5 क्विंटल". */
const sayQtl = (q: number) => `${Number(q.toFixed(1)).toLocaleString("en-IN")} क्विंटल`;

const COMMODITY: Record<string, string> = {
  wheat: "गेहूँ", mustard: "सरसों", bajra: "बाजरा", onion: "प्याज़", potato: "आलू", tomato: "टमाटर",
  fertilizer: "खाद", seed: "बीज", seeds: "बीज", pesticide: "कीटनाशक", cattle_feed: "पशु आहार",
  construction_material: "निर्माण सामग्री",
  cow: "गाय", buffalo: "भैंस", goat: "बकरी", sheep: "भेड़",
};
export const sayCommodity = (c: string) => COMMODITY[c] ?? c.replace(/_/g, " ");

/** What is carried: "10 क्विंटल प्याज़", livestock "5 बकरी, 8 क्विंटल". */
export const sayLoad = (qtl: number, commodity: string, heads?: number | null) =>
  heads ? `${heads} ${sayCommodity(commodity)}, ${sayQtl(qtl)}` : `${sayQtl(qtl)} ${sayCommodity(commodity)}`;

const sayPlaces = (names: string[]) =>
  names.length <= 1 ? names[0] ?? "" : `${names.slice(0, -1).join(", ")} और ${names[names.length - 1]}`;

// ---------- the four spoken cards ----------

/** Driver request card (map, D1/D2/D3, live D3). */
export function driverLoadText(x: {
  qtl: number; commodity: string; heads?: number | null; from: string; to: string[];
  deadlineMin?: number | null; earnRs: number | null;
}): string {
  return [
    `लोड: ${sayLoad(x.qtl, x.commodity, x.heads)}।`,
    `${x.from} से ${sayPlaces(x.to)} तक।`,
    x.deadlineMin != null ? `${sayTime(x.deadlineMin)} तक पहुँचाना है।` : "",
    `आप कमाएँगे ${sayRs(x.earnRs)}।`,
  ].filter(Boolean).join(" ");
}

/** Farmer price card (with the breakdown's solo price and saving). */
export function priceText(x: {
  loadType: string; commodity: string; qtl: number; from: string; to: string[];
  priceRs: number | null; soloRs: number | null; savingRs: number | null;
}): string {
  const label = x.loadType === "livestock" ? "पशु" : x.loadType === "goods" ? "सामान" : "फसल";
  return [
    `${label}: ${sayCommodity(x.commodity)}, ${sayQtl(x.qtl)}।`,
    `${x.from} से ${sayPlaces(x.to)} तक।`,
    `आपकी कीमत ${sayRs(x.priceRs)}।`,
    x.soloRs != null ? `अकेले भेजने पर ${sayRs(x.soloRs)}।` : "",
    x.savingRs == null ? "" : x.savingRs > 0 ? `आपकी बचत ${sayRs(x.savingRs)}।` : "इस बार कोई बचत नहीं।",
  ].filter(Boolean).join(" ");
}

const VEHICLE: Record<string, string> = { tempo: "टेम्पो", pickup: "पिकअप", small_truck: "छोटा ट्रक", tractor_trolley: "ट्रैक्टर-ट्रॉली" };

/** "ड्राइवर मिल गया" card. ETA to the pickup (demo minutes): from now once started, else from the ride's start. */
export function driverFoundText(x: {
  name: string; vehicleType: string; capacityQtl: number; rating: number | null; phone: string | null;
  etaMin?: number | null; started?: boolean;
}): string {
  return [
    `ड्राइवर मिल गया। ${x.name}।`,
    `गाड़ी: ${VEHICLE[x.vehicleType] ?? x.vehicleType.replace(/_/g, " ")}, ${sayQtl(x.capacityQtl)} की।`,
    x.rating ? `रेटिंग ${x.rating.toFixed(1)} स्टार।` : "अभी कोई रेटिंग नहीं।",
    x.phone ? `फ़ोन नंबर: ${sayPhone(x.phone)}।` : "",
    x.etaMin == null ? ""
      : x.started ? `लगभग ${Math.round(x.etaMin)} मिनट में आपके पास पहुँचेगा।`
        : `यात्रा शुरू होने के लगभग ${Math.round(x.etaMin)} मिनट बाद आपके पास पहुँचेगा।`,
  ].filter(Boolean).join(" ");
}

/** "📍 मेरी गाड़ी कहाँ है?" card (demo tracking: minutes are demo minutes). */
export function whereText(x: {
  phase?: string; pickupKm?: number; pickupEta?: number; dropKm?: number; dropEta?: number; dropName?: string;
  stopsBefore?: number;
}): string {
  const before = x.stopsBefore && (x.phase === "to_pickup" || x.phase === "to_drop") ? ` आपसे पहले ${x.stopsBefore} पड़ाव हैं।` : "";
  if (x.phase === "not_started") return "ड्राइवर ने अभी यात्रा शुरू नहीं की।";
  if (x.phase === "to_pickup" && x.pickupKm != null)
    return `ड्राइवर ${x.pickupKm} किलोमीटर दूर है, लगभग ${Math.round(x.pickupEta ?? 0)} मिनट में पहुँचेगा।${before}`;
  if (x.phase === "to_drop" && x.dropKm != null)
    return `आपका माल ${x.dropName ?? "मंडी"} से ${x.dropKm} किलोमीटर दूर है, लगभग ${Math.round(x.dropEta ?? 0)} मिनट।${before}`;
  return "आपका माल पहुँच गया।";
}

// ---------- simple app (/v2, step S5) ----------

/** Farmer price card before booking. */
export const v2PriceText = (x: { qtl: number; item: string; from: string; to: string; km: number; vehicle: string; priceRs: number }) =>
  `${sayLoad(x.qtl, x.item)}, ${x.from} से ${x.to} तक, ${Math.round(x.km)} किलोमीटर, ${VEHICLE[x.vehicle] ?? x.vehicle} गाड़ी से। ` +
  `आपकी कीमत ${sayRs(x.priceRs)}। बुक करने के लिए हरा बटन दबाएँ।`;

/** "📍 गाड़ी कहाँ है?" for /v2 (simulated tracking: demo minutes). */
export function v2WhereText(x: { phase: string | null; kmLeft?: number; etaMin?: number; drop: string; who: "farmer" | "rider" }): string {
  const km = `${x.kmLeft ?? 0} किलोमीटर`, min = `लगभग ${Math.round(x.etaMin ?? 0)} मिनट`;
  switch (x.phase) {
    case "waiting": return x.who === "farmer"
      ? `ड्राइवर ने अभी यात्रा शुरू नहीं की।${(x.kmLeft ?? 0) < 0.5 ? " ड्राइवर आपके गाँव में ही है।" : ` शुरू करने के बाद ${min} में पहुँचेगा।`}` : `यात्रा शुरू करें। माल उठाने की जगह ${km} दूर है।`;
    case "to_pickup": return x.who === "farmer" ? `गाड़ी आपसे ${km} दूर है, ${min} में पहुँचेगी।` : `माल उठाने की जगह ${km} दूर है, ${min}।`;
    case "to_drop": return `माल ${x.drop} से ${km} दूर है, ${min} में पहुँचेगा।`;
    case "at_drop": return x.who === "farmer" ? `गाड़ी ${x.drop} पहुँच गई है।` : `आप ${x.drop} पहुँच गए। माल उतारकर पहुँचा दिया दबाएँ।`;
    case "delivered": return "माल पहुँच गया।";
    default: return "";
  }
}

/** Rider's trip card: who, where, phone, earnings. */
export const v2TripText = (x: { farmer: string; phone?: string | null; qtl: number; item: string; from: string; to: string; earnRs: number | null }) =>
  `किसान ${x.farmer}। ${sayLoad(x.qtl, x.item)}, ${x.from} से उठाकर ${x.to} पहुँचाना है। ` +
  (x.phone ? `फ़ोन नंबर: ${sayPhone(x.phone)}। ` : "") + `आप कमाएँगे ${sayRs(x.earnRs)}।`;
