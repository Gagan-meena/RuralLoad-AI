// Typed client for the FastAPI backend. Base URL from NEXT_PUBLIC_API_URL.
export const API = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

export type Method = "ortools" | "fcfs" | "solo";

export type LocationType =
  | "mandi" | "village" | "collection_centre" | "warehouse" | "cold_storage" | "veterinary";

export interface Location {
  id: string;
  name: string;
  type: LocationType;
  lat: number;
  lon: number;
  block?: string;
  coord_source?: string;
  source_label?: string; // "Real (PMGSY)" or "Real (team-confirmed point)"
}

/** UI source labels (SCOPE_V2 §10). */
export const REAL_LABEL = "Real (PMGSY / VAHAN / CEDA / Delhivery)";
export const DEMO_LABEL = "Demo data";

export interface Stop {
  shipment_id: string;
  action: "pickup" | "drop";
  location_id: string;
  quantity_qtl: number; // loaded or unloaded at this stop (a multi-drop load is unloaded in parts)
  eta_min: number | null;
}

export interface PriceShare {
  method: string;
  quantity_qtl: number;
  direct_km: number;
  trip_cost_rs: number;
  weight: number;
  share_before_cap_rs: number;
  capped_at_solo: boolean;
  share_rs: number; // = base_rs: the driver's part
  solo_trip_cost_rs: number | null;
  saving_vs_solo_rs: number | null; // solo_price_rs - price_rs
  order_id?: string;
  pricing_mode?: "shared_trip" | "d1_extra_cost";
  shipper_role?: string;
  share_pct?: number;
  fuel_rs?: number;
  driver_time_rs?: number;
  wear_rs?: number;
  base_rs?: number;
  margin_pct?: number;
  platform_fee_rs?: number; // = the margin; never a second fee
  price_rs?: number; // what the shipper pays = base + platform fee
  solo_price_rs?: number | null; // solo trip x (1 + same margin)
  min_fare_applied?: boolean;
  solo_rule?: string; // "cheapest compatible vehicle"
  drops?: { location_id: string; quantity_qtl: number; direct_km: number }[];
  split_mode?: SplitMode;
}

export type TripStatus = "proposed" | "accepted" | "started" | "delivered" | "rejected" | "cancelled" | "replaced";
export interface Trip {
  id: string;
  vehicle_id: string;
  status: TripStatus;
  accepted_at?: string;
  cancel_until?: string; // driver or shipper may cancel until then (cancel_window_min after accept), never after start
  started_at?: string;
  delivered_at?: string;
  shipment_ids: string[];
  stops: Stop[];
  km: number;
  empty_km: number;
  driving_min?: number;
  cost_rs: number;
  price_shares: Record<string, PriceShare>;
  money?: TripMoney;
}

export interface TripMoney {
  trip_cost_rs: number;
  trip_uncovered_rs: number;
  trip_platform_fee_rs: number;
  trip_fee_to_driver_rs: number;
  trip_platform_fee_kept_rs: number;
  platform_subsidy_rs: number;
  driver_gets_rs: number;
}

export interface OrderLot {
  shipment_id: string;
  quantity_qtl: number;
  trip_id: string | null;
  vehicle_id?: string;
  status: string;
  price_rs?: number;
  base_rs?: number;
  platform_fee_rs?: number;
  solo_price_rs?: number | null;
}

export interface Order {
  order_id: string;
  shipper_id: string | null;
  shipper_role: string;
  load_type: LoadType;
  commodity: string;
  pickup_id: string;
  destinations: string[];
  lots: OrderLot[];
  quantity_qtl: number;
  planned_qtl: number;
  lots_planned: number;
  vehicles: string[];
  price_rs: number;
  platform_fee_rs: number;
  driver_rs: number; // price - platform fee
  solo_price_rs: number | null;
  saving_vs_solo_rs: number | null;
}

export interface Metrics {
  method: string;
  day: string;
  requests: number;
  served: number;
  unserved: number;
  fulfillment_rate: number;
  vehicles_used: number;
  total_km: number;
  empty_km: number;
  empty_share: number;
  utilization: number;
  total_cost_rs: number;
  quintals_moved: number;
  cost_per_quintal_rs: number | null;
  return_loads_requested: number;
  return_loads_served: number;
  livestock_requested?: number;
  livestock_served?: number;
  multi_drop_requested?: number;
  multi_drop_served?: number;
  driving_hours?: number;
}

