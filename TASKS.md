# TASKS – RuralLoad AI feature tickets

Ordered by priority. Tick as done; move finished items to MEMORY.md's log. Last updated: 16 Dec 2026 (V1 done; next V2).

**16 Dec – scope expanded.** Work the **V tickets below in order** (they come before the old Phase 3–5 items).
Full spec and a ready prompt per ticket: `SCOPE_V2.md` §12. Cut order if behind: V8 → V7 → ML part of V5. Core demo = V1–V4 + V6.

**Gate – 19 Dec:** shared trips visible on the map from generated data. If missed, cut voice/ML/QUBO and polish the core.

## Done

- [x] T01 Repo setup with uv (`pyproject.toml`, `uv.lock`)
- [x] T02 Synthetic scenario generator (50 villages, 3 mandis, 40 vehicles, 30 days)
- [x] T03 OR-Tools PDPTW optimizer (capacity, time windows, compatibility, unserved penalties)
- [x] T04 Solo and FCFS baselines
- [x] T05 Cost sharing: distance-weighted, marginal, equal, with solo-trip comparison
- [x] T06 FastAPI: shipments, vehicles, plans, accept/reject, cancel, breakdown re-plan, compare
- [x] T07 End-to-end API test
- [x] T08 Multi-day comparison script (`eval/compare.py`)
- [x] T09 PostGIS schema, agent tool definitions, QUBO stub, forecast baseline stub

## Phase 1 – Core correctness (14–16 Dec)

- [x] T10 Cap each price share at the shipper's solo-trip cost; spread the difference over the others. Acceptance: `eval/compare.py` reports 0 shippers paying more than solo.
- [x] T11 Verify town coordinates on OpenStreetMap; fix `TOWNS` in the generator. (Muhana yard not in OSM – location confirmed by team: 26.80630, 75.74921)
- [x] T12 Add `GET /plans/{day}/geojson` returning trips as lines (loaded / empty / return legs) for the map.
- [x] T13 Return-load stats in metrics: return loads served, empty km saved vs no-return-load run.

## Phase 2 – Frontend (17–19 Dec)

- [x] T20 Next.js app scaffold + react-leaflet; `NEXT_PUBLIC_API_URL`.
- [x] T21 Dashboard: map with villages, mandis, trips; Plan day button; metric cards. **(gate)**
- [x] T22 Method switch Solo / FCFS / Optimized + comparison table.
- [x] T23 Transporter screen: proposed trips, accept / reject.
- [ ] T24 Farmer screen → **folded into V4** (Send goods form, price card, confirm).
- [ ] T25 "Vehicle breaks down" demo button → **folded into V4**.

## Phase V – Expanded scope (16 Dec plan, see SCOPE_V2.md)

- [x] V1a Docs updated with the expanded scope (SCOPE_V2.md, PRD, DESIGN, ARCHITECTURE, SECURITY, RULES, TASKS, MEMORY, HANDOFF).
- [x] V1b Data pack v2 (real PMGSY / VAHAN / Delhivery data) checked and docs updated (16 Dec).
- [x] V1c Data pack v2.1: problems 1–4 fixed in generate_pack.py, team Muhana point set, regenerated and re-checked (16 Dec).
- [x] V1 Data model + adopt `data/pack` v2.1 (settings.json for all numbers; livestock units; order_id lots; `_checks.json` test; source labels; re-measure compare.py). Done 16 Dec: 29 tests pass.
- [x] V1-fix Fixes 1–4 (16 Dec): cheapest-vehicle solo price everywhere (`pricing.py`); drops with quantities + `split_mode`; agent tools read order-with-lots; Delhivery hour factor on OSRM ETAs + driver cost.
- [x] V2 Driver modes D1/D2/D3 (vehicle ends at destination, corridor filter) + shipper S1 multi-drop / S2 / S3. Done 16 Dec (step 2a; S1–S3 booking from V1 + fix 2). Demo traffic on the fallback included. Polyline = straight segments (no OSRM).
- [x] V2-fix (2a-4) Fair traffic numbers: demo factors from settings, planner departure-hour factor + 10 % buffer, solo with the same times/windows, late count. Done 16 Dec.
- [x] V3 part 1 (2b-1): planner average factor over working hours; D1/D3 pricing (extra cost + 50 % of saving, capped at solo); minimum fare ₹200. Done 16 Dec. Left for 2b-3: breakdown card UI.
- [x] V3 part 2 (2b-2): margins = platform fee, cap-shortfall rule + platform_subsidy_rs, driver earnings (trip.money, order driver_rs), breakdown fields, D2 D1-style earnings, DEMO.md. Done 16 Dec.
- [x] Step 3a – Driver screen D1/D2/D3 (`/driver`), Accept via proposed trip + /trips/{id}/accept, load Reject (no penalty). Done 16 Dec. Next: 3b booking + breakdown card, 3c my trips + rating.
- [x] Step 3b – D1 accept-all (one trip, next search counts it), place-name fix, booking page `/book` with breakdown card, quote/confirm/cancel. Done 16 Dec. Next: 3c my trips + rating.
- [ ] V3 Pricing module (fuel/driver/wear/tolls, role margins, solo cap, never above last confirmed price).
- [ ] V4 Screens: role picker, driver tabs, Send goods + price card + confirm, My trips + rating, breakdown button.
- [ ] V5 Ratings, free rejection (reject excludes only that pairing), anti-cheat (quota + flags, GET /admin/flags).
- [ ] V5b Providers: DemoVerifier + traffic (Delhivery hour factor or demo factors – never both; 8 am vs 2 pm toggle), swappable by env.
- [ ] V6 Hindi voice bot (Web Speech hi-IN; LLM tools or keyword rules; read-back + हाँ).
- [ ] V7 AI/ML: serve forecast (T42c), ETA correction, load ranking, cancellation risk, best mandi (label synthetic).
- [ ] V8 Livestock, farm jobs (jutai/buai/katai), driving hours + helper cost.
- [ ] V9 Tests on 3–5 seeds (report a range), clean demo scenario, DEMO.md, screenshots, honest unfinished list.

