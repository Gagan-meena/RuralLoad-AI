# HANDOFF – RuralLoad AI (updated 16 Dec 2026, session 3: V1 done)

Read this first in a new chat, then **`SCOPE_V2.md`**, `TASKS.md` and `MEMORY.md`. Everything else is in
`PRD.md`, `ARCHITECTURE.md`, `RULES.md`, `DESIGN.md`, `SECURITY.md` – all at the **repo root**
(the `docs/` folder is empty; prompts that say `docs/X.md` mean `X.md` at the root).

## 1. Where we are

- **Deadline pressure:** finale demo 27 Dec 2026, Bangalore Palace. The team's plan was to build the expanded scope in one long day (timetable in `SCOPE_V2.md` §9).
- **Done:** Phase 1 core (T10–T13), dashboard (T20–T22, 19 Dec gate met), **transporter screen T23** (`/transporter`), real-data forecast (T42).
- **Scope expanded on 16 Dec** – driver modes D1/D2/D3, shipper S1/S2/S3, livestock, farm work, mileage pricing with farmer/merchant margins, anti-cheat, ratings, free rejection, demo traffic, Hindi voice, more ML. **All of it is in `SCOPE_V2.md`** with a ready prompt per ticket (§12).
- Docs already updated for the new scope (V1a ticked). **V1 done (session 3)**: API, eval and dashboard run on pack v2.1; §11 items 5, 7, 9 and 15 handled. V2 done (step 2a: driver modes D1–D3, demo traffic). 2b-1 and 2b-2 done (D1 pricing, min fare, margins = platform fee, shortfall rule, driver earnings; see DEMO.md). Steps 3a–3b done (`/driver`, `/book`), wrap-up W done (DEMO.md 'Not done yet'). **Next-session order:** unpool trips that cost more than their shippers' solos together → voice bot → start ride (live D3) + 15-min cancel window → My trips + rating → reject re-match + quota → livestock click-through → farm work + driving hours → Chomu demo scenario (details in TASKS.md). Then the rest of V4 → V9.
- Data pack **v2.1** (more real data; problems 1–4 fixed and re-checked 16 Dec, Muhana at the team point): `data/pack/` – `real/` (CEDA monthly arrivals, PMGSY facilities, VAHAN registrations, Delhivery trips), `reference/settings.json`, `synthetic/` (locations are real PMGSY points). Check results and open points in `SCOPE_V2.md` §11. Regenerate with `uv run python data/pack/generate_pack.py` (writes `synthetic/_checks.json`). Leftovers at the root: `ruralload_data_pack.zip` (v1) and an empty `ruralload_data_pack/` – ask before deleting.
- Tests: `uv run pytest -q` → **50 passed** (~180 s). Frontend: `npx tsc --noEmit` and `npm run lint` clean.
- **Git since 16 Dec** (branch `main`, first commit `2f29e71`, made by the user). The user commits themselves; give them the message and steps.
- Servers: session 3 started backend :8000 and frontend :3000 for the user's localhost check (in-memory state; restart = fresh plans).

## 2. How the user works

- Go **task by task**; after each task the user checks it on **localhost**, so always end with "how to see it" (URL + clicks).
- Tick the ticket in `TASKS.md` and add a line to `MEMORY.md` after each task.
- The user pastes terminal output (training runs etc.) and expects it to be checked critically. Two earlier "good" training results were artefacts – always check the data before believing a score.
- Numbers must be measured and labelled synthetic where they are (PRD rule 6).
- The user pastes long plans from another assistant. Check them against verified facts (§5) before building – on 16 Dec the plan's data pack had wrong Muhana coordinates, impossible livestock loads and a monthly arrivals file that must not be used for training.
- Expected pace: one V ticket at a time, test, then show on localhost before the next.

## 3. Run it

```bash
# repo root
uv sync
uv run uvicorn app.main:app --app-dir backend --reload        # http://127.0.0.1:8000/docs
cd frontend && npm install && npm run dev                      # http://localhost:3000
uv run pytest -q
uv run python eval/compare.py --days 3 --time-limit 5          # solo vs FCFS vs OR-Tools + return-load effect
uv run python data/pack/generate_pack.py --out /tmp/x     # regenerate the pack elsewhere (same seed → identical); CSVs only written if checks pass
```
Start both servers yourself if the user wants to check something; ask before stopping theirs. For click-through tests use a separate backend :8001 + frontend copy :3001.

## 4. What was built this session (files)