export interface Plan {
  day: string;
  method: Method;
  metrics: Metrics;
  trips: Trip[];
  unserved_ids: string[];
  orders?: Record<string, Order>;
  source_label?: string;
  note?: string;
  replanned_because?: string;
  needs_confirmation?: string[];
}

export type ReplanResult = Plan & { rejected_trip_id: string; rejected_vehicle_id: string };

export interface LegProps {
  trip_id: string;
  vehicle_id: string;
  status: string;
  seq: number;
  from_id: string;
  to_id: string;
  leg: "loaded" | "return" | "empty";
  load_qtl: number;
  livestock?: boolean;
  shipment_ids: string[];
}

export interface PlanGeoJSON {
  type: "FeatureCollection";
  features: GeoJSON.Feature[];
  properties: { day: string; method: string; trips: number; note: string };
}

export type LoadType = "produce" | "goods" | "livestock";
export type SplitMode = "single" | "given" | "equal_default";

export interface Shipment {
  id: string;
  order_id: string;
  day: string;
  shipper_id: string | null;
  shipper_role: string;
  load_type: LoadType;
  kind: "produce" | "return_load" | "livestock";
  commodity: string;
  quantity_qtl: number;
  heads: number;
  livestock_units: number;
  pickup_id: string;
  destinations: string[];
  drop_id: string | null; // single drop only
  split_mode?: SplitMode;
  drop_quantities_qtl?: number[];
  perishable?: boolean;
  ready_min?: number;
  deadline_min?: number;
  source_label?: string;
}

export interface Vehicle {
  id: string;
  driver_id?: string;
  owner?: string;
  type: string;
  example_model?: string;
  capacity_qtl: number;
  mileage_kmpl?: number;
  fuel?: string;
  rs_per_km?: number;
  rs_per_min?: number;
  home_id: string;
  available_from_min?: number;
  available_to_min?: number;
  allows_livestock?: boolean;
  max_livestock_units?: number;
  implements?: string[];
  rating_avg?: number | null;
  source_label?: string;
}

export class ApiError extends Error {
  constructor(message: string, public status: number) {
    super(message);
  }
}

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`${API}${path}`, init);
  } catch {
    throw new Error(`Cannot reach the backend at ${API}. Is it running?`);
  }
  if (!res.ok) {
    const body = await res.json().catch(() => null);
    throw new ApiError(body?.detail ?? `Request failed (${res.status})`, res.status);
  }
  return res.json() as Promise<T>;
}

export const getLocations = () => call<Location[]>("/locations");
export const getVehicles = () => call<Vehicle[]>("/vehicles");
export const getShipments = (day?: string) =>
  call<Shipment[]>(day ? `/shipments?day=${encodeURIComponent(day)}` : "/shipments");
export const makePlan = (day: string, method: Method) =>
  call<Plan>(`/plans/${encodeURIComponent(day)}?method=${method}`, { method: "POST" });
export interface ReturnLoadEffect {
  empty_km_without_return_loads: number;
  empty_km_with_return_loads: number;
  empty_km_saved: number;
  extra_total_km: number;
  extra_cost_rs: number;
  separate_trips_cost_rs: number;
  saved_vs_separate_trips_rs: number;
  return_loads_served: number;
}
export type CompareRow = Metrics & { return_load_effect?: ReturnLoadEffect };
export const compareMethods = (day: string, timeLimit = 5) =>
  call<CompareRow[]>(`/compare/${encodeURIComponent(day)}?time_limit=${timeLimit}`);
export const getGeoJSON = (day: string) =>
  call<PlanGeoJSON>(`/plans/${encodeURIComponent(day)}/geojson`);
/** Booking request (S1/S2/S3/livestock). Drops: give every quantity or none (equal split). */
export interface OrderIn {
  day: string;
  shipper_id?: string;
  shipper_role?: "farmer" | "fpo" | "merchant" | "input_dealer";
  load_type?: LoadType;
  pickup_id: string;
  destinations: { location_id: string; quantity_qtl?: number }[];
  commodity: string;
  quantity_qtl?: number;
  heads?: number;
  perishable?: boolean;
  ready_min: number;
  deadline_min: number;
}
/** POST /shipments answers with the order and its lots; the price per order comes from the plan (Plan.orders). */
export interface OrderCreated {
  order_id: string;
  lots: number;
  quantity_qtl: number;
  shipments: Shipment[];
}
export const createOrder = (body: OrderIn) =>
  call<OrderCreated>("/shipments", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
export const getOrders = (day: string) => call<Record<string, Order>>(`/orders?day=${encodeURIComponent(day)}`);
export const getPlan = (day: string) => call<Plan>(`/plans/${encodeURIComponent(day)}`);
export const acceptTrip = (tripId: string) =>
  call<Trip>(`/trips/${encodeURIComponent(tripId)}/accept`, { method: "POST" });
export const rejectTrip = (tripId: string, reason?: string) =>
  call<ReplanResult>(`/trips/${encodeURIComponent(tripId)}/reject`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ reason: reason || null }),
  });

