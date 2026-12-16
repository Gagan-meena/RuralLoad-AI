# ARCHITECTURE – RuralLoad AI

Last updated: 16 Dec 2026. Planned additions from the expanded scope are in §9 (details: `SCOPE_V2.md`).

## 1. Big picture

One Python backend owns the data and the optimizer. The web app and the voice agent are two front doors that call the same backend, so both always get the same plans and prices.

```
 Web app (Next.js + Leaflet) ─┐                    ┌─> Optimization engine (OR-Tools PDPTW,
                              ├─> FastAPI backend ─┤     cost sharing, re-planning; QUBO benchmark)
 Voice agent (STT→LLM→TTS) ───┘         │          └─> Demand forecast (scikit-learn)
                                        v
 Data inputs ──────────────────> PostgreSQL + PostGIS <── OSRM road network (OpenStreetMap)
 (AGMARKNET/CEDA, synthetic generator)
```

## 2. Components

| Component | Tech | Responsibility | Code |
| --- | --- | --- | --- |
| Backend API | Python, FastAPI | Shipments, vehicles, plans, trips, accept/reject, cancel, re-plan | `backend/app/main.py` |
| Optimizer | Google OR-Tools | Pickup-and-delivery with capacity, time windows, compatibility, unserved penalties | `backend/optimizer/pdptw.py` |
| Core | Python | Instance building, route metrics, cost sharing | `backend/optimizer/core.py` |
| Baselines | Python | Solo booking, FCFS | `backend/optimizer/baselines.py` |
| Distances | OSRM / fallback | Distance + time matrices; straight line × 1.3 if `OSRM_URL` unset | `backend/optimizer/distances.py` |
| QUBO experiment | Python | Simulated-annealing assignment on small instances | `backend/qubo/assignment.py` |
| Forecast | pandas, scikit-learn | Moving-average baseline on mandi arrivals | `backend/ml/forecast_baseline.py` |
| Voice agent | STT, LLM tool calling, TTS | Hindi booking via backend tools only | `backend/agent/tools.py` |
| Database | PostgreSQL + PostGIS | Persistent store (not yet wired; API is in-memory) | `backend/db/schema.sql` |
| Data generator | Python | Synthetic RuralFreight-India scenario | `data/generator/generate.py` |
| Evaluation | Python | Multi-day comparison → CSV | `eval/compare.py` |
| Frontend | Next.js, Leaflet | Dashboard (`/`), transporter (`/transporter`); farmer / driver modes to build | `frontend/` |

## 3. Optimization model

- **Nodes:** each vehicle's home (start and end), each shipment's pickup and drop.
- **Pairs:** pickup and drop on the same vehicle, pickup first.
- **Multi-drop (S1):** the drop node is a *drop run*: destinations back to back in the shortest order from the pickup; its inside travel is added to the node's outgoing arcs, unloading to its service time, and its window ends so the last drop meets the deadline. Load split equally over the drops unless `drop_quantities_qtl` is given (the pack has no per-drop quantity). Separate per-drop nodes with a same-vehicle constraint were tried and fail: OR-Tools' insertion heuristics then serve nothing.
- **Capacity:** load in kg (integer) ≤ vehicle capacity.
- **Livestock:** space in centi-units ≤ `max_livestock_units` × 100 (units: cow 1, buffalo 1.25, goat/sheep 0.2; `max_heads` ignored); only on `allows_livestock` vehicles; **never on board with produce/goods** (two count dimensions, checked at each pickup).
- **Time:** travel minutes + 15 min service per stop; pickup and drop within [ready, deadline]; vehicle within its availability.
- **Compatibility:** shipment allowed only on vehicles that fit its weight (and livestock space).
- **Unserved:** allowed with ₹50,000 penalty (×2 for perishable).
- **Objective:** minimise Σ (km × rs_per_km + driving min × rs_per_min) + penalties, with rs_per_km = diesel ÷ kmpl + wear and rs_per_min = driver ₹/h ÷ 60 (settings.json).
- **Search:** parallel cheapest insertion, then guided local search, time-limited (default 10 s).

Cost sharing (default distance-weighted): share_i = trip_cost × (q_i × d_i) / Σ(q_j × d_j), where d_i is the shipment's direct pickup→drop km (summed over the drops of a multi-drop load). Alternatives: marginal cost, equal split. Each breakdown includes the shipper's solo-trip cost (nearest compatible vehicle) and `order_id`; plans carry an `orders` summary (price per order = Σ its lots).

