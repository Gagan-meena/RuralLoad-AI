// Simple booking app (S3): /v2 API client, demo session, Hindi labels. Backend: backend/app/simple_api.py.
import { API, shortName } from "./api";
import { sayCommodity } from "./speech";

export type V2Vehicle = { id: number; owner_id: number; type: string; capacity_qtl: number; mileage_kmpl: number; allows_livestock: boolean };
export type V2User = {
  id: number; name: string; phone: string; village_id: string | null; village: string | null; roles: string[];
  vehicles: V2Vehicle[]; rating_avg: number | null; rating_count: number; is_synthetic: boolean;
};
export type V2Breakdown = {
  km: number; minutes: number; vehicle_type: string; vehicle_capacity_qtl: number; quantity_qtl: number;
  fuel_rs: number; driver_time_rs: number; wear_rs: number; base_rs: number; min_fare_top_up_rs: number;
  min_fare_applied: boolean; min_fare_rs: number; margin_pct: number; platform_fee_rs: number; driver_gets_rs: number; price_rs: number;
};
export type V2Status = "open" | "accepted" | "started" | "delivered" | "cancelled";
export type V2Load = {
  id: number; farmer_id: number; pickup_id: string; drop_id: string; pickup: string; drop: string; item: string;
  quantity_qtl: number; ready_at: string; price_rs: number | null; breakdown: V2Breakdown | null; status: V2Status;
  rider_id: number | null; vehicle_id: number | null; created_at: string; accepted_at: string | null; started_at: string | null;
  delivered_at: string | null; cancelled_at: string | null; farmer_name: string | null; is_synthetic: boolean;
  rider?: { id: number; name: string; phone: string; rating_avg: number | null; rating_count: number };
  farmer_phone?: string; vehicle?: V2Vehicle | null; cancel_left_s?: number; my_rating?: number | null;
  pickup_at: [number, number] | null; drop_at: [number, number] | null; earn_rs: number | null;
  farmer_rating_avg: number | null; farmer_rating_count: number;
  pickup_km?: number | null; fits?: boolean; detour_km?: number;   // rider views (S4)
};
export type V2Track = {
  load_id: number; status: V2Status; simulated: true; phase: "waiting" | "to_pickup" | "to_drop" | "at_drop" | "delivered" | null;
  speedup?: number; home?: [number, number]; pickup_at?: [number, number]; drop_at?: [number, number]; at?: [number, number];
  home_name?: string; to_pickup_km?: number; to_drop_km?: number; km_left?: number; eta_min?: number; progress?: number;
};
export type V2Voice = {
  text: string; mode: "farmer" | "rider"; from_id: string | null; to_id: string | null; from_name: string | null; to_name: string | null;
  quantity_qtl: number | null; item: string | null; when: string | null; used_home: boolean; missing: string[]; reply: string;
};
export type V2Forecast = {
  available: boolean; synthetic: boolean; weeks: number; real_data_until: string; synthetic_weeks: number; source: string; note: string;
  crops: { crop: string; method: "xgboost" | "moving_average_4w"; model_wape: number; level: "busy" | "normal" | "quiet";
    ratio: number; avg_tonnes_per_week: number; normal_tonnes_per_week: number; weeks: { week_ending: string; tonnes: number }[] }[];
};
export type V2Ride = { id: number; user_id: number; vehicle_id: number; from_id: string; to_id: string; from: string; to: string;
  depart_at: string; free_qtl: number; status: string };
export type V2Place = { id: string; name: string; type: string; lat: number; lon: number };

async function call<T>(path: string, body?: unknown): Promise<T> {
  const r = await fetch(`${API}${path}`, body === undefined ? undefined : {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
  });
  if (!r.ok) {
    let msg = `${r.status}`;
    try { msg = (await r.json()).detail ?? msg; } catch { /* not JSON */ }
    throw new Error(typeof msg === "string" ? msg : JSON.stringify(msg));
  }
  return r.json();
}