## Phase 3 – Persistence and roads (20–22 Dec)

- [ ] T30 Wire API to PostGIS (psycopg); keep in-memory mode as fallback.
- [ ] T31 OSRM with Rajasthan extract; compare fallback vs road distances.
- [ ] T32 Demo accounts + role check on accept (transporter owns vehicle).

## Phase 4 – Voice and extras (23–24 Dec)

- [ ] T40 Pick Hindi STT/TTS and LLM providers; test on 10 village-style recordings.
- [ ] T41 Voice flow: create shipment → quote → read-back → confirm.
- [x] T42 Forecast: download AGMARKNET/CEDA arrivals for the 3 mandis; run moving-average baseline.
  - [x] T42a Training script `backend/ml/train_forecast.py` (XGBoost, GPU optional, vs moving average; `--selftest` on synthetic)
  - [x] T42b-data CEDA download complete for Jaipur, 6 crops, 2001–2025 (`data/raw/ceda_api/`)
  - [x] T42b Trained on all 6 crops (district level, weekly; test Nov 2024–Nov 2025). Per-crop choice: XGBoost for wheat/mustard/bajra, moving average for onion/potato/tomato; overall WAPE 0.384
  - [ ] T42c Mandi demand view: serve the per-crop forecast from the API (F10)
- [ ] T43 QUBO vs OR-Tools vs FCFS on 5 small instances (≤ 15 shipments); results table.
- [ ] T44 Benchmark `optimizer/pdptw.py` on Li & Lim PDPTW instances (and Solomon VRPTW as a check): gap to best-known solutions; results table. No training – solver validation.

## Phase 5 – Results and rehearsal (25–26 Dec)

- [ ] T50 Run `eval/compare.py --days 30`; make results slide (label synthetic).
- [ ] T51 Update deck (`RuralLoad_AI.pptx`) with screenshots and results.
- [ ] T52 Rehearse 5-minute demo twice; record a backup video.
- [ ] T53 Freeze code; tag `finale`.

## Field work (any day)

- [ ] T60 Ask the six problem-statement questions to at least 3 farmers and 2 transporters; record answers in MEMORY.md.
- [ ] T61 Phone 5 farmers + 3 drivers: typical load, price per trip, how often empty, max detour → replace pricing assumptions in settings.json.
- [ ] T62 Compare 5–10 route distances with Google Maps; record the ratio.
- [ ] T63 Record 10–20 real Hindi voice requests for V6 testing.
- [ ] T64 Download CEDA mandi prices (same API, price data type) for "best mandi to sell".

## Next session (order agreed 16 Dec, final)