| Area | Files | Notes |
| --- | --- | --- |
| Fair price cap (T10) | `backend/optimizer/core.py` (`cap_at_solo`), `backend/tests/test_cost_sharing.py` | Capped shippers pay their solo cost; excess spread by weight; breakdown shows `share_before_cap_rs`, `capped_at_solo` |
| Re-plan lock | `backend/optimizer/pdptw.py` | Vehicles with accepted trips carry only their accepted shipments (an accepted trip never changes without consent) |
| OSM towns (T11) | `data/generator/generate.py` | Nominatim coords; Muhana confirmed by team: 26.80630, 75.74921 |
| GeoJSON (T12) | `backend/app/geo.py`, `GET /plans/{day}/geojson`, `backend/tests/test_geojson.py` | One line per leg: `loaded` / `return` / `empty`; baselines now have stops (`stops_from_nodes`) |
| Return loads (T13) | `core.summarize`, `GET /compare/{day}`, `eval/compare.py` | Adds `ortools_no_return_loads` row + `return_load_effect` incl. cost vs separate trips |
| Transporter (T23) | `frontend/app/transporter/page.tsx`, `components/TransporterView.tsx`, `components/TopBar.tsx` | Reject takes `{reason}`; vehicle is off the plan for the day; 409 unless proposed |
| Dashboard (T20–T22) | `frontend/` (Next.js 15.5, react-leaflet 5): `components/Dashboard.tsx`, `TripMap.tsx`, `CompareTable.tsx`, `lib/api.ts`, `app/globals.css` | DESIGN.md colours; OSM tiles greyed via CSS (CARTO light now needs an API key) |
| CEDA download | `data/scrapers/ceda_download.py` | `--mode api` (default) – see §5 |
| Forecast | `backend/ml/train_forecast.py` → `models/` | XGBoost vs moving average vs same-week-last-year; per-crop choice in `models/forecast_metrics.json` |

## 4b. What V1 built (session 3)

| Area | Files | Notes |
| --- | --- | --- |
| Settings | `backend/app/settings.py` | Reads `data/pack/reference/settings.json` (`PACK_DIR` env). Vehicle cost = diesel ÷ kmpl + wear per km + driver ₹/h; `routing_fallback` (×1.3, 30 km/h) added to settings |
| Pack loader | `backend/app/pack.py` | CSVs → in-memory scenario; `origin` pack/user; `check_pack` (independent re-check, all 0 except muhana 1); `public_user` hides phone, masks IDs |
| Optimizer | `optimizer/core.py`, `pdptw.py`, `baselines.py`, `distances.py` | kg / livestock centi-units; livestock never on board with produce/goods; multi-drop = drop run (one pair; per-drop nodes with same-vehicle constraint made OR-Tools serve nothing); `solo_cheapest` baseline |
| API | `backend/app/main.py`, `orders.py`, `geo.py` | `POST /shipments` v2 (destinations[], livestock heads, lots); `/users`, `/orders`, `/farm-jobs`, `/settings`, `/data/sources`, `/rejections`; plans have `orders`, stops have `quantity_qtl` |
| DB | `backend/db/schema.sql` | V1 model; validated in a throwaway postgres:16 container (PostGIS types stubbed) |
| Pack | `data/pack/generate_pack.py` | Buffers CSVs, writes only after checks; `--out DIR` |
| Frontend | `lib/api.ts`, `TripMap.tsx`, `Dashboard.tsx`, `TransporterView.tsx`, `globals.css` | Marker style per PMGSY type, permanent labels for mandis only; source banner; livestock / multi-drop chips |
| Tests | `test_pack.py`, `test_planner_pack.py`, `test_api_pack.py` (+ old ones moved to the pack) | |

## 5. Data facts (hard-won – don't rediscover)

- **CEDA Agri-Market** (agmarknet.ceda.ashoka.edu.in): downloads need a one-time sign-in (email + organisation + terms + **OTP typed by the user**). Session is stored in `data/scrapers/.ceda_profile/` (git-ignored, personal – never publish). Never fill the OTP or a user's details without them asking.
- The popup's date field rejects old start dates → use **API mode**: `POST /api/quantities` from inside the signed-in page, body
  `{state_id 8, district_id 110, commodity_id, start_date, end_date, data_type "quantity", chart_type "datadownload", calculation_type "d"}`.
  IDs: wheat 1, mustard 12, onion 23, potato 24, bajra 28, tomato 78 (lookups return `census_state_id` / `census_district_id`).
