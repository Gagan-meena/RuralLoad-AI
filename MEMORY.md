# MEMORY – decisions, status and history

Running memory for the project. Newest entries at the top of each section. Last updated: 16 Dec 2026 (V1).

## Current status (16 Dec 2026)

- **Scope expanded 16 Dec** (team plan): driver modes D1–D3, shipper modes S1–S3, livestock, farm work, mileage pricing with farmer/merchant margins, anti-cheat, ratings, free rejection, demo traffic, Hindi voice, more ML. Full plan: `SCOPE_V2.md`; tickets V1–V9 in TASKS.md. **V1 done (16 Dec); next: V2.**
- API, dashboard and eval now run on data pack v2.1 (`backend/app/pack.py`); the old generator scenario is no longer used.
- Built so far: optimizer + baselines + cost sharing with solo cap, API, map dashboard (`/`), compare table, transporter screen (`/transporter`), real-data forecast (not yet served).
- Data pack **v2.1** at `data/pack/` (real PMGSY locations, VAHAN fleet mix, Delhivery travel-time factors + synthetic bookings); problems 1–4 fixed and verified 16 Dec; open points in SCOPE_V2 §11.
- Optimizer results re-measured on the pack (V1, table below). Older rows are for the old generator scenario and no longer apply.

## Status 14 Dec 2026 (history)

- Idea round submitted 20 Nov 2026 (problem 5.3). Now in prototype round; finale 27 Dec 2026, Bangalore Palace.
- Backend core working: generator, OR-Tools optimizer, baselines, cost sharing, FastAPI, test passing, uv environment.
- **Deadline: 15 Dec 2026 (per team, 14 Dec)** – compressed plan: finish Phase 1, build the map dashboard (Phase 2), real-data forecast, Li & Lim solver benchmark. PostGIS, OSRM, auth and voice deferred.
- Done: T10 price cap. Forecast training script works (selftest on SYNTHETIC data: XGBoost MAE 67 vs moving average 87 t/week – pipeline check only, not a result).

## Key decisions