export const fmtTime = (m: number | null | undefined) => {
  if (m == null) return "";
  const r = Math.round(m);
  return `${String(Math.floor(r / 60)).padStart(2, "0")}:${String(r % 60).padStart(2, "0")}`;
};
/** Compact place names for routes: pack names look like "Notified mandi, Mauzamabad (Dudu)". */
const FACILITY: Record<string, string> = {
  "Notified mandi": "mandi",
  "Collection Centre or Pack House": "centre",
  Warehouse: "warehouse",
  "Cold Storage": "cold store",
  "Veterinary hospital": "vet",
};
export const shortName = (name: string | undefined, id: string) => {
  if (!name) return id;
  if (name.startsWith("Muhana Mandi")) return "Muhana Mandi";
  const bare = name.replace(/ \((near )?[^)]*\)$/, "");
  const m = bare.match(/^([^,]+), (.+)$/);
  const short = m && FACILITY[m[1]] ? `${m[2]} ${FACILITY[m[1]]}` : bare;
  // A village literally called "Mandi" (Phagi) would read like a generic word: keep the block then.
  return GENERIC.has(short.toLowerCase()) ? name : short;
};
const GENERIC = new Set(["mandi", "centre", "warehouse", "cold store", "vet", "village", "market"]);

// Display helpers: Indian number format, whole rupees, 0.1 km.
export const rs = (n: number | null | undefined) =>
  n == null ? "–" : `₹${Math.round(n).toLocaleString("en-IN")}`;
export const km = (n: number) => `${n.toLocaleString("en-IN", { maximumFractionDigits: 1 })} km`;
export const pct = (x: number) => `${Math.round(x * 100)}%`;

// ---------- driver modes (D1 going somewhere, D2 find loads, D3 I have space) ----------
export interface User {
  id: string;
  role: string;
  name: string;
  village_id?: string | null;
  rating_avg?: number | null;
  rating_count?: number;
}
export const getUsers = (role?: string) => call<User[]>(role ? `/users?role=${encodeURIComponent(role)}` : "/users");

export interface RouteLoad {
  shipment_id: string;
  order_id: string;
  load_type: LoadType;
  commodity: string;
  quantity_qtl: number;
  pickup_id: string;
  destinations: string[];
  deadline_min?: number;
  detour_km: number;
  accepted?: boolean; // already on the driver's accepted trip (agreed price)
  base_rs: number; // the driver earns this
  platform_fee_rs: number;
  price_rs: number; // the shipper pays this
  solo_trip_cost_rs: number | null;
  solo_price_rs: number | null;
  shipper_rating_avg?: number | null;
  shipper_rating_count?: number;
}
export interface RouteLoadsResult {
  mode: "D1" | "D3";
  vehicle_id: string;
  from_id: string;
  to_id: string;
  depart_min: number;
  free_capacity_qtl: number;
  max_detour_km: number;
  loads: RouteLoad[];
  alternatives: { shipment_id: string; commodity: string; quantity_qtl: number; detour_km: number; reason: string }[];
  excluded: { shipment_id: string; reason: string }[];
  stops: Stop[];
  polyline: [number, number][];
  km: number;
  direct_km: number;
  extra_km: number;
  driving_min: number;
  trip_cost_rs: number;
  cost_without_loads_rs: number;
  extra_cost_rs: number;
  earnings_rs: number;
  net_gain_rs: number;
  accepted_trip_id?: string | null;
  accepted_qtl?: number;
  note: string;
}
export interface NearbyLoad {
  shipment_id: string;
  order_id: string;
  load_type: LoadType;
  commodity: string;
  quantity_qtl: number;
  heads?: number | null;
  pickup_id: string;
  destinations: string[];
  ready_min: number;
  deadline_min: number;
  from_id: string;
  pickup_km: number;
  trip_km: number;
  extra_cost_rs: number;
  earnings_rs: number; // the driver earns this
  price_rs: number;
  platform_fee_rs: number;
  solo_trip_cost_rs: number | null;
  earnings_per_km_rs: number | null;
  net_rs: number;
  shipper_rating_avg?: number | null;
  shipper_rating_count?: number;
}
export interface RouteLoadsIn {
  day: string;
  vehicle_id: string;
  from_id: string;
  to_id: string;
  depart_min: number;
  used_capacity_qtl?: number;
}
export interface DriverTrip {
  id: string;
  day: string;
  vehicle_id: string;
  status: "proposed" | "accepted" | "rejected";
  mode: string;
  shipment_ids: string[];
  stops: Stop[];
  km: number;
  earnings_rs: number;
}
const post = (body: unknown): RequestInit => ({
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(body),
});
export const routeLoads = (body: RouteLoadsIn) => call<RouteLoadsResult>("/driver/route-loads", post(body));
export const nearbyLoads = (vehicleId: string, day: string, radiusKm: number) =>
  call<NearbyLoad[]>(
    `/driver/nearby-loads?vehicle_id=${encodeURIComponent(vehicleId)}&day=${encodeURIComponent(day)}&radius_km=${radiusKm}`,
  );