1. [x] Unpool trips that cost more than their shippers' solo trips added up (eval: 15 / 32 all-capped trips over 15 days, traffic off / demo) – done 16 Dec (N1, `optimizer/unpool.py`); split 1 of 45 such trips in 30 day-runs: the free vehicles are dearer than the busy cheapest ones
   - [ ] N1b (proposed, not agreed): re-solve with costly pairs kept apart (`VehicleVar(p_a) != VehicleVar(p_b)`) so the solver can move the busy cheap vehicles
   - [x] N2 (inserted 16 Dec by the user's plan): request map on `/driver` (tab नक्शे पर लोड, `GET /requests/open?bbox`, public fields only) + farmer "ड्राइवर ढूँढ रहे हैं…" → "ड्राइवर मिल गया" on `/book` (`GET /orders/{id}/status`, polled every 3 s; driver details only for the order's shipper)
   - [x] Fix: an accept that lands while a re-plan is running is overwritten – N3a: one lock around plan-changing endpoints
2. [ ] Hindi voice bot (agent tools already return order + lots + price)
   - [x] N4a (16 Dec): 🔊 read aloud in Hindi – `frontend/lib/speech.ts` (speechSynthesis, hi-IN, rate 0.9; all spoken texts in one place; phone digit by digit, money "1,905 रुपये"), `components/SpeakButton.tsx` on driver cards (map, D1/D2/D3, live D3), farmer price card, "ड्राइवर मिल गया" card (+ auto-speak once, toggle "अपने-आप बोलें"), "📍 मेरी गाड़ी कहाँ है?" (speaks when pressed); spinner "जोड़ रहे हैं…" on live D3 add
   - [x] pytest-xdist for `-n auto` – added 16 Dec in S1 (PyPI was back): full suite 2 min 15 s instead of 8 min
   - [ ] Voice input (Hindi speech to text) + voice booking flow (T40/T41) – not started
3. [x] Start ride (live D3: used capacity from what is on board) + 15-min cancel window – done 16 Dec (N3a–N3c; only real GPS left)
   - [x] N3a (16 Dec): plan lock; trip states accepted → started → delivered (`/trips/{id}/start`, `/deliver`); order status 4 states; cancel window 15 min (`settings cancel_window_min`, backend 409 "रद्द करने का समय निकल गया", driver `/trips/{id}/cancel`); countdown on `/book` and `/transporter`; fake phones 90000 00xxx; `@pytest.mark.slow`
   - [x] Live D3 – N3c (16 Dec): "रास्ते में और लोड" on `/driver` मेरी ट्रिप for a started trip (`GET /trips/{id}/more-loads`, `POST /trips/{id}/add-load`, `optimizer/live.py`): free space = capacity − on board now, inserted after the stop it is heading to, agreed stops' windows + whole-route detour cap kept, joins the same trip, agreed prices unchanged
   - [x] N3c polish: demo speed ×10/×30/×60 on the map (`POST /trips/{id}/speed`), "आपसे पहले N पड़ाव" on the farmer card, truck "यात्रा शुरू नहीं हुई" before start, banner close saved (`POST /notices/{id}/ack`)
   - [x] Start / deliver / cancel buttons on the `/driver` screen – N3b (16 Dec): tab "मेरी ट्रिप" with Start ride, Next stop reached, Delivered, Cancel (countdown); plan and driver-mode trips
   - [x] N3b (16 Dec): demo tracking (no GPS) – `GET /trips/{id}/position` (driver + matched shippers only, 403 otherwise), `settings demo_speedup` 10, truck on `/book` and `/driver` every 3 s, "📍 मेरी गाड़ी कहाँ है?" card; driver cancel hides those loads for that vehicle only (planner + nearby + map); farmer cancel → banner "किसान ने बुकिंग रद्द की" on `/driver` (`GET /driver/trips`)
   - [ ] Real GPS (phone location) instead of the simulated position – not built
4. [ ] My trips (shipper and driver) + rating after delivery, ratings both ways
5. [ ] Reject → re-match the load; farmer quota in booking
6. [ ] Livestock booking click-through in the browser
7. [ ] Farm work booking + driving-hours limit
8. [ ] Chomu demo scenario (pack has ≤ 1 load/day on cc099 → Muhana; seed a corridor day)

## RESET 16 Dec – simple booking app (see PLAN.md; old version = tag `v1-optimizer`)

- [x] S1 (16 Dec): SQLite `data/app.db` (SQLModel, `backend/db/models.py`, `session.py`), created on API startup;
  tables users / vehicles / load_requests / ride_offers / ratings; seed `uv run python backend/db/seed.py`
  (14 users: 8 farmers incl. 3 with a vehicle + 6 riders, 9 vehicles, 12 open loads priced by `app/quote.py`);
  tests `test_app_db.py` (5). Tag `v1-optimizer` – the user runs it.