| Date | Decision | Why |
| --- | --- | --- |
| 16 Dec 2026 | N3a: one `threading.RLock` (`PLAN_LOCK`, decorator `_locked`) around every endpoint that changes plans or bookings (shipments, vehicles, plans, quote, confirm, cancel, accept, reject, offers, load reject, unavailable, start, deliver, trip cancel). Re-plan keeps committed trips (accepted / started / delivered) with id, status and times, and an unchanged proposed trip (same vehicle + same loads) keeps its id so an Accept sent meanwhile still finds it | The N2 race: accept written into the old plan, lost when the 10 s re-plan saved |
| 16 Dec 2026 | Trip states proposed → accepted (`accepted_at`, `cancel_until`) → started → delivered; driver-only = body `vehicle_id` must match (403; no auth yet). Order status = least advanced lot. Cancel: free before accept; after accept driver (`POST /trips/{id}/cancel`) or shipper (`/orders/{id}/cancel`, `/shipments/{id}/cancel`) only within `cancel_window_min` (15, settings); never after start → 409 "रद्द करने का समय निकल गया · …". Driver cancel of a plan trip = like reject (vehicle off for the day, loads re-planned); of a driver-mode trip = loads open again | Step N3a |
| 16 Dec 2026 | Re-plan with pinned accepted trips: if OR-Tools' first-solution heuristic finds nothing, solve again starting from the committed trips' own routes (`pdptw.solve(initial_routes=)`) | N3a tests: a 3-stop accepted trip made every later quote fail with "No feasible plan found" (500) – pre-existing |
| 16 Dec 2026 | Demo tracking (N3b): position is simulated along the trip's straight-line legs (× road_factor, 30 km/h, planned stop gaps) from `started_at`, sped up by `settings demo_speedup` (10: 1 real min = 10 demo min). Labelled "डेमो ट्रैकिंग (GPS नहीं)" everywhere. Only the vehicle's driver and shippers with a load on the trip may read it (403); a shipper sees only their own pickup/drop, not other loads. "Next stop reached" (`POST /trips/{id}/arrive`) jumps the simulated clock to that stop | Step N3b; no GPS in the demo |
| 16 Dec 2026 | Driver cancel (N3b) now hides that trip's loads for that vehicle only (`load_rejections`, passed to OR-Tools and unpool as banned vehicle–load pairs); the vehicle is **not** taken off for the day any more (changes N3a) | Step N3b |
| 16 Dec 2026 | Farmer cancel within the window writes a driver notice (`STATE["driver_notices"]`), shown as a red banner on `/driver` on any tab; a driver-mode trip drops that load (and is cancelled if empty) | Step N3b |
| 16 Dec 2026 | Synthetic phones are 9000000001–9000000119 ("90000 00xxx"); generator keeps its random draws so the rest of seed 42 is byte-identical | N3a: clearly fake |
| 16 Dec 2026 | N2: `GET /requests/open?day&bbox=min_lon,min_lat,max_lon,max_lat[&vehicle_id]` returns an allow-list of public fields (load, pickup village + point, destinations, times; with a vehicle: earnings/price as in D2 and `fits`). A user booking appears only after Confirm; pack loads always. `GET /orders/{id}/status?user_id` = searching / driver_found (every lot on an accepted plan or driver trip); started / delivered reserved for start ride. Driver name, phone, vehicle, rating only when `user_id` is the order's shipper (no auth yet: `user_id` stands in for the demo login). "Drivers asked" = vehicles that fit, based within `driver_modes.nearby_radius_km` (25, settings) road km of the pickup – the request is shown to them, nobody is notified | Step N2; SECURITY §2/§5: phone only after accept |
| 16 Dec 2026 | Unpool (N1): after OR-Tools, split a 2+-shipper trip that costs more than Σ its shippers' cheapest-vehicle solos onto the cheapest compatible on-time free vehicles; keep it if any shipper has no free vehicle **or the free solos would not cost less than the trip** (added – otherwise a split raises cost and subsidy). Accepted trips never split. Pricing rules unchanged | Step N1; subsidy goes down only if the split is cheaper |
| 16 Dec 2026 | **Build target is 17:00 today** (16 Dec) | User's timetable (step 2a-4); PLAN.md, which says 23:00, is not in the repo |
| 16 Dec 2026 | `solo_cheapest_price` is the only solo price (cap, saving, breakdown, eval). Since 2a-4 it is the cheapest compatible vehicle that meets the time window with the same planned times as OR-Tools (cheapest compatible if none can – so the cap always exists); `solo_nearest` is an eval reference only | Fix 1 + 2a-4: same yardstick everywhere, fair comparison |
| 16 Dec 2026 | Multi-drop: per-drop quantity; equal split only when none is given (`split_mode` equal_default); quantities that don't add up → 400 | Fix 2 |
| 16 Dec 2026 | Real Delhivery hour factor on OSRM times only. Fallback with `TRAFFIC_MODE=demo` uses settings `traffic_demo_factors` (07–10 ×1.4, 17–20 ×1.3, legs to/from a mandi 05–09 ×1.25, else 1.0) – 8 am slower than 2 pm. Never both | Fix 4 + 2a-4 (the Delhivery ÷ lowest shape had 2 pm slower than 8 am and includes hub waiting) |
| 16 Dec 2026 | Planner: each vehicle's travel times × **average demo factor over its working hours** (15-min steps) × (1 + `traffic_buffer_pct`/100, 10); real ETAs use each leg's own hour; late arrivals counted (`late`) | 2b-1, replaces the departure-hour rule (2a-4), which left 8 loads unserved for every method |
| 16 Dec 2026 | Whole D1/D3 route capped at direct km + max_detour_km (15) | 2a: per-load filter alone allowed +87.5 km |
| 16 Dec 2026 | D3 skips livestock (what is on board is not known to be livestock-safe) | Never mixed |
| 16 Dec 2026 | cc099 (Biharipura collection centre, 4.4 km from Chomu) stands in for Chomu – no Chomu in the pack | Tests / demo corridor Chomu → Muhana |
| 16 Dec 2026 | Return loads are not a pitch number | Pooled vs separate flips between runs and settings |
| 16 Dec 2026 | D1/D3 price (`pricing.d1_prices`, `pricing_mode` d1_extra_cost): extra cost = route − direct A→B, split by qty × direct km; price = share + `d1_saving_split` (0.5) × (solo − share), capped at solo. Shared trips keep `pricing_mode` shared_trip | 2b-1: the driver goes anyway, his own trip is not charged |
| 16 Dec 2026 | Minimum fare `pricing.min_fare_rs` 200, never above solo. Shared trips: the floor is part of the cap redistribution (floored loads pay 200, the others pay less, Σ = trip cost; `trip_overcollected_rs` only if the fares alone exceed the trip). D1: applied per load | 2b-1; a flat floor over-collected ₹92 on 1 Dec |
| 16 Dec 2026 | Margin = platform fee (never a second fee): price = base × (1 + margin[role]) (farmer/FPO 5 %, merchant/input dealer 15 %); driver gets the base; cap price ≤ solo × (1 + same margin) ⇔ base ≤ solo; min fare ₹200 on the price (base floor = 200 ÷ (1 + margin)); price rounded once, fee = price − base | 2b-2 (user) |
| 16 Dec 2026 | Cap shortfall: uncapped shippers on the same trip first (within their caps), then that trip's platform fees; `platform_subsidy_rs` if not enough; the driver always gets the full trip cost (`trip.money`) | 2b-2 (was PROPOSED) |
| 16 Dec 2026 | D2 earnings = D1-style base from the vehicle's position (`from_id`, default home): extra cost = run to pickup and drop (no return) + 50 % of (solo − extra), capped at solo | 2b-2; solo price overstated earnings |
| 16 Dec 2026 | Platform fee shortfall stays per trip (no pooling across the day); eval shows daily net platform money | User 2b-2 review: easier to explain |
| 16 Dec 2026 | Driver-mode Accept = `POST /driver/offers` (creates a PROPOSED trip, id `drvNNNNN`, re-solved with just those loads) then `POST /trips/{id}/accept` (RULES rule 2). Accepted driver trips take their loads and vehicle out of the day's plan / re-plan. Load Reject = `POST /loads/{id}/reject`: logged, hidden for that vehicle only, no penalty, no re-plan | Step 3a |
| 16 Dec 2026 | D2 searches from the vehicle's home (no GPS) – said on screen | Step 3a review |
| 16 Dec 2026 | D1/D3 several loads = one trip: "सभी स्वीकार करें" sends all as one offer; later searches on the same A→B keep the accepted loads on the route (agreed prices, `accepted: true`), count their space (free = capacity − used − accepted qtl) and time; accepting more makes one trip with all loads that `replaces` the old one (old → status "replaced") | Step 3b |
| 16 Dec 2026 | Booking: POST /shipments → POST /orders/{id}/quote (planned into the day, keeps accepted trips) → POST /orders/{id}/confirm (RULES rule 3; 409 until every lot has a vehicle) or /cancel | Step 3b |
| 16 Dec 2026 | Short place names: when the short form is a generic word (a PMGSY village literally named "Mandi", Phagi) show the full name | Step 3b |
| 16 Dec 2026 | Pitch: quote both 21–24 % (traffic off) and 14–23 % (demo) until the 5-day × 3-seed eval; demo-traffic failures named in DEMO.md | 2b-2 review |
| 16 Dec 2026 | D1/D3: per-load detour ≤ max_detour_km (settings `driver_modes`, 15) **and** whole route ≤ A→B + max_detour_km; vehicle ends at B; a load is taken only if it pays (unserved penalty = its solo price) | Per-load filter alone let a livestock truck run Muhana → back north → Muhana (+87.5 km) |
| 16 Dec 2026 | **One solo price everywhere = cheapest compatible vehicle** (`optimizer/pricing.py: solo_cheapest_price`): cap, saving, breakdown, `solo` baseline, eval. Nearest-vehicle solo kept only as `solo_nearest` (eval reference) | User fix 1; nearest solo overstated savings |
| 16 Dec 2026 | Delhivery start-hour factor applied to **OSRM times only**: per-leg factor on stop ETAs and driver-time cost; solver plans with the day's max factor (2.31) so windows hold. Not applied on the straight-line fallback (the current demo mode) | User fix 4, kept consistent with the earlier decision (upper bound; no double counting) |
| 16 Dec 2026 | Multi-drop booking: `destinations: [{location_id, quantity_qtl}]`; all quantities or none (`split_mode` given / equal_default); must add up to the total | User fix 2 |
| 16 Dec 2026 | Report savings against **both** solo baselines: nearest vehicle (today's practice) and cheapest vehicle (conservative); pitch the conservative one | Nearest solo puts most small loads on tractor-trolleys (₹170–240/qtl); cheapest solo is ₹123–146/qtl – the saving drops from 45–52 % to 21–23 % |
| 16 Dec 2026 | Multi-drop (S1) = one pair whose drop is a *drop run* (shortest order from pickup); load split equally unless `drop_quantities_qtl` given | Separate per-drop pairs with a same-vehicle constraint made OR-Tools serve nothing; the pack has no per-drop quantity |
| 16 Dec 2026 | Livestock: space in units (`max_livestock_units`), never on board with produce/goods (enforced in the solver) | §11 item 5; without the rule the solver mixed them on 12 routes in 12 livestock days (mutation check) |
| 16 Dec 2026 | Vehicle cost = diesel ÷ kmpl + wear per km + driver ₹/h × driving time, from settings.json; straight-line fallback (×1.3, 30 km/h) moved to `settings.json → routing_fallback` | Rule 7 (no hard-coded numbers); V3 adds margins, tolls and the breakdown |
| 16 Dec 2026 | Orders over one lot are split into lots (FPO: `fpo_lot_max_qtl` 30; others: largest vehicle 40) sharing `order_id`; priced per order = Σ lots | §11 item 7, same rule as the pack |
| 16 Dec 2026 | Scope expanded to SCOPE_V2.md; V1–V9 before old Phase 3–5 tickets; cut order V8 → V7 → V5 ML | Team plan for the finale; core demo = V1–V4 + V6 |
| 16 Dec 2026 | Finale defaults: OSM + OSRM (straight-line fallback), demo time-of-day traffic, browser Web Speech hi-IN, simulated ID checks – all labelled "demo", swappable by env | Real traffic needs a paid key, real ID checks need government access |
| 16 Dec 2026 | Pricing: trip cost = fuel (diesel ÷ kmpl) + driver time + wear + tolls; share distance-weighted; margin farmer/FPO 5 %, merchant/dealer 15 %; solo cap; never above last confirmed price; values from settings.json | Team plan; margins and rates are assumptions until field calls |
| 16 Dec 2026 | Adopt data pack v2's real PMGSY locations for the map; one Muhana at the team point (26.80630, 75.74921), merging the pack's duplicate `mandi-sanganer-13` | Real coordinates; pack's indiamapia Muhana is 3.4 km off, PMGSY's is 0.6 km off |
| 16 Dec 2026 | Pack v2.1: livestock capacity in livestock units (cow 1, buffalo 1.25, goat/sheep 0.2); FPO orders over 30 qtl split into lots sharing `order_id`; synthetic farmers ship ≤ 80 % of land × yield | Removes impossible loads and false quota flags; team Muhana point now lives in `settings.json` |
| 16 Dec 2026 | Delhivery actual/OSRM factor (~1.8–2.3×) used as an upper bound on OSRM times only, never stacked with demo traffic | Hub-to-hub parcel trucks incl. waiting; stacking would double-count delay |
| 16 Dec 2026 | VAHAN-based "≈ half tractor-trolleys" fleet mix shown as an assumption | Based on agricultural-tractor registrations (mostly farm use), not freight fleet in use |
| 16 Dec 2026 | Forecast stays trained on daily CEDA data; the pack's monthly arrivals.csv only for "busy months" | Monthly → weekly resampling produced fake results before |
| 16 Dec 2026 | Models trained on synthetic data (ETA, ranking, cancellation, fraud) are shown as pipeline demos, never as real accuracy | They only learn back the generator's rules |
| 16 Dec 2026 | Free rejection planned (V5): reject excludes only that trip/load pairing, not the vehicle for the day | "No penalty" rule conflicts with T23's whole-day exclusion |
| 16 Dec 2026 | Reject = vehicle off the plan for that day, then re-plan; only `proposed` trips can be rejected (409 otherwise) | SECURITY.md §5; an accepted trip is a commitment, so it can't be rejected (late cancel is a separate flow) |
| 16 Dec 2026 | Forecast method chosen per crop by held-out WAPE (XGBoost for grains/oilseed, moving average for vegetables) | Model only beats the simple baseline on seasonal crops |
| 16 Dec 2026 | Re-planning locks vehicles with accepted trips to exactly their accepted shipments | An accepted trip must never change without the transporter's consent (rule 2); only affected shipments move |
| 14 Dec 2026 | Shares capped at solo cost; excess spread by weight; breakdown shows share before cap | Rule 1 + fairness target 0 |
| 14 Dec 2026 | Only trained model = weekly arrivals forecast (XGBoost); Li & Lim / Solomon used to benchmark the solver, not to train | OR-Tools needs no training; ML kept only if it beats moving average |
| 14 Dec 2026 | Use uv for the Python environment | Reproducible env via `uv.lock` |
| 14 Dec 2026 | Run as a plain local web server; Docker only for PostGIS/OSRM | Simplest demo setup |
| 14 Dec 2026 | In-memory API state first, PostGIS later | Speed to a working demo |
| 14 Dec 2026 | Straight-line × 1.3 distance fallback when OSRM not set | Works offline |
| 14 Dec 2026 | Candidate cluster: Muhana Mandi, Chomu, Bagru, Phulera, Sambhar (not field-confirmed) | Realistic Jaipur-area pilot |
| 20 Nov 2026 | Voice: Hindi first; Rajasthani and others later | Deliverable by the finale |
| 20 Nov 2026 | Four user groups: farmers + FPOs, transporters, mandi traders, input dealers | Problem 5.3 stakeholder list; dealers supply return loads |
| Nov 2026 | Optimization first; ML and agent afterwards | Optimizer is the core value |
| Nov 2026 | OR-Tools main solver; QUBO + simulated annealing as benchmark only | Problem 5.3 allows quantum-inspired if benchmarked |
| Nov 2026 | Distance-weighted cost sharing, compared with marginal and equal | Transparent and explainable |

**Since 2a-4 (1–3 Dec, 10 s; solo now on-time with the same times and windows):**

| TRAFFIC_MODE | OR-Tools ₹/qtl | Solo (cheapest) ₹/qtl | Saving | Unserved OR-Tools / solo | Late OR-Tools / solo |
| --- | --- | --- | --- | --- | --- |
| off | 94.08–114.61 | 123.97–145.72 | 21–24 % | 0 / 0 | 0 / 0 |
| demo | 88.06–130.64 | 123.59–151.94 | 14–29 % | 8 / 8 (the same 8 loads) | 0 / 0 |

Demo: the 8 loads fail for every method because a 07:00 vehicle plans with ×1.54 on every leg incl. the evening run home, so even alone it "can't" return before its hours end (with traffic off they fit). FCFS and solo_nearest: 1 late each.

**2b-1, demo traffic, average-hours planner factor:** OR-Tools ₹100.82–131.97/qtl vs solo ₹131.15–153.11 → **14–23 % lower**; unserved 3 / 3 (OR-Tools / solo), late 1 / 1 (all four methods: 3 unserved, 1 late). Traffic off unchanged (21–24 %, 0 / 0).

**Final eval (step W, 16 Dec): 5 days × 3 seeds (42 live pack, 43, 44 in scratch), 10 s, 6 runs in parallel on 4 cores (OR-Tools had less CPU than usual – results are, if anything, slightly pessimistic):**

| TRAFFIC_MODE | OR-Tools ₹/qtl | Cheapest solo ₹/qtl | Saving (median) | Unserved OR / solo | Late OR / solo | Daily net platform money | All-capped trips/day |
| --- | --- | --- | --- | --- | --- | --- | --- |
| off | 78.33–118.35 | 98.88–146.90 | 12–24 % (20 %) | 1 / 1 | 0 / 0 | ₹590–4,257 (Σ ₹38,002) | 0–2 (Σ 15) |
| demo | 80.52–131.97 | 100.92–153.11 | 7–23 % (18 %) | 10 / 10 | 5 / 3 | −₹7,958–3,998 (Σ ₹14,783) | 1–5 (Σ 32) |

0 shippers above solo in all 30 day-runs. All-capped trips (pooled trip costs more than its shippers' solos together – the solver minimises fleet cost, not each trip) and the negative demo days are open issues, not fixed.

**Step N1 eval (16 Dec, session 5), same setup (6 runs in parallel, 4 cores). Before = plan as solved, after = with unpool, same solve:**

| TRAFFIC_MODE | | Saving vs cheapest solo (median) | Unserved / late | Daily net platform money | platform_subsidy_rs Σ | All-capped trips/day | Trips split |
| --- | --- | --- | --- | --- | --- | --- | --- |
| off | before | 12–24 % (20 %) | 1 / 0 | ₹596–4,257 (Σ ₹38,107) | ₹17,528 | 0–2 (Σ 15) | – |
| off | after | 12–24 % (20 %) | 1 / 0 | ₹596–4,257 (Σ ₹38,529) | ₹17,528 | 0–2 (Σ 15) | 1 |
| demo | before | 9–23 % (18 %) | 10 / 6 | −₹2,919–3,998 (Σ ₹20,687) | ₹34,936 | 1–5 (Σ 34) | – |
| demo | after | same | same | same | same | same | 0 |

The one split (off, seed 42, 5 Dec) saved ₹422 of trip cost, came out of the fees that went to the driver (net +₹422, subsidy unchanged), ₹/qtl 106.02 → 105.56, vehicles 17 → 19. Before-rows differ from step W (demo worst day −₹2,919 vs −₹7,958, late 6 vs 5, all-capped 34 vs 32): OR-Tools run-to-run noise (wall-clock limit), not this change. 0 shippers above solo.

## Results on data pack v2.1 (V1, 16 Dec; synthetic bookings on real PMGSY places, straight-line distances, 1–3 Dec, 10 s limit)

Costs = diesel ÷ kmpl + wear + driver ₹120/h (settings.json). All 41–45 requests/day served by every method (0 unserved), incl. 5 multi-drop and 1–3 livestock loads per day.

| Method | Cost per quintal | Empty-km share | Utilization | Vehicles |
| --- | --- | --- | --- | --- |
| Solo, nearest vehicle | ₹170–240 | 51–53% | 0.21–0.25 | 41–45 |
| Solo, cheapest vehicle (conservative) | ₹123–146 | 51–53% | 0.31–0.35 | 41–45 |
| FCFS | ₹180–222 | 50–53% | 0.23–0.25 | 15–17 |
| OR-Tools | ₹94–115 | 34–37% | 0.40–0.48 | 14–16 |

OR-Tools vs solo: **21–23 % lower cost per quintal vs the cheapest-vehicle solo** (the solo used everywhere since fix 1), 45–52 % vs nearest-vehicle solo (reference only). 0 shippers pay more than their cheapest solo; that cap now binds for 2–8 shippers/day and leaves 1–4 % of trip cost uncovered (₹810–2,984/day) – V3 must decide who carries it. Return loads 5/5, 9/9, 9/9 served; pooled ₹10,465 / ₹7,767 / ₹12,195 vs **₹10,345 / ₹16,188 / ₹12,151** as separate cheapest-vehicle trips → only 2 Dec clearly cheaper; don't headline return-load savings either. Empty km rises (−37, −76, −273 km "saved"). Three days, one seed – V9 runs 3–5 seeds for a range.

## Old results (generator scenario, tempo 25 qtl – no longer apply)

| Method | Cost per quintal | Empty-km share | Utilization |
| --- | --- | --- | --- |
| Solo booking | ₹124–138 | ~51% | 0.21–0.25 |
| FCFS | ₹131–144 | 48–56% | 0.19–0.21 |
| OR-Tools | ₹62–79 | 22–37% | 0.47–0.53 |
| OR-Tools (16 Dec, OSM towns + confirmed Muhana, re-generated) | ₹64–80 | 25–39% | 0.45–0.54 |

Return loads (T13, synthetic, 3 days, after Muhana fix): all served (4/4, 7/7, 3/3); extra cost when pooled ₹3,612 / ₹5,918 / ₹3,275 vs ₹7,646 / ₹12,882 / ₹3,324 as separate solo trips (53%, 54%, 1.5% cheaper). Empty km mostly rises (+12, −71, −122 km saved) – don't headline empty km for return loads.

Fairness: after T10, 0 shippers pay more than their solo trip (was 3 before the cap).

## Forecast results (REAL CEDA data, Jaipur district, weekly arrivals, test Nov 2024–Nov 2025, 43 weeks/crop)

| Crop | XGBoost | Moving avg 4w | Same week last year | Use |
| --- | --- | --- | --- | --- |
| Wheat | **0.340** | 0.513 | 0.612 | XGBoost |
| Mustard | **0.337** | 0.465 | 0.545 | XGBoost |
| Bajra | **0.413** | 0.675 | 1.187 | XGBoost |
| Onion | 0.493 | **0.425** | 0.785 | Moving avg |
| Potato | 0.408 | **0.379** | 0.750 | Moving avg |
| Tomato | 0.397 | **0.359** | 0.813 | Moving avg |

WAPE (lower is better). All crops: XGBoost 0.415, moving average 0.443, per-crop best 0.384. One test year only.
Seasonal (harvest-peak) crops gain from the model; year-round vegetables don't.

## Known issues

- Data pack v2.1: open after V1 – only one vehicle (small truck) fits the livestock loads over 4 units (§11 item 6); quota is per month vs a per-season yield (make V5's quota per season); Delhivery factor is an upper bound (synthetic trips 15 km/h); fleet-mix source softer than labelled. `max_heads` still in vehicles.csv but ignored. See SCOPE_V2 §11.
- The solo cap uses the **nearest**-vehicle solo cost, which is often a tractor-trolley trip; a cap against the cheapest solo would be stricter. Decide in V3 which "solo price" a shipper sees.
- D1 pricing: shippers share the WHOLE A→B trip (incl. the leg the driver drives anyway), capped at their solo price → driver net gain ≈ his own trip cost. Decide in V3 (2b) whether D1 prices on the extra cost instead.
- 3 of 1,209 pack loads drop < 1 km from the pickup (PMGSY village and mandi at the same habitation): distance-weighted share can be ₹7 while solo is ₹714. Needs a minimum fare / pickup cost in V3.
- Solo baseline ignores time windows (never unserved); OR-Tools/FCFS respect them – unserved counts are not like for like.
- Multi-drop: drops visited back to back in the shortest order from the pickup (no other stop in between); load split equally unless the booking gives per-drop quantities.
- Re-plan keeps ids of committed and unchanged trips (N3a); other trips get new ids. Dashboard Plan day (`POST /plans/{day}`) still resets accepted trips to proposed.
- API state is in memory; any restart (incl. `--reload`) loses plans.
- Repo under git since 16 Dec 2026 (`main`, first commit `2f29e71`, by the user).
- All-capped trips remain after N1: unpool on free vehicles splits almost nothing (1 of 45) because the cheapest vehicles for those shippers are busy on other trips and the free ones (mostly tractor-trolleys) cost more. Proposed N1b: re-solve with costly pairs kept apart.

## Open questions

- Prototype-round deadline and required artefacts.
- Exact pilot villages and mandis.
- Speech and LLM providers.
- Team size and roles.
- Real margins, driver rate, wear per km, tolls (field calls, T61).
- Potato and tomato yields for Rajasthan (assumed 25 and 20 t/ha).
- Does "no penalty" rejection need a reliability score later (drivers who reject everything)?

## Field notes

(Add interview answers here: who, where, date, answers to the six questions.)

## Log

- 16 Dec 2026 – Step N3b (session 5): demo tracking + driver controls. Backend `GET /trips/{id}/position`, `POST /trips/{id}/arrive`, `GET /driver/trips`; `demo_speedup` 10 in settings; driver cancel = hide loads for that vehicle (banned pairs in `pdptw.solve(banned=)` / `unpool(banned=)`), no longer vehicle-off; farmer-cancel notice. `/book`: moving 🚚 + "📍 मेरी गाड़ी कहाँ है?" card (before pickup "ड्राइवर X km दूर, लगभग N मिनट में पहुँचेगा", after "आपका माल मंडी से X km दूर, N मिनट"). `/driver`: tab "मेरी ट्रिप" (stops done/next, Start ride, Next stop reached, Delivered, Cancel with countdown, truck + route on map) and the banner. Found and fixed while testing: `pdptw.solve` already had a local `banned` list → renamed the new dict `no_go`. Quick 28 passed, full 69 passed (5 new in `test_tracking.py`); tsc + lint clean; Playwright on own servers 8001/3001, no console errors.
- 16 Dec 2026 – Step N3a (session 5): plan lock; ride states start/deliver; order status searching → driver_found → started → delivered; 15-min cancel window enforced in the backend (farmer and driver), countdown "रद्द करें (N मिनट बचे)" on `/book` (from the server's `cancel_left_s`) and `/transporter` (from `cancel_until`), Start ride / Delivered buttons on `/transporter`; fake phones; slow tests marked (quick run 28 tests in ~2 s). Found and fixed: re-plans with an accepted multi-stop trip could fail with "No feasible plan found" → retry from the accepted routes. 64 tests pass (5 new in `test_ride_states.py`, incl. a lock test that fails with the lock removed); tsc + lint clean; Playwright click-through, no console errors.
- 16 Dec 2026 – Step N2 (session 5): request map tab on `/driver` (markers 🌾/📦/🐄 at the pickup village, fanned out when several share a village; tap → card with load, village → destination(s), deadline, आप कमाएँगे, shipper pays, Accept / Reject; route home → pickup → drop drawn; bbox = visible map area, refetched on pan/zoom). `/book` after Confirm: pulsing pickup marker, "ड्राइवर ढूँढ रहे हैं…", drivers asked, free Cancel; polls status every 3 s → "ड्राइवर मिल गया" card (name, vehicle, rating, tap-to-call phone) and the trip on the map. Backend `GET /requests/open`, `GET /orders/{id}/status`; settings `driver_modes.nearby_radius_km` 25. 59 tests pass (5 new in `test_requests_status.py`); tsc + lint clean; Playwright click-through without console errors. Found: an accept during a running re-plan (another booking's quote, 10 s solve) is overwritten when the re-plan saves – pre-existing race, not fixed.
- 16 Dec 2026 – Step N1 (unpool, session 5): `optimizer/unpool.py` runs after OR-Tools in the API (`_run`, accepted trips locked) and in `eval/compare.py` (CSV rows `ortools_pooled` = before, `ortools` = after, from the same solve; new money columns). A trip with 2+ shippers whose cost > Σ their cheapest-vehicle solos is split onto the cheapest compatible on-time free vehicles (trip's own vehicle counts as free), kept if a shipper has no free vehicle or the free solos would not cost less. Eval 5 days × 3 seeds × off/demo: 45 trips over their solos, **1 split** (seed 42, 5 Dec, off: veh005, 3 shippers, ₹8,937 → ₹8,515), 44 kept (free vehicles dearer – the cheapest ones are busy). 54 tests pass (4 new in `test_unpool.py`).
- 16 Dec 2026 – End of session 4: HANDOFF.md rewritten for a new chat (§0 user rules: never commit, test count first, open screenshots yourself; state, results, open issues). Commits by the user: 2f29e71, fd8ef97; fbd671f was made by the assistant before the no-commit rule. This update is uncommitted.
- 16 Dec 2026 – Step W (wrap-up): 50 tests pass, tsc + lint clean. Eval 5 days × 3 seeds × traffic off/demo (`eval/compare.py --results`, new all-capped + net platform money lines) – table above; pitch numbers updated in DEMO.md. DEMO.md "Not done yet" list + restart note. Next-session order in TASKS.md / HANDOFF.md: voice bot → My trips + rating → reject re-match + quota → livestock click-through → farm work + driving hours → Chomu demo scenario. The user ran `git init` and committed it as `2f29e71`.
- 16 Dec 2026 – Step 3b: D1 accept-all (one offer → one trip; next search counts accepted loads' space/time; adding loads replaces the trip); booking page `/book` (`BookingView.tsx`: seeded farmer/FPO/merchant/input dealer, pickup search or map tap, produce/goods/livestock with crops and animals from settings, one drop or up to 3 mandis with qty per drop + client-side sum check, ready/deadline, Get price → quote → map + "कीमत कैसे बनी" breakdown card (qty, direct km, per-drop km, fuel, driver time, wear = base, platform fee %, price, solo, saving, min-fare/cap notes) → Confirm / Cancel; FPO > 30 qtl shows lots under one order with one price). Backend: /orders/{id}/quote, /confirm, /cancel; driver route-loads `accepted` + offers merge. Driver screen opens on veh022 (3 loads on 1 Dec). 50 tests pass; tsc + lint clean; Playwright click-through without console errors (after a list-key fix). Pack has at most 1 load/day on the cc099 → Muhana corridor.
- 16 Dec 2026 – Step 3a (driver screen): `/driver` page (`DriverView.tsx`, `DriverMap.tsx`), tabs D1 कहीं जा रहे हैं / D2 लोड खोजें / D3 जगह खाली है, Hindi first + English toggle, seeded driver picker, destination by search or map tap, departure time, used capacity (D3), load cards (route, qty, detour / distance, आप कमाएँगे = base, shipper pays, ₹/km, shipper rating, big Accept / Reject), map with loaded legs solid and empty legs dashed, pickup/drop markers. Backend: `POST /driver/offers`, `POST /loads/{id}/reject`, shipper rating on load cards, driver trips in `_find_trip` / `_open_ids` / `_active_ids`. 48 tests pass; tsc + lint clean; Playwright click-through (D1 → EN → D2 → reject → D3 → accept) with no console errors. Open: 22 all-capped trips (each costs more than its shippers' solos together) – check in the final eval step.
- 16 Dec 2026 – Step 2b-2: margins as platform fee, cap-shortfall rule with `platform_subsidy_rs`, `trip.money` (driver_gets_rs = full trip cost), breakdown fields (fuel / driver time / wear = base; base + fee = price; share %, solo price, saving, pricing_mode, min_fare_applied), orders get price/platform_fee/driver_rs/solo_price_rs, D2 D1-style earnings (+ `from_id`), agent get_quote and frontend types/TransporterView follow. New DEMO.md (pitch numbers, the 3 unserved + 1 late loads under demo traffic). 46 tests pass. 1–3 Dec demo: fees ₹13,663, ₹1,915 of it to drivers, subsidy ₹5,036; traffic off: subsidy ₹4,170. Sample s00041 (11 qtl, pooled with 2 others): base ₹1,286 → farmer ₹1,351 / merchant ₹1,479 (solo ₹1,595 / ₹1,747).
- 16 Dec 2026 – Step 2b-1: planner factor = average demo factor over the vehicle's working hours × 1.10; D1/D3 pricing (`d1_prices`: extra-cost share + 50 % of the saving vs solo, capped at solo); minimum fare ₹200 (settings `pricing.min_fare_rs`, `pricing.d1_saving_split`; generator output unchanged), folded into `cap_at_solo(floor=)` so shared-trip shares still add up to the trip cost. 43 tests pass. D1 sample 1 Dec cc099 → Muhana, veh021 07:00: 1 load (24 qtl potato); extra cost ₹141, price ₹937, solo ₹1,733, driver earns ₹937 (₹796 over the extra cost).
- 16 Dec 2026 – Step 2a-4 (fair traffic numbers): demo traffic = settings `traffic_demo_factors` (location-aware near-mandi rule); planner per vehicle = departure-hour factor × 1.10 (`traffic_buffer_pct` 10 in settings); solo + solo_nearest use the same planned times and windows (`pricing.solo_on_time`) and can be unserved; `late` metric (real ETA after deadline) in summarize and eval. 40 tests pass. Eval and the decisions above recorded (incl. the 17:00 target and the three 2b proposals). Direct cc099 → Muhana, veh021: demo 08:00 → 138 min (arrive 10:18), 14:00 → 98 min (15:38); off: 98 min both.
- 16 Dec 2026 – Step 2a (driver modes + demo traffic): `optimizer/driver.py` (`route_loads` D1/D3, `nearby_loads` D2); vehicles now have end nodes (`end_id`; layout V + 2K + v) and `fixed_start`; `pdptw.solve(penalty_rs=, max_route_km=)`; `POST /driver/route-loads` (needs `day`; returns loads, alternatives, excluded with reasons, stops+ETAs, polyline, km, extra km, earnings, net gain) and `GET /driver/nearby-loads?vehicle_id&day&radius_km`. Demo traffic on the fallback (settings `traffic_mode`). settings.json: `traffic_mode`, `driver_modes.max_detour_km` 15 (generator output unchanged). Tests: `test_driver_modes.py` (Chomu stand-in cc099 – no Chomu in the pack) + fallback traffic test; 39 pass. Sample D1 1 Dec cc099→Muhana, veh021 07:00: 1 load (24 qtl potato, detour 6.9 km), route 56.1 vs 49.2 km, earnings ₹1,112, trip without loads ₹980. The reviewing assistant's claim that it had updated MEMORY.md (17:00 target, unpaid-cost rule) was not true – nothing had changed in the file; the 17:00 target and the unpaid-cost rule are not recorded as decisions yet.
- 16 Dec 2026 – Fixes 1–4 (user instruction 1): (1) `backend/optimizer/pricing.py` with `solo_cheapest_price` – used by the cap, `saving_vs_solo_rs` (= solo − share), breakdown `solo_trip_cost_rs` + `solo_rule`, the `solo` baseline, `/compare` and eval; cost sharing moved there from core; `solo_nearest` = eval reference only. (2) `POST /shipments` destinations `[{location_id, quantity_qtl}]`, `split_mode`, 400 when they don't add up or are partly missing. (3) `agent/tools.py` reads order-with-lots (`order_id`, `lots[]`; `get_quote`/`get_status`/`cancel` by order, price per order from `/orders`); frontend had no booking call yet – added typed `createOrder`/`getOrders` for V4. (4) Hour factor was applied nowhere; now on OSRM times only (ETAs + driver cost), not on the fallback. Muhana in settings unchanged: 26.8063, 75.74921 (user to confirm). 33 tests pass; compare: 21–23 % vs cheapest solo. Note: no PLAN.md exists in the repo (instruction cited docs/PLAN.md §5).
- 16 Dec 2026 – V1 done: API/eval/dashboard run on data pack v2.1. New `backend/app/settings.py` (settings.json; vehicle rs_per_km = diesel ÷ kmpl + wear, rs_per_min = driver ₹/h ÷ 60) and `backend/app/pack.py` (loader, `check_pack` independent re-check, source labels "Real (PMGSY)" / "Demo data", masked verification numbers). Optimizer: kg/centi-unit integers, livestock units + never-mixed rule, multi-drop drop runs, `solo_cheapest` baseline. API: new `POST /shipments` (destinations[], livestock heads, lots by order_id), `/users`, `/orders`, `/farm-jobs`, `/settings`, `/data/sources`, `/rejections`; plans carry `orders`. `schema.sql` V1 (users/vehicles/shipments columns, farm_jobs, ratings, rejections; loads in Postgres 16). Generator writes CSVs only after checks pass (`--out`; output byte-identical). Frontend: map styles per PMGSY type, mandi labels only, source banner, livestock/multi-drop chips, per-stop quantities. 29 tests pass; tsc + lint clean; headless click-through: no console errors. Re-measured (table above): 21–23 % vs cheapest solo, 45–52 % vs nearest solo, 0 unserved.
- 16 Dec 2026 – Data pack v2.1 dropped in (generator fixes + self-checks in `synthetic/_checks.json`). Set the team Muhana point in `settings.json`, regenerated (seed 42), re-checked independently: 0 unknown ids, 1 Muhana (50 shipments), 0 livestock loads without a vehicle (48 loads), 0 loads > 40 qtl (63 orders split into lots), 0 of 96 farmer × crop pairs over quota (max 0.80), FPOs 7.6 % of produce orders. SCOPE_V2 §11 + V1 prompt, ARCHITECTURE, HANDOFF, TASKS updated.
- 16 Dec 2026 – Data pack v2 replaced v1 in `data/pack/`: real PMGSY locations (237 used of 2,631 Jaipur facilities), VAHAN registrations (fleet mix), Delhivery actual-vs-OSRM factors, NSS destination mix. Checked: ids now consistent (0 unknown), Muhana duplicated (3.4 km / 0.6 km from team point), livestock, oversize and quota problems remain, Delhivery factor = upper bound (my median 1.92 on RJ segments vs 1.83 in settings), fleet mix rests on agricultural tractors. SCOPE_V2 §5, §10–12 (V1, V5b, V7, V9 prompts), PRD cluster, ARCHITECTURE, DESIGN, TASKS, HANDOFF updated.
- 16 Dec 2026 – Scope expanded (team plan pasted by the user): saved in full in `SCOPE_V2.md` (modes, pricing, anti-cheat, traffic, trust, AI/ML list, build-now vs roadmap, timetable, data plan, data-trust guidance, step prompts V1–V9 adapted to this repo). PRD (F14–F23, rules 7–8), DESIGN (§4.5–4.8), ARCHITECTURE (§9), SECURITY (§6b), RULES (rules 7–8, root doc paths), TASKS (V tickets, T24/T25 folded into V4, T61–T64) updated. Data pack in `data/pack/` checked: 5 problems listed in SCOPE_V2 §11.
- 16 Dec 2026 – T23 done: `/transporter` page (`components/TransporterView.tsx`, shared `TopBar.tsx` nav). Pick day + vehicle (no login yet, T32); trip cards show route, earnings (= sum of shippers' shares, with the uncovered rest shown when the solo cap leaves a gap, e.g. ₹3,867 of ₹3,952), total / empty km, max load / capacity, return-load badge; Stops and map shows ETAs + mini map; Accept / Reject (optional reason chips, confirm step). Backend: `POST /trips/{id}/reject` takes optional `{reason}`, returns `rejected_trip_id` / `rejected_vehicle_id`, 409 unless proposed; test `test_reject_replans_without_vehicle`; 8 tests pass. Verified headless on an isolated copy: accept → reject (Route too long) → re-plan 12 trips, 0 unserved, earlier accepted trip kept. Known: re-plan gives all trips new ids; pressing Plan day on the dashboard re-plans from scratch and drops accepted status.
- 16 Dec 2026 – T22 done: `components/CompareTable.tsx` in the dashboard panel – Compare all methods (GET /compare, 5 s limit): ₹/qtl, utilization, empty share, vehicles, served; best values highlighted; measured % saving vs solo and return-load cost vs separate trips. 1 Dec: Optimized ₹78/qtl vs Solo ₹131 (40% less).
- 16 Dec 2026 – Muhana Mandi confirmed by team on Google Maps: 26.80630, 75.74921 (OSM road point was 4 km north). Scenario regenerated; tests pass; fairness still 0.
- 16 Dec 2026 – T20–T21 done (gate met): `frontend/` Next.js 15.5 + react-leaflet 5; `components/Dashboard.tsx` (day picker, Solo/FCFS/Optimized switch, Plan day, 6 metric cards, trip list with highlight) and `components/TripMap.tsx` (legs from /plans/{day}/geojson: loaded green, return mustard, empty dashed). OSM standard tiles with a CSS greyscale filter (CARTO light tiles now need an API key). Verified headless: no console errors, phone width OK. Run: `cd frontend && npm run dev` → http://localhost:3000.
- 16 Dec 2026 – T42b done: user's run on all 6 crops (ran on CPU – XGBoost reported no visible GPU; NVIDIA driver not loaded, training takes seconds anyway). `train_forecast.py` now writes `per_commodity` WAPE + chosen method into models/forecast_metrics.json.
- 16 Dec 2026 – T13 done: metrics carry return_loads_requested/served; `/compare/{day}` adds `ortools_no_return_loads` and `return_load_effect` (empty km saved, extra km/cost, cost vs separate trips); eval/compare.py prints the same. Decision: measure return loads against separate dealer trips, not empty km alone.
- 16 Dec 2026 – T12 done: `GET /plans/{day}/geojson` (`backend/app/geo.py`): one LineString per leg tagged loaded/return/empty + location points; solo/FCFS trips now carry stops too (`stops_from_nodes`). Test `test_geojson.py`. CEDA download complete: ~90k daily rows, 6 crops; grains 17 markets from 2002, vegetables 4–5 markets, dense only from Nov 2014; all crops miss 31 May–5 Aug 2024 at source. API calls now retry with backoff.
- 16 Dec 2026 – T11 done: OSM (Nominatim) coordinates for Chomu, Bagru, Phulera, Sambhar (were 0.3–0.75 km off); Muhana market yard not mapped in OSM, using Muhana Mandi Road point (26.84138, 75.76130) – was 5.7 km south; confirm. Scenario regenerated (seed 42). Regenerating exposed a re-plan bug (accepted trip got new stops → back to proposed); fixed by locking accepted vehicles in `pdptw.solve`.
- 16 Dec 2026 – Wheat download complete via API (18,909 daily market rows, 2002–2025, 17 markets). Source gaps (no market reports) Dec 2002–May 2003 and Jun–Jul 2024 are real (single uncapped request) and now masked as missing, not zero. Second user run on old folder rejected (3-year gap → same-week-last-year WAPE 1.0). First valid result, wheat, district level, test Nov 2024–Nov 2025: XGBoost WAPE 0.37 (MAE 126 t/wk) vs moving average 0.51 (175) vs same week last year 0.61 (209). One crop, one test year – rerun on all 6 crops.
- 16 Dec 2026 – First GPU training result (XGBoost MAE 300 vs MA 617) REJECTED: monthly `arrivals.csv` was resampled weekly (41% fake zero weeks) and mixed with per-market data; manual downloads were capped at 1,000 rows with year gaps. Fixes: `ceda_download.py --mode api` (default) POSTs /api/quantities in the signed-in session and splits windows that hit the 1,000-row cap (verified: 24 months 2016–18 match arrivals.csv exactly); popup date field rejects old start dates. `train_forecast.py`: skips monthly files, 52-week test, adds same-week-last-year baseline (must beat both), `--level district`. IDs: state 8, district 110; wheat 1, mustard 12, onion 23, potato 24, bajra 28, tomato 78.
- 15 Dec 2026 – `data/scrapers/ceda_download.py`: yearly windows via CEDA's Download Data popup, saves /api/quantities JSON + CSV, resumes. CEDA requires a one-time email/organisation/terms + OTP sign-in (done 15 Dec; session in git-ignored `data/scrapers/.ceda_profile`). Data is DAILY per market. Verified Jaipur wheat: Apr 2025 = 6815.0 t (exact); Oct 2025 = 658.1 t incl. 30 Oct, 646.7 t without (= reference). API body: POST /api/quantities {state_id 8, commodity_id 1 (wheat), district_id 110 (Jaipur), start_date, end_date, data_type quantity, chart_type datadownload, calculation_type d}. Full 2001–2025 run started.
- 15 Dec 2026 – First real CEDA data (Jaipur district wheat, Nov 2024–Oct 2025, 10 markets; download capped at 1,000 rows). Loader now reads CEDA columns (t, cmdty, market_name, qty) and de-duplicates overlapping files. Result: XGBoost MAE 11.65 vs moving average 8.81 t/week → moving average kept (use_in_app=false). Need 3+ years and more commodities.
- 14 Dec 2026 – T10 done: `cap_at_solo` in `optimizer/core.py`, tests in `test_cost_sharing.py`; compare.py reports 0 overpaying shippers. T42a: `backend/ml/train_forecast.py` added (xgboost dep).
- 14 Dec 2026 – Project set up; core backend working; switched to uv; docs (PRD, ARCHITECTURE, SECURITY, DESIGN, TASKS, RULES, MEMORY) created.
- 20 Nov 2026 – Idea submitted with deck `RuralLoad_AI.pdf`.
