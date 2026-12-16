# SCOPE V2 – expanded product plan (16 Dec 2026; data pack v2 checked, v2.1 fixes verified the same day)

The team expanded the scope on 16 Dec 2026. This file holds the full plan, the build order (V1–V9),
the data plan, and the data-pack check results. PRD / DESIGN / ARCHITECTURE / SECURITY / TASKS summarise it;
**this file is the detailed source.** Where it says "corrected", the original plan clashed with a verified
fact (see HANDOFF.md §5) and the correction wins.

Most of it reuses the existing optimizer with different inputs. The main engine change: a vehicle can
**end at the driver's chosen destination** instead of its home.

---

## 1. Driver side

| Mode | What the driver does | How we solve it |
| --- | --- | --- |
| **D1 "I'm going to X, don't go empty"** | Enters destination | Loads whose pickup and drop lie along his route (detour ≤ a few km, default 15) that fit free capacity; can take several. Single-vehicle PDPTW with end node = destination. |
| **D2 "Just find me loads"** | Opens the app | Nearby open loads sorted by earnings per km |
| **D3 "I'm loaded but have space"** | Enters current load + route | Same as D1 with only remaining capacity |

## 2. Shipper side

| Mode | Who | What |
| --- | --- | --- |
| **S1 multi-drop** | Farmer selling at 2–3 mandis | One booking, one pickup, several drops in optimised order |
| **S2 single drop** | Farmer | Village → mandi (what exists today) |
| **S3 goods** | Merchant / input dealer | Sends goods; also fills drivers' return trips |
| **Livestock** | Farmer / trader | Own load type: counted in **heads**, only on `allows_livestock` vehicles, **never mixed with food/goods**, max travel time per trip |
| **Farm work** | Farmer | Book tractor + operator for **jutai** (ploughing), **buai** (sowing), **katai** (harvesting); per acre or per hour. Separate service-booking module, not freight. |

## 3. Pricing

1. **Trip cost** = km × (diesel ₹/L ÷ vehicle kmpl) + driving hours × driver ₹/h + km × wear ₹/km + tolls.
2. **Share** = trip cost × (weight_i × direct_km_i) ÷ Σ(weight × direct_km) – the existing distance-weighted rule. Livestock weight = heads × kg/head.
3. **Final price** = share × (1 + margin[role]). Farmer / FPO 5 %, merchant / input dealer 15 % (assumptions, in settings).
4. **Caps:** nobody pays more than their solo trip; **re-matching after a rejection never raises a price** (store the last confirmed price per shipment; new price = min(new, last confirmed, solo)).
5. **Driver earnings** = Σ prices − platform fee (5 %, assumption).
6. **Breakdown** for every shipper: km, weight, share %, fuel, driver time, wear, margin, solo price, saving (rule 1 – already built for shares).
7. All numbers from `data/pack/reference/settings.json` – no hard-coded values.

## 4. Stopping merchants posing as farmers (anti-cheat)

- **Verification at sign-up:** farmers by Farmer ID / PM-Kisan + village; merchants by GSTIN or mandi licence. **Simulated for the demo** and labelled "Demo verification".
- **Quota:** farmer-rate quintals per month ≤ land_acres × yield per acre (settings); above it → merchant rate.
- **Anomaly flags:** very large volumes, many crops, pickups from many villages, frequent non-mandi drops → flag for review, merchant rate until reviewed. IsolationForest + rules; trained on synthetic history only (label it).

## 5. Map, routes and traffic