- **API returns max 1,000 rows, newest first** → script halves windows that hit the cap. Verified: 24 months of wheat 2016–18 match the monthly reference exactly.
- Downloaded: `data/raw/ceda_api/jaipur_<crop>_quantity.csv` – daily per market, ~90k rows, 2001–2025. Grains 17 markets; vegetables 4–5 markets, dense only from Nov 2014. **All crops miss 31 May–5 Aug 2024 at source.**
- `data/raw/agmarknet/` = the user's older manual downloads: **capped and gappy – do not train on it.**
- Overpass API was overloaded; Nominatim works (1 req/s, generic User-Agent).
- **Data pack (`data/pack/`, 16 Dec):** real values in `reference/settings.json` (diesel ₹98.25/L Jaipur 12 Dec 2026; Tata Ace 7.5 qtl, Bolero Pik-Up 15 qtl / 14.3 kmpl; yields; farm-work rates). Pack v2 adds real PMGSY locations, VAHAN fleet mix and Delhivery travel-time factors (upper bound: parcel trucks incl. hub waiting – never stack with demo traffic). v2.1: one `mandi-muhana` at the team point 26.80630, 75.74921 (set in `settings.json → locations.muhana_mandi`); livestock in units (`max_livestock_units`, not `max_heads`); FPO lots share `order_id`. Open points in `SCOPE_V2.md` §11. `real/arrivals.csv` is monthly – never train the forecast on it.

## 6. Results so far

**Pack v2.1 (V1, 1–3 Dec, 10 s):** OR-Tools ₹94–115/qtl vs solo nearest vehicle ₹170–240 (45–52 % lower) vs **solo cheapest vehicle ₹123–146 (21–23 % lower – use this in the pitch)**; 0 unserved; utilization 0.40–0.48 vs 0.21–0.25; 14–16 vehicles vs 41–45. Details in MEMORY.md.

**Old generator scenario (tempo 25 qtl) – no longer applies:**

**Synthetic optimizer (1 Dec, 5 s limit):** Optimized ₹78/qtl vs Solo ₹131 (40% less), utilization 49% vs 25%, empty share 25% vs 51%, 10 vs 30 vehicles, 0 shippers above solo cost.
Return loads: 4/4 carried for ₹3,612 extra vs ₹7,646 as separate trips. Empty km for return loads is mixed – **don't headline empty km**.

**Forecast, real CEDA data, Jaipur district weekly, test Nov 2024–Nov 2025 (WAPE, lower = better):**
wheat 0.34 / mustard 0.34 / bajra 0.41 with XGBoost (beats moving average 0.51 / 0.47 / 0.68);
onion / potato / tomato: moving average wins (0.43 / 0.38 / 0.36). Per-crop best overall 0.384.
The user's "GPU" run actually ran on CPU (NVIDIA driver not loaded; `nvidia-smi` fails) – irrelevant, it trains in seconds.

## 7. Open items / questions

- **V1–V9 (`SCOPE_V2.md`) come first**; T24–T25 are folded into V4, T40–41 into V6, T42c into V7.
- Still open after that: T44 Li & Lim benchmark (Li & Lim PDPTW, Solomon VRPTW, VRP-REP – for **solver validation, not training**).
- T42c detail: load `models/forecast_xgb.json` + metrics; moving average for vegetables.
- Deferred: PostGIS (T30), OSRM road distances (T31), auth (T32).
- Field work (T60–T64): calls to farmers/drivers, distance check vs Google Maps, Hindi recordings, CEDA prices.
- Unknown: exact prototype-round artefacts (repo / video / deck).

## 8. Gotchas

- (session 3, fixed) Solo price = cheapest compatible vehicle everywhere (`optimizer/pricing.py`). The stricter cap leaves 1–4 % of trip cost uncovered – V3 decides who carries it.
- (session 3) Hour factor: real Delhivery factor on OSRM times; fallback with `TRAFFIC_MODE=demo` (default) = settings `traffic_demo_factors` (8 am slower than 2 pm). Planner per vehicle = average factor over its working hours × 1.10; `late` counted. Demo: 14–23 %, 3 unserved, 1 late for every method; `TRAFFIC_MODE=off` → 0 / 0, 21–24 %.
- (session 3) No `PLAN.md` exists; pasted instructions cite `docs/PLAN.md` – ask the user for it if a step depends on it.
- (session 3) `vehicles.csv` still has `max_heads`; the loader ignores it on purpose.
- (session 3) `POST /shipments` now returns `{order_id, lots, quantity_qtl, shipments: [...]}` (was one shipment).

- API state is in memory: any backend restart (incl. `--reload` after editing `backend/`) loses plans and accept / reject state.
- Re-plan gives every trip a new id (accepted ones too); `POST /plans/{day}` from the dashboard re-plans from scratch and resets accepted trips to proposed.
- For click-through tests, use a separate backend (:8001) + frontend copy (:3001) so the user's live demo state isn't changed.