Baselines: `solo` (nearest compatible vehicle, today's practice), `solo_cheapest` (cheapest compatible vehicle – conservative, eval only), `fcfs`.

Re-planning: keep accepted trips on still-available vehicles (shipments fixed to their vehicle), re-solve the rest, mark changed trips `proposed` for re-confirmation.

## 4. Data flow for one day

1. Shipments and vehicles for the day are loaded (data pack v2.1 via `app/pack.py`, or API).
2. `build_instance` makes the node list and distance/time matrices.
3. `POST /plans/{day}` runs OR-Tools (or a baseline) and creates `proposed` trips with stops, ETAs and price shares.
4. Transporter calls `POST /trips/{id}/accept` or `/reject`.
5. Cancellation / breakdown triggers `_replan`.

## 5. API (current)

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/health` | Liveness |
| GET | `/locations?type=`, `/vehicles`, `/shipments?day=` | Read data (each row has `source_label`) |
| GET | `/users?role=`, `/users/{id}` | Users (no phone; verification number masked) |
| GET | `/orders?day=` | Bookings grouped by `order_id` with prices from the day's plan |
| GET | `/farm-jobs?status=` | Farm-work requests (demo data) |
| GET | `/settings`, `/data/sources` | Reference values; real vs demo labels, pack checks + independent re-check |
| POST | `/shipments` | Book an order: `destinations[]` (1 = S2/S3, 2–3 = S1 multi-drop) or `drop_id`, `load_type` produce/goods/livestock (`heads`; 400 if no vehicle has the space), lots split by size |
| POST | `/vehicles` | Add a vehicle (specs default from settings.json) |
| GET | `/rejections?day=` | Rejection log |
| POST | `/plans/{day}?method=ortools\|fcfs\|solo&share_method=` | Plan a day |
| GET | `/plans/{day}` | Current plan |
| GET | `/compare/{day}` | Solo vs FCFS vs OR-Tools metrics |
| POST | `/trips/{id}/accept`, `/trips/{id}/reject` (optional `{reason}`; 409 unless proposed) | Transporter decision |
| GET | `/plans/{day}/geojson` | Trips as map lines (loaded / return / empty) |
| POST | `/vehicles/{id}/unavailable?day=` | Breakdown → re-plan |
| POST | `/shipments/{id}/cancel` | Cancel → re-plan |

## 6. Data model

See `backend/db/schema.sql` (V1, checked to load in Postgres 16): `locations` (PostGIS point, type, block, coord_source), `users` (role farmer/fpo/merchant/input_dealer/driver, verification, land_acres, ratings), `vehicles` (mileage, fuel, livestock units, implements, driver_hours_today), `shipments` (order_id, load_type, heads, ordered `destinations[]`, `drop_id` for single drops), `trips`, `trip_stops`, `price_shares`, `events`, `rejections`, `ratings`, `farm_jobs`, `mandi_demand`. Every synthetic row has `is_synthetic = true`; locations are real. The API still runs in memory from `data/pack/` (`app/pack.py`).

## 7. Environment

- Python 3.12 via **uv** (`pyproject.toml`, `uv.lock`). Run from repo root: `uv sync`, `uv run uvicorn app.main:app --app-dir backend --reload`.
- Runs as a plain local web server; Docker only for optional PostGIS and OSRM (`docker-compose.yml`).

## 8. Next architectural steps

1. Persist plans and trips in PostGIS.
2. OSRM with the Rajasthan extract for real road distances.
3. Auth (see SECURITY.md).
4. Frontend calling the API; voice agent wired to an LLM provider.

## 9. Planned for the expanded scope (16 Dec, tickets V1–V9)

- **Settings (done in V1):** `backend/app/settings.py` loads `data/pack/reference/settings.json` (diesel, vehicles, yields, margins, farm-work rates, livestock, traffic). No hard-coded numbers.
- **Seed data (done in V1):** `data/pack/synthetic/*.csv` (pack v2.1: fixes verified, open points in `SCOPE_V2.md` §11; livestock capacity in `max_livestock_units`, FPO lots share `order_id`). Map locations = real PMGSY points (`synthetic/locations.csv`, types mandi / village / collection_centre / warehouse / cold_storage / veterinary).
- **Travel time:** OSRM time × Delhivery start-hour factor (`travel_time_factor_vs_osrm`, upper bound) **or** demo traffic factors – one provider per ETA, never both.
- **Optimizer:** per-vehicle `end_location` (start/end nodes differ); corridor filter (detour ≤ `max_detour_km`); livestock compatibility and never-mixed rule (done in V1, in livestock units).
- **Pricing:** `backend/optimizer/pricing.py` – trip cost from fuel + driver time + wear + tolls; distance-weighted share; role margin; solo cap; never above last confirmed price.
- **Providers (swappable):** `backend/app/verification.py` (`DemoVerifier`, `VERIFICATION_MODE=demo|live`), `backend/optimizer/traffic.py` (`DelhiveryFactor`, `DemoTraffic`, `TRAFFIC_MODE=delhivery|demo|google`).
- **New endpoints:** `POST /driver/route-loads`, `GET /driver/nearby-loads`, `POST /ratings`, `GET /admin/flags`, `POST /agent/message`, `GET /forecast`, farm-job endpoints.
- **New tables (done in V1):** `farm_jobs`, `ratings`, `rejections`; new columns on `users`, `vehicles`, `shipments`.