/** Accept = create a PROPOSED trip with these loads, then POST /trips/{id}/accept (RULES rule 2). */
export const offerAndAccept = async (body: RouteLoadsIn & { shipment_ids: string[] }) => {
  const trip = await call<DriverTrip>("/driver/offers", post(body));
  return call<DriverTrip>(`/trips/${encodeURIComponent(trip.id)}/accept`, { method: "POST" });
};
export const rejectLoad = (shipmentId: string, vehicleId: string, reason?: string) =>
  call<{ shipment_id: string; penalty: null }>(`/loads/${encodeURIComponent(shipmentId)}/reject`,
    post({ vehicle_id: vehicleId, reason: reason || null }));

// ---------- shipper booking: quote -> confirm (RULES rule 3) ----------
export interface OrderQuote {
  order: Order;
  trips: Trip[];
  breakdown: Record<string, PriceShare>;
  confirmed: boolean;
}
export const quoteOrder = (orderId: string) =>
  call<OrderQuote>(`/orders/${encodeURIComponent(orderId)}/quote`, { method: "POST" });
export const confirmOrder = (orderId: string) =>
  call<OrderQuote>(`/orders/${encodeURIComponent(orderId)}/confirm`, { method: "POST" });
export const cancelOrder = (orderId: string) =>
  call<{ cancelled: string }>(`/orders/${encodeURIComponent(orderId)}/cancel`, { method: "POST" });
export interface SettingsLite {
  crop_yield_qtl_per_acre: Record<string, unknown>;
  livestock_kg_per_head: Record<string, unknown>;
  fpo_lot_max_qtl: { value: number };
}
export const getSettings = () => call<SettingsLite>("/settings");

// ---------- N2: open requests map + order status ----------
/** Public view of an open request: the load and the village only, never who booked it. */
export interface OpenRequest {
  shipment_id: string;
  load_type: LoadType;
  commodity: string;
  quantity_qtl: number;
  heads: number | null;
  pickup: { id: string; name: string; lat: number; lon: number };
  destinations: { id: string; name: string }[];
  ready_min: number;
  deadline_min: number;
  fits: boolean; // this vehicle can carry it
  earnings_rs: number | null; // the driver earns this (D2 price from the vehicle's home)
  price_rs: number | null; // the shipper pays this
  pickup_km?: number;
}
export const getOpenRequests = (day: string, vehicleId?: string, bbox?: string) => {
  const q = new URLSearchParams({ day });
  if (vehicleId) q.set("vehicle_id", vehicleId);
  if (bbox) q.set("bbox", bbox);
  return call<{ day: string; requests: OpenRequest[] }>(`/requests/open?${q}`);
};
export interface DriverInfo {
  name: string;
  phone: string | null;
  vehicle_id: string;
  vehicle_type: string;
  capacity_qtl: number;
  rating_avg: number | null;
  trip_id: string;
  trip_status: TripStatus;
  started_at: string | null;
}
export interface OrderStatus {
  order_id: string;
  status: "searching" | "driver_found" | "started" | "delivered";
  confirmed: boolean;
  lots: number;
  lots_with_driver: number;
  drivers_asked: number;
  radius_km: number;
  pickup_id: string;
  can_cancel: boolean; // free while searching, within the window after accept, never after start
  cancel_left_s: number | null; // seconds left in the window (null while searching: free)
  cancel_window_min: number;
  drivers: DriverInfo[] | null; // only for the order's own shipper
  driver_details_hidden: boolean;
}
export const getOrderStatus = (orderId: string, userId: string) =>
  call<OrderStatus>(`/orders/${encodeURIComponent(orderId)}/status?user_id=${encodeURIComponent(userId)}`);