export const v2 = {
  users: () => call<V2User[]>("/v2/users"),
  login: (phone: string) => call<V2User>("/v2/login", { phone }),
  places: () => call<V2Place[]>("/v2/places"),
  items: () => call<{ crops: string[]; goods: string[] }>("/v2/items"),
  quote: (b: { pickup_id: string; drop_id: string; quantity_qtl: number }) => call<V2Breakdown>("/v2/quote", b),
  postLoad: (b: { farmer_id: number; pickup_id: string; drop_id: string; item: string; quantity_qtl: number; ready_at: string }) =>
    call<V2Load>("/v2/loads", b),
  myLoads: (userId: number) => call<V2Load[]>(`/v2/loads/mine?user_id=${userId}`),
  load: (id: number, userId: number) => call<V2Load>(`/v2/loads/${id}?user_id=${userId}`),
  cancel: (id: number, userId: number) => call<V2Load>(`/v2/loads/${id}/cancel`, { user_id: userId }),
  rate: (b: { load_id: number; from_user: number; stars: number; comment?: string }) => call<unknown>("/v2/ratings", b),
  // S7a
  forecast: () => call<V2Forecast>("/v2/forecast"),
  // S6
  resetDemo: () => call<{ users: number; vehicles: number; open_loads: number; load_requests: number; ride_offers: number; ratings: number }>(
    "/v2/demo/reset", { confirm: "RESET" }),
  // S5
  track: (id: number, userId: number) => {
    const sp = demoSpeed();
    return call<V2Track>(`/v2/loads/${id}/track?user_id=${userId}${sp ? `&speed=${sp}` : ""}`);
  },
  voice: (text: string, mode: "farmer" | "rider", userId?: number) => call<V2Voice>("/v2/voice", { text, mode, user_id: userId }),
  // rider (S4)
  openLoads: (riderId: number) => call<V2Load[]>(`/v2/loads/open?rider_id=${riderId}`),
  accept: (id: number, riderId: number, vehicleId: number) => call<V2Load>(`/v2/loads/${id}/accept`, { rider_id: riderId, vehicle_id: vehicleId }),
  start: (id: number, riderId: number) => call<V2Load>(`/v2/loads/${id}/start`, { rider_id: riderId }),
  deliver: (id: number, riderId: number) => call<V2Load>(`/v2/loads/${id}/deliver`, { rider_id: riderId }),
  postRide: (b: { user_id: number; vehicle_id: number; from_id: string; to_id: string; depart_at: string; free_qtl: number }) =>
    call<V2Ride>("/v2/rides", b),
  rideLoads: (rideId: number) => call<{ ride: V2Ride; max_detour_km: number; loads: V2Load[] }>(`/v2/rides/${rideId}/loads`),
};

// ---------- demo session (no OTP): the logged-in user's phone in localStorage ----------
const KEY = "rl_v2_phone";
// Inside the split-screen demo (/v2/demo) each phone is an iframe: its user lives in window.name
// ("rl-as-<phone>", kept across navigation, separate per frame) instead of the shared localStorage.
const inFrame = () => typeof window !== "undefined" && window.self !== window.top;
const FRAME = "rl-as-";
export const session = {
  phone: () => {
    if (typeof window === "undefined") return null;
    if (inFrame()) return window.name.startsWith(FRAME) ? window.name.slice(FRAME.length) : null;
    return window.localStorage.getItem(KEY);
  },
  set: (phone: string) => { if (inFrame()) window.name = FRAME + phone; else window.localStorage.setItem(KEY, phone); },
  clear: () => { if (inFrame()) window.name = ""; else window.localStorage.removeItem(KEY); },
};

/** Demo speed of the simulated tracking (null = settings default 10×); shared by all frames. */
export const SPEED_KEY = "rl_v2_speed";
export const demoSpeed = (): number | null => {
  if (typeof window === "undefined") return null;
  const v = Number(window.localStorage.getItem(SPEED_KEY));
  return v > 0 ? v : null;
};

// ---------- labels ----------
export const STATUS: Record<V2Status, [string, string]> = {
  open: ["ड्राइवर ढूँढ रहे हैं…", "Looking for a driver"],
  accepted: ["ड्राइवर मिल गया", "Driver found"],
  started: ["रास्ते में", "On the way"],
  delivered: ["पहुँच गया", "Delivered"],
  cancelled: ["रद्द", "Cancelled"],
};
export const VEHICLE: Record<string, string> = {
  tempo: "टेम्पो · Tempo", pickup: "पिकअप · Pickup", small_truck: "छोटा ट्रक · Small truck", tractor_trolley: "ट्रैक्टर-ट्रॉली · Tractor",
};
export const itemName = (item: string) => `${sayCommodity(item)} · ${item.replace(/_/g, " ")}`;
export const place = (name: string | null | undefined, id: string) => shortName(name ?? undefined, id);
export const rs = (n: number | null | undefined) => (n == null ? "–" : `₹${Math.round(n).toLocaleString("en-IN")}`);
/** "2026-12-17T08:15:00" -> "17 Dec, 08:15" (stored as India time). */
export const when = (iso: string | null | undefined) => {
  if (!iso) return "–";
  const d = new Date(iso.replace(" ", "T"));
  return `${d.getDate()} ${d.toLocaleString("en-IN", { month: "short" })}, ${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
};
/** Value for <input type="datetime-local">: next half hour from now. */
export const nextHalfHour = () => {
  const d = new Date();
  d.setSeconds(0, 0);
  d.setMinutes(d.getMinutes() + 30 - (d.getMinutes() % 30));
  const p = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}T${p(d.getHours())}:${p(d.getMinutes())}`;
};