- Map: pickups, drops, optimised route line (loaded solid green, empty dashed grey, return load mustard – already built).
- **Finale default: OpenStreetMap + OSRM** (free, no traffic), straight-line fallback when `OSRM_URL` is unset.
- **Travel-time correction (real, pack v2):** Delhivery trips in Rajasthan took ~1.8–2.3× the OSRM time, varying by start hour (`settings.json → travel_time_factor_vs_osrm`). These are hub-to-hub parcel trucks whose time includes waiting at hubs, so it is an **upper bound**. Apply it to OSRM times only (not on top of the straight-line fallback's own speed guess), and **don't stack it with the demo traffic factors** – that would count the same delay twice.
- **Traffic = demo mode:** time-of-day factors × travel time: 1.4 for 07–10 h, 1.3 for 17–20 h, 1.25 near mandis 05–09 h, 1.0 otherwise (monsoon +10 % in the pack). A "Traffic: demo" toggle shows the same route at 8 am vs 2 pm. Pick **one** source per ETA: demo factors or the Delhivery hour factor.
- Google Routes API (real traffic, paid) only if `GOOGLE_MAPS_KEY` is added later.
- Say plainly in the demo: "traffic is a demo mode; real traffic is the next step."

## 6. Trust and safety

- **Ratings** both ways (driver ↔ farmer / merchant), 1–5 + comment; averages on cards; low-rated ranked lower.
- **Free rejection:** anyone can reject a request, no penalty, no extra charge.
  **Corrected:** today a transporter's reject takes the vehicle off the plan for the whole day (T23, SECURITY.md §6). Under "no penalty", V5 should change reject to exclude only that trip / load pairing; `/vehicles/{id}/unavailable` (breakdown) stays whole-day.
- **Driving hours** (later): daily limit per driver (9 h assumption), optional helper cost (₹500/day assumption), behind a feature flag.

## 7. Where AI / ML helps (rule kept: AI explains and suggests; the optimizer decides prices and routes)

1. Hindi voice bot: booking, price questions, status, cancellation.
2. Demand forecast (real CEDA data): send drivers where harvest peaks are coming. **Already built (T42)** – serve it (T42c).
3. Travel-time prediction from completed trips (synthetic history → label it).
4. Learning which loads a driver accepts → better D1/D2 suggestions.
5. Fraud detection (merchant using farmer rate).
6. Cancellation risk → keep a backup vehicle ready.
7. Best mandi to sell at (S1): mandi prices minus transport cost.

**Honesty rule:** models trained on synthetic data only learn back the generator's rules. Their scores prove the pipeline works, nothing about the real world. Never present them as real accuracy.

## 8. Build now vs roadmap (finale 27 Dec)

| Build now (demo-working) | Show as design / roadmap |
| --- | --- |
| Driver modes D1, D2, D3 | Farm-work booking (build only if time – V8) |
| Shipper modes S1, S2, S3 | Live traffic (Google) |
| Mileage-based pricing, farmer vs merchant rates | Real ID checks (simulated now) |
| Map with route | Fraud ML on real data |
| Livestock as a load type | Driving-hours limit + helper cost |
| Ratings | |
| Hindi voice booking | |

Production-grade isn't possible in the time: real ID checks need government API access, live traffic needs a paid key, fraud detection needs real data. **A working, labelled demo of each feature is the goal.**

**Defaults so nothing blocks:** maps OSM + OSRM (straight-line fallback); voice = browser Web Speech API in hi-IN (free in Chrome), LLM for understanding if a key is set, else Hindi keyword rules; verification simulated and labelled.

## 9. Build order and timetable (as planned for 16 Dec, IST)

| Time | Step | Ticket |
| --- | --- | --- |
| 03:30–05:00 | Docs + data model | V1 |
| 05:00–07:30 | Driver and shipper modes | V2 |
| 07:30–09:00 | Pricing | V3 |
| 09:00–13:30 | App screens + map | V4 |
| 13:30–15:30 | Ratings, rejection, anti-cheat (+ demo verification/traffic providers) | V5, V5b |
| 15:30–18:00 | Hindi voice bot | V6 |
| 18:00–19:30 | AI/ML features | V7 |
| 19:30–21:00 | Livestock, farm work, driving hours | V8 |
| 21:00–23:00 | Test, demo data, buffer | V9 |

One step at a time; move on only when its checks pass **and the user has checked it on localhost**.
**If behind, cut from the bottom:** V8, then V7, then the ML part of V5. Core demo = V1–V4 + V6.
The docs part of V1 was done on 16 Dec (this file + PRD/DESIGN/ARCHITECTURE/SECURITY/TASKS/MEMORY).

---

## 10. Data plan

No public dataset of rural trips exists, so user and trip data is synthetic and labelled.

### Real (public sources) – data pack v2

| # | Data | Used for | Source | Status |
| --- | --- | --- | --- | --- |
| 1 | Mandi arrivals | Forecast, busy months, crop mix | CEDA Agri-Market | ✅ daily per market 2001–2025 in `data/raw/ceda_api/` (forecast trained on this); monthly copy in `data/pack/real/arrivals.csv` + `real/ceda/` |
| 2 | Mandi prices | Best mandi to sell (S1) | CEDA (price data type) / data.gov.in | ❌ to download (T64) |
| 3 | Villages, mandis, collection centres, vet hospitals | Map, pickups, drops | **PMGSY rural facilities** (github.com/pratapvardhan/rural-facilities-pmgsy) | ✅ `real/pmgsy/` – 2,631 geotagged facilities in Jaipur district; 237 used in `synthetic/locations.csv` (60 panchayat-HQ villages, Muhana + 13 notified mandis, 148 collection centres / warehouses / cold storage, 15 vet hospitals) |
| 4 | Fleet mix | Vehicle types | **VAHAN** registrations via github.com/Vonter/india-vehicle-stats | ✅ `real/vahan/` – monthly new registrations 2020–2026, Jaipur-area offices (RJ14, RJ59, RJ141, Chomu RJ41, Dudu RJ47, Shahpura RJ52, Kotputli RJ32) |
| 5 | Travel time vs OSRM | ETA correction | **Delhivery** trip dataset (github.com/iamjaspreetsingh/DelhiveryCaseStudy) | ✅ `real/delhivery/` – 1,052 Rajasthan segments (Sep–Oct 2018); factors by distance and start hour from 25,992 trips |
| 6 | Where farmers sell | Destination mix | NSS 77th round | ✅ farmers sell 55–93 % in local markets; pack keeps 65 % mandi / 35 % local (assumption, app targets mandi trips) |
| 7 | Road network | Distances, times | Geofabrik extract + OSRM | Optional; straight-line × 1.3 fallback |
| 8 | Yield per acre | Farmer quota | DES / Rajasthan agri dept | ✅ wheat, mustard (oilseeds), bajra (all-India), onion; potato / tomato assumed |
| 9 | Diesel price Jaipur | Pricing | Price sites | ✅ ₹98.25/L (12 Dec 2026) |

UI source labels: **"Real (PMGSY / VAHAN / CEDA / Delhivery)"** for those values, **"Demo data"** for synthetic rows.

### Assumptions (one file: `data/pack/reference/settings.json`, each marked `assumption: true` or with a `source`)

Vehicle capacity + mileage (Tata Ace Gold 7.5 qtl / ~15–18 kmpl; Bolero Pik-Up 15 qtl / 14.3 kmpl ARAI; small truck 30 qtl / 9; tractor-trolley 40 qtl / 4), driver ₹120/h, helper ₹500/day, wear ₹2–5/km, margins, platform fee 5 %, max 9 driving h, livestock kg/head (cow 350, buffalo 450, goat 30, sheep 35) and max 8 h trips (check Transport of Animals Rules), farm-work ₹/acre (jutai 1,200–1,600; buai 500–900; katai 1,000–1,500; thresher ₹900/h CHC vs ₹1,300/h market), land-size distribution, demo traffic factors, road speeds (highway 45, district 32, village 22 km/h).

### Synthetic (`data/pack/synthetic/`, every row `is_synthetic = 1` except locations)

`locations.csv` 237 (real PMGSY coordinates, `is_synthetic = 0`), 119 users (farmers, FPOs, merchants, input dealers, drivers with demo IDs),
40 vehicles (17 tractor-trolley, 10 pickup, 7 small truck, 6 tempo; 7 livestock-capable), 1,031 December shipments
(798 produce, 191 goods, 42 livestock, 114 multi-drop; produce ends at a mandi 589 / collection centre 198 / warehouse 11;
crop mix from real December arrivals), 30 driver route intents (20 D1, 10 D3), 120 farm jobs, 4,000 past trips
(times = estimate × real Delhivery hour factor), 5,000 load offers, 7,180 ratings, 1,198 booking-history rows with
4 fake "farmers" (17.7 % of rows, `is_fraud`), 20 voice phrases.
Demo rules: Farmer ID 12 digits, **IDs ending in 0 fail** (4 farmers unverified on purpose); GSTIN 15-char format, state code 08, not real.
Regenerate: `uv run python data/pack/generate_pack.py --seed 42 --month 12`.

### Collect ourselves

10–20 real Hindi voice recordings; interviews with 3+ farmers and 2+ drivers (the six problem-statement questions + typical load, price per trip, how often empty, how far they'd detour).

### How far to trust the data

- **Tied to reality:** monthly crop mix (CEDA), locations (PMGSY), fleet registrations (VAHAN), travel-time factors (Delhivery), diesel, vehicle specs, yields, farm-work rates.
- **Our guess:** who books what/when/where/how much; accept/reject/cancel behaviour; traffic; ratings; what fraud looks like.
- Cheap checks: synthetic monthly loads per crop should rise and fall like CEDA arrivals; no farmer ships more than their land could produce; compare 5–10 distances with Google Maps; phone 5 farmers + 3 drivers for prices; run the comparison on 3–5 seeds and changed assumptions → report a **range** ("cut costs by X–Y % in every scenario we tried"), not one number.
- **Judges line:** "Real mandi data from CEDA shapes our demand; villages and mandis are real PMGSY locations; travel times are corrected with real truck-trip data. Trips are simulated because no public rural trip data exists. We validated prices and distances with [N] farmers and drivers. Savings are measured on simulated scenarios; the pilot is how we'll prove them for real."

---

## 11. Data pack v2.1 – check results (16 Dec 2026)

Pack v2 (real PMGSY / VAHAN / CEDA / Delhivery data) replaced v1; **v2.1** fixed problems 1–4 in `data/pack/generate_pack.py`,
which now writes `synthetic/_checks.json` and exits with an error if any check is non-zero. The team Muhana point was then put in
`settings.json → locations.muhana_mandi` and the pack regenerated (seed 42). Independent re-check (my own script, not the pack's):
ids consistent (0 unknown); 236 locations, all real PMGSY points except Muhana (team point).
Leftovers at the repo root: `ruralload_data_pack.zip` (v1, 04:40) and an empty `ruralload_data_pack/` – ask before deleting.

**Fixed in v2.1 (verified):**

| # | Problem in v2 | Now |
| --- | --- | --- |
| 1 | Muhana Mandi twice (`mandi-muhana` 3.4 km off; PMGSY `mandi-sanganer-13` 0.6 km off), shipments split 50 / 53 | One `mandi-muhana` at the team point **26.80630, 75.74921**; PMGSY mandi points within 2 km merged; nearest other mandi 6.2 km away. 50 of 1,209 shipments go to Muhana (4 %) |
| 2 | 22 of 42 livestock loads too big for any vehicle | 0 of 48. Space is counted in **livestock units** (cow 1, buffalo 1.25, goat/sheep 0.2; pickup 4 units, small truck 8): `vehicles.max_livestock_units` |
| 3 | 45 shipments > 40 qtl | 0 (max 40 = largest vehicle). FPO orders > 30 qtl are split into lots sharing `shipments.order_id` (63 orders, up to 4 lots; same day, pickup, drop, crop) |
| 4 | 31 of 243 honest farmer × crop totals over land × yield | 0 of 96 (max 0.80): each farmer grows 1–2 crops and ships ≤ 80 % of land × yield per crop per month. FPOs 7.6 % of produce orders |

**Still to handle (V1 and later):**

| # | Point | Evidence | What to do |
| --- | --- | --- | --- |
| 5 | ✅ **Done in V1** – Use livestock units, not heads | `vehicles.max_heads` (4 / 8) is still in the file; 30 of 48 livestock loads have more heads than 4 (up to 25 goats) | Loader drops `max_heads`; planner and `POST /shipments` check units (25 goats = 5 units → only the 8-unit truck); never mixed with produce/goods on board (tested) |
| 6 | One livestock vehicle carries the big loads | Only 6 vehicles take livestock (5 pickups, 1 small truck); 5 loads over 4 units fit only the small truck | Free-rejection demo: rejecting that truck leaves those loads unserved – show "no vehicle" honestly |
| 7 | ✅ **Done in V1 (API)** – Lots of one order | Same `order_id`, one vehicle each | Lots planned separately; `plan.orders` / `GET /orders` price per order (= Σ lots); UI in V4 |
| 8 | Quota is per month against a per-season yield | 80 % a month could reach 2.4× the season over 3 months | V4 anti-cheat: quota per season (or rolling), not per month |
| 9 | ✅ **Done in V1** – "Refuses to save" is only partly true | CSVs were written before the checks ran | Generator now buffers and writes CSVs only after the checks pass (same seed → byte-identical output, verified); test asserts `_checks.json` + an independent re-check (`check_pack`) |
| 10 | Delhivery factor is an upper bound and easy to double-count | Hub-to-hub parcel trucks, waiting included (e.g. 14 km: 86 min actual vs 18 min OSRM); synthetic trips end up at a median **15 km/h**. My median over 1,052 RJ segments is 1.92 (1.94 under 50 km); settings says 1.83 | Use on OSRM times only, never stacked with demo traffic; show a time window, not one ETA; check time windows still fit (unserved count) |
| 11 | Fleet mix "≈ half tractor-trolleys" is softer than `assumption: false` says | Counts **agricultural tractors**: commercial tractor-trolleys only 445 vs 61,088 goods carriers; new registrations, not fleet in use. Pack fleet now 19 tractor-trolley, 10 pickup, 7 tempo, 4 small truck | Call the 50 % an assumption in the UI and the pitch; re-measure costs |
| 12 | Demo cluster changed | Mandis in Sanganer, Phagi, Dudu, Amber (+ Muhana); no Chomu, Bagru or Phulera; villages up to 71 km from Muhana | Use the pack's locations; tests `town-muhana` → `mandi-muhana`; V9 demo cluster |
| 13 | PMGSY mandi names are generic | "Notified mandi, <habitation>"; data vintage not stated | Check shown names on OSM before the demo |
| 14 | `real/arrivals.csv` is **monthly** | Dec 2014–Oct 2025 | OK for busy months; **never retrain the forecast on it** (HANDOFF §5) |
| 15 | ✅ **Re-measured in V1** – Vehicles smaller than the old scenario | tempo 7.5 qtl etc. vs old 25 qtl | Pack, 1–3 Dec, 10 s: OR-Tools ₹94–115/qtl vs solo nearest vehicle ₹170–240 (45–52 % lower) vs solo cheapest vehicle ₹123–146 (**21–23 % lower**); 0 unserved; see MEMORY.md |

## 12. Step prompts (adapted to this repo – paste one per ticket)

Docs live at the **repo root** (not `docs/`). After each step: `uv run pytest -q`, frontend `npx tsc --noEmit` + `npm run lint`, tick TASKS.md, add a MEMORY.md line, tell the user how to see it on localhost.

**V1 – data model + adopt data pack v2.1**
```text
Read HANDOFF.md and SCOPE_V2.md (§10–11). Docs are already updated. Adopt data/pack (v2.1) and extend the data model:
- Pack fixes 1–4 are already done and verified (v2.1, Muhana at the team point via settings.json). Do not regenerate unless needed;
  add a test that every synthetic/_checks.json value is 0 (muhana_entries = 1) and handle §11 items 5, 7, 9.
- Seed data: data/pack/synthetic/*.csv (keep is_synthetic). Map uses synthetic/locations.csv (real PMGSY points).
  backend/app/settings.py loads data/pack/reference/settings.json for all pricing, vehicle, yield, farm-work, livestock, fleet-mix
  and travel-time values – no hard-coded numbers.
- Source labels in API and UI: "Real (PMGSY / VAHAN / CEDA / Delhivery)" vs "Demo data".
- Schemas + backend/db/schema.sql: users (role farmer|fpo|merchant|input_dealer|driver, verified, verification_type farmer_id|gstin|mandi_licence,
  land_acres, rating_avg, rating_count); vehicles (+ mileage_kmpl, fuel, allows_livestock, max_livestock_units (use units, not max_heads), implements, driver_hours_today);
  shipments (+ order_id, shipper_id, load_type produce|goods|livestock, heads, destinations[] ordered, keep drop_id for single);
  locations (+ block, coord_source; types mandi, village, collection_centre, warehouse, cold_storage, veterinary); new farm_jobs, ratings, rejections.
- Keep existing tests passing (town-muhana → mandi-muhana), add tests for the new fields and the pack fixes.
- Re-run eval/compare.py --days 3 on the new data and record the new numbers and the unserved count (old numbers no longer apply).
```

**V2 – driver and shipper modes**
```text
Using backend/optimizer (OR-Tools PDPTW):
1. Vehicle route may END at a chosen destination: end_location per vehicle; separate start/end nodes.
2. Corridor filter for A→B: detour (A→pickup→drop→B minus A→B) ≤ max_detour_km (default 15), fits free capacity, compatible
   (livestock only on allows_livestock vehicles, never mixed with produce/goods).
3. POST /driver/route-loads {vehicle_id, from_id, to_id, depart_min, used_capacity_qtl=0, max_detour_km} → best load set
   (single-vehicle PDPTW ending at to_id) + alternatives (D1; D3 when used_capacity_qtl > 0).
   GET /driver/nearby-loads?vehicle_id&radius_km → open loads by estimated earnings/km (D2).
   POST /shipments accepts destinations[] (S1 multi-drop: one pickup, drops in optimised order), single drop (S2), merchant goods (S3).
4. Results include route points (OSRM if OSRM_URL else straight segments), km, ETA per stop, earnings.
Tests for D1, D2, D3, S1, S2, S3. Use data/pack/synthetic/driver_route_intents.csv for D1/D3 cases.
```

**V3 – pricing**
```text
backend/optimizer/pricing.py, used everywhere a price is shown (values from settings.json):
trip_cost = km × diesel/mileage + driving_h × driver_rate + km × wear + tolls
share_i = trip_cost × (weight_i × direct_km_i) / Σ(weight × direct_km)   (livestock weight = heads × kg/head)
price_i = share_i × (1 + margin[role])  (farmer/fpo 5 %, merchant/input_dealer 15 %)
Caps: price_i ≤ solo price_i; after any rejection the new price ≤ last confirmed price.
Driver earnings = Σ price_i − platform fee. Breakdown per shipper: km, weight, share %, fuel, driver time, wear, margin, solo price, saving.
Keep the existing price_shares fields (RULES.md rule 1). Tests: cap holds, farmer margin < merchant for the same load, breakdown sums to total.
```

**V4 – app screens + map** (absorbs T24 farmer screen and T25 breakdown button)
```text
frontend/ (Next.js App Router, TS, react-leaflet, OSM tiles; Hindi-first labels, mobile-first, big buttons; DESIGN.md).
Reuse TopBar, TripMap, TransporterView. Screens:
- Role picker: Driver / Farmer / Merchant (demo login: pick a seeded user; label "Demo").
- Driver tabs: D1 "Going somewhere" (destination, free capacity) → suggested loads on map + route + earnings, accept/reject each;
  D2 "Find loads" list + map; D3 "I have space".
- Farmer/Merchant "Send goods": pickup, one or many destinations, crop/goods/livestock, quantity or heads, deadline → matched trip,
  route on map, price breakdown card ("How was this calculated?"), confirm (nothing books without it).
- My trips: status, ETA, rate the other side after delivery. Dashboard: "Vehicle breaks down" button → re-plan.
```

**V5 – ratings, rejection, anti-cheat**
```text
- Ratings both ways after a trip (1–5 + comment); averages on cards; low-rated ranked lower.
- Free rejection by driver, farmer or merchant: log it, no penalty, re-match without raising any price (test it).
  Change transporter reject to exclude only that trip/load pairing, not the vehicle for the whole day (SCOPE_V2 §6).
- Anti-cheat: (1) simulated verification (labelled); (2) farmer-rate quota = land_acres × yield (settings) per season → above it merchant rate;
  (3) rules + IsolationForest on data/pack/synthetic/booking_history.csv → flag for review, merchant rate until reviewed.
- GET /admin/flags. Tests for quota and flagging. Report the fraud model's numbers as "on synthetic data".
```

**V5b – demo providers (swappable later)**
```text
1. backend/app/verification.py: Verifier interface + DemoVerifier. Farmer ID 11–12 digits, IDs ending in 0 fail; GSTIN 15-char format;
   mandi licence any non-empty. Store verified, verification_type, verified_at, mode="demo". "Demo verification" badge in the UI.
   VERIFICATION_MODE=demo|live (live raises NotImplementedError).
2. backend/optimizer/traffic.py: TrafficProvider with DelhiveryFactor (settings travel_time_factor_vs_osrm by start hour, applied to OSRM
   times only, labelled "Real (Delhivery) – upper bound") and DemoTraffic (× 1.4 07–10, × 1.3 17–20, × 1.25 near mandis 05–09, else 1.0).
   One provider per ETA – never stack them. "Traffic" map toggle: same route at 8 am vs 2 pm.
   TRAFFIC_MODE=delhivery|demo|google (google uses GOOGLE_MAPS_KEY later).
Tests for both; note in MEMORY.md that both are simulated for the finale.
```

**V6 – Hindi voice bot**
```text
- Mic button on farmer and driver screens: Web Speech API (SpeechRecognition hi-IN) + speechSynthesis hi-IN; show transcript and reply; typing fallback.
- POST /agent/message {user_id, text} → reply + optional action card. With an LLM key: tool calling over backend/agent/tools.py
  (create_shipment, driver_route_loads, nearby_loads, get_quote, get_status, cancel, rate, request_farm_job).
  Without a key: rule-based Hindi/English intent parser (भेजना, क्विंटल, मंडी, गाड़ी, किराया, रद्द, ट्रैक, जुताई, बुवाई, कटाई) filling the same tools.
- The LLM never invents prices/routes; read back and require "हाँ"/yes (or tap) before booking, accepting, cancelling.
- Demo: "मुझे 20 क्विंटल गेहूं मुहाना मंडी भेजना है" → asks village & time → quote with breakdown → "हाँ" → booked.
Tests on data/pack/synthetic/voice_test_phrases.csv.
```

**V7 – AI/ML features** (all labelled; synthetic where real data is missing)
```text
1. Forecast: already trained on DAILY CEDA data (T42, models/). Do NOT retrain on monthly data/pack/real/arrivals.csv.
   Serve it: GET /forecast?commodity&weeks= (XGBoost for wheat/mustard/bajra, moving average for onion/potato/tomato) and
   "expected busy months" from the monthly file on the mandi/driver screen (T42c).
2. ETA: the V5b traffic provider on OSRM times; small regression on trip_history.csv (synthetic times built from real Delhivery hour factors – label it; it can only learn those factors back).
3. Load ranking for D1/D2: logistic regression on load_offers_history.csv (earnings/km, detour, pickup km, shipper rating, fill).
4. Cancellation risk per trip (trip_history.csv) → pre-select a backup vehicle when high.
5. Best mandi to sell (S1): CEDA modal prices (download with the price data_type) minus transport cost; synthetic if not downloaded.
Record each model, inputs and metrics in MEMORY.md with "synthetic" where it is.
```

**V8 – livestock, farm work, driving hours**
```text
1. Livestock: heads + animal type (cow, buffalo, goat, sheep); allows_livestock vehicles only; never mixed; max trip hours (settings);
   price by heads × kg/head. In the farmer form and driver loads.
2. Farm jobs: farmers request jutai/buai/katai (acres, date, village); tractor owners with the implement see nearby jobs and accept;
   price per acre (settings) + travel cost; ratings after. Farmer "Farm work" tab, driver "Farm jobs" tab. Endpoints + tests.
3. Driving hours per driver per day; block trips beyond the limit (default 9 h); optional helper cost in the breakdown (flag, off by default).
```

**V9 – test, demo data, buffer**
```text
- uv run pytest -q; eval/compare.py --days 5 on 3–5 seeds → report a range.
- Clean demo scenario on the pack's real locations (Muhana + Sanganer / Phagi / Dudu / Amber mandis): 3 drivers (one livestock vehicle, one tractor with plough), 6 farmers, 2 merchants, 1 FPO.
- DEMO.md (repo root): 5-minute script – D1, S1 multi-drop, price breakdown, merchant vs farmer price, Hindi voice booking,
  reject + re-match, rating, livestock, farm job, forecast. List anything unfinished honestly at the top.
- Screenshots of each screen into screens/. Tick TASKS.md; MEMORY.md: decisions + what is simulated vs real.
```