// ---------- N3a: ride states and cancel window (driver acts on his own trip; no auth yet) ----------
const driverAct = (act: "start" | "deliver" | "cancel") => (tripId: string, vehicleId: string) =>
  call<Trip>(`/trips/${encodeURIComponent(tripId)}/${act}`, post({ vehicle_id: vehicleId }));
export const startTrip = driverAct("start");
export const deliverTrip = driverAct("deliver");
export const cancelTrip = driverAct("cancel");

// ---------- N3b: demo tracking (no GPS), driver's own trips ----------
export interface TrackPoint {
  location_id: string;
  name: string;
  action: string;
  km: number; // along the route from where the truck is now
  eta_min: number; // simulated minutes
}
export interface TripPosition {
  trip_id: string;
  status: TripStatus;
  lat: number;
  lon: number;
  moving: boolean;
  sim_min: number;
  demo_speedup: number; // this trip's demo speed (×10 / ×30 / ×60)
  speed_options: number[];
  label: string; // "डेमो ट्रैकिंग (GPS नहीं) · Demo tracking (no GPS)"
  next_stop: TrackPoint | null; // driver only
  path: [number, number][];
  for: "driver" | "shipper";
  stops_done?: number;
  stops_total?: number;
  phase?: "not_started" | "to_pickup" | "to_drop" | "delivered"; // shipper only
  pickup?: TrackPoint | null;
  drop?: TrackPoint | null;
  drop_name?: string;
  stops_before?: number; // other farmers' stops before the shipper's next one
}
export const getTripPosition = (tripId: string, userId: string) =>
  call<TripPosition>(`/trips/${encodeURIComponent(tripId)}/position?user_id=${encodeURIComponent(userId)}`);
export const arriveNextStop = (tripId: string, vehicleId: string) =>
  call<TripPosition>(`/trips/${encodeURIComponent(tripId)}/arrive`, post({ vehicle_id: vehicleId }));
export interface MyTrip {
  id: string;
  vehicle_id: string;
  status: TripStatus;
  stops: Stop[];
  shipment_ids: string[];
  cancel_until?: string;
  earnings_rs?: number; // driver-mode trips
  money?: TripMoney; // plan trips: driver_gets_rs
  from_id?: string;
  to_id?: string;
}
export interface DriverNotice { id: string; trip_id: string; shipment_ids: string[]; kind: string; text: string; at: string }
export const getDriverTrips = (vehicleId: string, day: string) =>
  call<{ trips: MyTrip[]; notices: DriverNotice[]; cancel_window_min: number }>(
    `/driver/trips?vehicle_id=${encodeURIComponent(vehicleId)}&day=${encodeURIComponent(day)}`);

// ---------- N3c: live D3 (new loads during the ride), demo speed, notice ack ----------
export interface MoreLoad {
  shipment_id: string;
  order_id: string;
  load_type: LoadType;
  commodity: string;
  quantity_qtl: number;
  pickup_id: string;
  destinations: string[];
  ready_min?: number;
  deadline_min?: number;
  extra_km: number;
  extra_min: number;
  extra_cost_rs: number;
  earnings_rs: number; // the driver gets this
  price_rs: number; // the shipper pays this
  solo_price_rs: number | null;
  shipper_rating_avg?: number | null;
  shipper_rating_count?: number;
}
export interface MoreLoads {
  trip_id: string;
  capacity_qtl: number;
  on_board_qtl: number;
  free_capacity_qtl: number;
  route_km: number;
  cap_km: number;
  loads: MoreLoad[];
  excluded: { shipment_id: string; reason: string }[];
  note?: string;
}
export const getMoreLoads = (tripId: string, vehicleId: string) =>
  call<MoreLoads>(`/trips/${encodeURIComponent(tripId)}/more-loads?vehicle_id=${encodeURIComponent(vehicleId)}`);
export const addLoadToTrip = (tripId: string, vehicleId: string, shipmentId: string) =>
  call<MyTrip>(`/trips/${encodeURIComponent(tripId)}/add-load`, post({ vehicle_id: vehicleId, shipment_id: shipmentId }));
export const setDemoSpeed = (tripId: string, userId: string, speedup: number) =>
  call<TripPosition>(`/trips/${encodeURIComponent(tripId)}/speed`, post({ user_id: userId, speedup }));
export const ackNotice = (noticeId: string, vehicleId: string) =>
  call<DriverNotice>(`/notices/${encodeURIComponent(noticeId)}/ack`, post({ vehicle_id: vehicleId }));