- [x] S2 (16 Dec): `app/simple_pricing.py` (pickup → drop on the smallest type that fits + margin, min fare ₹200; 12 seeded loads re-priced ₹200–796, `seed.py --reprice`), `/v2` router `app/simple_api.py` (login by phone, users, loads post/open/mine/get, accept first-come with 409, start, deliver, cancel 15-min rule, rides + loads along the route, ratings), plain page `/v2`; tests `test_simple_api.py` (7)
- [x] S3 (16 Dec): login `/v2` (phone or demo user tap, role picker for farmer+rider; S2 check page moved to `/v2/db`), farmer home `/v2/farmer` (माल भेजें + my loads), `/v2/farmer/new` (pickup pre-filled, mandi, crop/goods, qty stepper, ready time → price + breakdown → confirm), `/v2/farmer/load/[id]` (4-step status, driver card with phone + rating, 15-min cancel countdown, rate 1–5 + comment); API `/v2/places`, `/v2/items`, `/v2/quote`, rider rating + `my_rating` on loads; rider page is a placeholder until S4
- [x] S4 (16 Dec): `/v2/rider` with 3 tabs – 🔍 लोड खोजें (map pins + list, nearest to the rider's village first, "आप कमाएँगे" = driver share, grey "doesn't fit", tap → route line, ✓ स्वीकार करें picks the smallest own vehicle that fits, 409 → "किसी और ने पहले ले लिया"), 🛣️ मैं जा रहा हूँ (from = home, to, when, free space → `POST /v2/rides` → loads within 15 km detour, dashed A→B line), 🚚 मेरी ट्रिप (📞 farmer, ▶ start, ✓ delivered, give back within 15 min, rate the farmer); API `GET /v2/loads/open?rider_id=` (own loads hidden, pickup_km, fits), loads carry pickup_at / drop_at / earn_rs / farmer rating; `components/v2/V2Map.tsx`
- [x] S5 (16 Dec): simulated tracking `GET /v2/loads/{id}/track` (farmer + rider only; rider village → pickup → drop, straight line, 30 km/h × demo_speedup 10; waits at the drop until delivered) with 🚚 map, km / min, progress bar on the farmer status page and the rider trip card; 🔊 on price, driver-found (auto-read once, toggle saved), where, offer and trip cards; 🎤 `components/v2/VoiceBox.tsx` (Chrome SpeechRecognition hi-IN + type box) on the farmer form (home: "🎤 बोलकर बुक करें" opens it listening) and rider "मैं जा रहा हूँ"; `POST /v2/voice` rule-based sentence → fields (`app/simple_voice.py`, Devanagari → consonant skeleton vs pack names). Rating itself shipped in S3 (farmer) / S4 (rider)
- [x] S6 (16 Dec): `frontend/middleware.ts` sends `/`, `/book`, `/driver`, `/transporter` to `/v2` (old code untouched; `NEXT_PUBLIC_SHOW_V1=1` opens them again); `POST /v2/demo/reset {"confirm":"RESET"}` (`db.seed.reset`: delete all rows, seed again → 14 users, 9 vehicles, 12 open loads, ids from 1; refused if any user is not synthetic or env `RURALLOAD_ALLOW_RESET=0`) + 2-tap button "↺ डेमो फिर से शुरू करें" on the login page; "🚚 मेरी गाड़ी खाली जा रही है" `/v2/farmer/empty` for farmers who own a vehicle (card on farmer home, tile in the role picker; ride form + 🎤 → loads on the way → accept → मेरी ट्रिप), "आप N लोड ले जा रहे हैं" note on farmer home; ride cards/form moved to `components/v2/RideParts.tsx`
- [x] S7a (16 Dec): `GET /v2/forecast` (`app/simple_outlook.py`): real CEDA Jaipur weekly arrivals (to 2 Nov 2025) + 59 SYNTHETIC weeks (same week a year back × seeded ±15 % noise) → next 4 weeks per crop with the method the real back-test picked (XGBoost `models/forecast_xgb.json` for wheat / mustard / bajra, 4-week average for onion / potato / tomato) → busy / normal / quiet vs the last 52 weeks; cached per day. Card "📈 मंडी में आने वाला माल" (`components/v2/ForecastCard.tsx`, "AI अनुमान" tag, 🔊, synthetic label + tested error 34–43 %) on the rider find tab (open) and farmer home (folded)
- [ ] S7b Optimizer suggests loads to take together on a ride (suggested)
- [ ] S7 DEMO.md for the new flow (suggested)
- [ ] S8 No-internet plan: cached map tiles, typed voice fallback, tracking speed switch (suggested)
