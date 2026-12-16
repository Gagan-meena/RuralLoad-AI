# HANDOFF – RuralLoad AI (updated 16 Dec 2026, session 6 – RESET to a simple booking app; step S1 done)

> **RESET 16 Dec:** the app is now a plain "book a vehicle" app (farmer + rider, SQLite). Read **`PLAN.md`** first
> (section 0 + steps S1–S5). The optimizer version below is history, kept as tag `v1-optimizer` (commit `f5f1654`)
> for the pitch numbers; its code stays in the repo but is hidden from the new app.
>
> **S7a done (uncommitted):** "📈 मंडी में आने वाला माल" AI forecast card (rider find tab, farmer home): real XGBoost / moving
> average on real CEDA data + synthetic weeks since Nov 2025, labelled. Next suggested: S7b optimizer suggestion, S7 DEMO.md.
>
> **S6 done:** http://localhost:3000/ now opens `/v2` (old pages hidden, `NEXT_PUBLIC_SHOW_V1=1` to see them);
> "↺ डेमो फिर से शुरू करें" at the bottom of the login page re-seeds the demo DB; farmers with a vehicle get
> "🚚 मेरी गाड़ी खाली जा रही है" (`/v2/farmer/empty`). Next suggested: S7 DEMO.md, S8 no-internet plan.
>
> **S5 done:** 🎤 "बोलकर बुक करें" on farmer home (type box if no mic), 🔊 on every card,
> simulated 🚚 tracking on the farmer status page and rider trip card. Real-mic check still to do by a person in Chrome.
>
> **S4 done:** rider **http://localhost:3000/v2** → tap Kailash Jat → 🔍 लोड खोजें (map + list) →
> ✓ स्वीकार करें → 🚚 मेरी ट्रिप (▶ start, ✓ delivered, rate farmer); 🛣️ मैं जा रहा हूँ → loads on the way. Next: **S5**.
>
> **S3 done:** login **http://localhost:3000/v2** (phone or tap a demo user; role picker for
> farmer + rider) → farmer home → माल भेजें → price + breakdown → confirm → live status → driver found → on the way →
> delivered → rate. DB check page now at `/v2/db`; rider page is a placeholder. Next: **S4** rider screens.
>
> **S2 done:** simple pricing `app/simple_pricing.py` (pickup → drop, smallest vehicle type, min fare ₹200),
> `/v2` API `app/simple_api.py` on SQLite, plain page **http://localhost:3000/v2** (pick a user → roles → loads).
> Tag `v1-optimizer` exists (f5f1654). Next: **S3** login screen + farmer screens. Tests: quick 40, full 85 (`-n auto`, ~2 min).
>
> **S1 done (committed 547e42a):** `backend/db/` (models, session, seed), SQLite `data/app.db` (git-ignored, created on API
> startup, seeded with `uv run python backend/db/seed.py`; `--reset` to start again, `--reprice` after a pricing change), `app/quote.py` + `pricing.solo_quote`
> (price of one load), tests `backend/tests/test_app_db.py`. Next: **S2** simple backend (post load, post ride, accept,
> start, deliver, cancel). Tests now: quick 33 passed, full 78 passed in ~2 min with `uv run pytest -q -n auto`.


Read this first in a new chat, then **`TASKS.md`** (next-session order at the bottom), **`MEMORY.md`**
(decisions table + log + results), **`DEMO.md`** (pitch numbers, what is not done) and **`SCOPE_V2.md`**.
Everything else is in `PRD.md`, `ARCHITECTURE.md`, `RULES.md`, `DESIGN.md`, `SECURITY.md` – all at the
**repo root** (the `docs/` folder is empty; prompts that say `docs/X.md` mean `X.md` at the root).

## 0. Rules for the assistant (from the user – never break)

- **Never commit.** No `git commit / reset / rm / push / add` – the user makes every commit. When work is
  ready, give them the exact commands and a commit message. Read-only git (`status`, `log`, `diff`) is fine.
  Pasted plans that say "commit" mean "give me the message".
- Work **one step at a time**; end each step with the **test pass/fail count first**, then what changed
  (files), numbers asked for, "anything not done", and how to see it on **localhost** (URL + clicks).
- After each step: tick `TASKS.md`, add a log line (and decisions) to `MEMORY.md`, update this file.
- Numbers must be measured, labelled synthetic, and quoted honestly (PRD rule 6). Say when something
  is a deviation from the instruction and why.
- Screenshots: the user can't see files on this machine – open them yourself (Read tool) and describe
  what is in them (Hindi labels, route lines).

## 1. Where we are

- **Finale demo 27 Dec 2026** (Bangalore Palace). Build target was 17:00 on 16 Dec.
- **Done (all on pack v2.1, synthetic loads on real PMGSY places):**
  - Planner: OR-Tools PDPTW with multi-drop runs, livestock never mixed, vehicle end points (driver modes),
    demo traffic (planner = vehicle's average factor over its working hours × 1.10), `late` metric.
  - Pricing: solo = cheapest compatible vehicle that meets the window; price = base × (1 + margin) where
    the **margin is the platform fee** (farmer/FPO 5 %, merchant/input dealer 15 %); cap price ≤ solo × (1 + margin);
    minimum fare ₹200 (never above solo); driver always gets the full trip cost (platform pays any gap:
    `platform_subsidy_rs`, per trip, not pooled); D1/D3/D2 price = extra cost + 50 % of (solo − extra), capped.
  - Driver API + screen **`/driver`** (D1 कहीं जा रहे हैं / D2 लोड खोजें / D3 जगह खाली है; Hindi first,
    English toggle; Accept all = one trip; accepted loads stay on the next search; Reject = no penalty).
  - Booking screen **`/book`** (farmer/FPO/merchant/input dealer; produce/goods/livestock; up to 3 mandis
    with qty per drop; quote → "कीमत कैसे बनी" breakdown card → Confirm/Cancel; FPO > 30 qtl → lots, one price).
  - Earlier: dashboard `/`, transporter `/transporter`, compare table, forecast (T42).
- **Step N1 (unpool) done in session 5** – `optimizer/unpool.py`, called after OR-Tools in `app/main.py::_run` and in
  `eval/compare.py` (before/after rows from one solve). It split only 1 of 45 over-solo trips in 30 day-runs (free
  vehicles are dearer than the busy cheapest ones); N1b (re-solve with costly pairs kept apart) is proposed, not agreed.
- **Step N2 done in session 5** – request map tab on `/driver`, farmer searching → driver found on `/book`;
  `GET /requests/open`, `GET /orders/{id}/status` (driver details only for the order's shipper, `user_id` = demo login).
- **Step N3a done** – `PLAN_LOCK` around plan-changing endpoints; trip states proposed → accepted → started → delivered
  (`/trips/{id}/start`, `/deliver`, `/cancel`); 15-min cancel window (`settings cancel_window_min`, 409 "रद्द करने का
  समय निकल गया"); countdowns on `/book` and `/transporter`; fake phones 90000 00xxx; `@pytest.mark.slow`.
- **Step N3b done** – simulated tracking (no GPS): `GET /trips/{id}/position` (driver + matched shippers only),
  `POST /trips/{id}/arrive`, `GET /driver/trips`; `settings demo_speedup` 10; moving 🚚 + "📍 मेरी गाड़ी कहाँ है?" card
  on `/book`; `/driver` tab मेरी ट्रिप (Start / Next stop / Delivered / Cancel); driver cancel hides those loads for that
  vehicle only; farmer cancel → banner on `/driver`.
- **Step N3c done (uncommitted at end of session 5)** – live D3: `optimizer/live.py`, `GET /trips/{id}/more-loads`,
  `POST /trips/{id}/add-load` (new load joins the started trip after its next stop; agreed stops/prices unchanged);
  re-plan leaves started/delivered trips out of the solve; speed switch ×10/×30/×60 (`POST /trips/{id}/speed`);
  "आपसे पहले N पड़ाव"; truck "यात्रा शुरू नहीं हुई" before start; banner ack (`POST /notices/{id}/ack`).
  Committed by the user as `7e9213a`.
- **Step N4a done (session 6, uncommitted)** – 🔊 read aloud in Hindi: `frontend/lib/speech.ts` (browser speechSynthesis,
  hi-IN, rate 0.9; all spoken texts in one place), `components/SpeakButton.tsx`; on driver cards (map, D1/D2/D3, live D3),
  farmer price card, "ड्राइवर मिल गया" (auto-speaks once, toggle "अपने-आप बोलें") and "📍 मेरी गाड़ी कहाँ है?"; spinner
  "जोड़ रहे हैं…" on live D3 add; D1/D3 loads carry `deadline_min`. Chrome here uses "Google हिन्दी" (network voice).
  pytest-xdist added in S1: `uv run pytest -q -n auto`.
- **Next-session order** (TASKS.md bottom): ~~unpool~~ → ~~N2~~ → ~~N3a/b/c (ride states, tracking, live D3)~~ →
  Hindi voice bot (N4a read-aloud done; voice input not) → My trips + rating → reject re-match + quota → livestock click-through → farm work + driving
  hours → Chomu demo scenario. Then the rest of V4–V9. The user usually pastes the next step (PM assistant).
- **Not done yet** list is at the top of `DEMO.md`.
- Tests: `uv run pytest -q` → **73 passed** (~8 min, serial; xdist not installed yet). Quick: `uv run pytest -q -m "not slow"` → 28 passed (~2 s). Frontend `npx tsc --noEmit` + `npm run lint` clean.
- **Git:** branch `main`; latest user commits `212b75d` N1, `60dc140` N2, `759023b` N3a, `db2e122` N3b. Older:
  `2f29e71`, `fd8ef97` (user), `fbd671f` (assistant – made before the no-commit rule).
  No remote yet; push with `gh repo create ruralload-ai --private --source=. --remote=origin --push`.
  This HANDOFF / MEMORY update is **uncommitted** – the user commits it.
- Servers: none running at the end of session 5 (the user stopped :8000 / :3000; the assistant's test servers on
  :8001 / :3001 were stopped). Click-tests ran on 8001/3001 (`NEXT_PUBLIC_API_URL=http://localhost:8001`).

## 2. How the user works

- The user pastes step instructions written by **another assistant** acting as project manager (timetables,
  "Step 2a … Max 15 min", review verdicts). Follow the step, but check its claims: on 16 Dec it wrongly said
  it had updated MEMORY.md, said a test count was missing when it wasn't, and assumed git existed.
  Point such things out briefly and politely in the report.
- The user checks every step in the browser; restart the backend before a demo run (state is in memory).
- Two early forecast "wins" were data artefacts – always check inputs before believing a score.

## 3. Run it

```bash
# repo root
uv sync
uv run uvicorn app.main:app --app-dir backend --port 8000      # http://127.0.0.1:8000/docs
cd frontend && npm install && npm run dev                       # http://localhost:3000  (/, /transporter, /book, /driver)
uv run pytest -q -m "not slow"                                 # quick: no OR-Tools day plans (~2 s)
uv run pytest -q                                                # full (~5 min)
uv run python eval/compare.py --days 5                          # TRAFFIC_MODE=off|demo (default demo); --results FILE for parallel runs
uv run python data/pack/generate_pack.py --seed 43 --out DIR    # other seeds (DIR/synthetic, symlink real/ and reference/), PACK_DIR=DIR
```
Click-tests: Playwright (Python, dev dependency) headless against :3000; scripts used this session were in the
session scratchpad (gone). Restart the backend after a click-test so the user starts clean.

## 4. What session 4 built (16 Dec) – files

| Step | Files | Notes |
| --- | --- | --- |
| V1 (pack v2.1) | `app/settings.py`, `app/pack.py`, `app/orders.py`, `app/main.py`, `optimizer/*`, `db/schema.sql` | Loader + independent check; orders with lots; multi-drop as one "drop run" node |
| Fixes 1–4 | `optimizer/pricing.py` | One solo price (cheapest vehicle); per-drop quantities (`split_mode`); agent tools read orders; hour factor |
| 2a / 2a-4 / 2b-1 | `optimizer/driver.py`, `core.py`, `pdptw.py`, `baselines.py` | Driver modes D1/D2/D3; vehicle `end_id` (node V+2K+v), `fixed_start`; `penalty_rs`, `max_route_km`; demo traffic from `traffic_demo_factors`; average-hours planner factor; solo/FCFS with same times & windows |
| 2b-2 | `pricing.py` (`cost_shares`, `d1_prices`, `cap_at_solo(floor=)`, `trip_money`) | Margin = platform fee; breakdown fields fuel/driver time/wear = base, base + fee = price; `trip.money` |
| 3a | `components/DriverView.tsx`, `DriverMap.tsx`, `app/driver/page.tsx` | `POST /driver/offers` (proposed trip → `/trips/{id}/accept`, rule 2), `POST /loads/{id}/reject` |
| 3b | `components/BookingView.tsx`, `app/book/page.tsx`; `lib/api.ts` | `POST /orders/{id}/quote`, `/confirm`, `/cancel`; accept-all; place-name fix (village literally "Mandi") |
| W | `eval/compare.py`, `DEMO.md` | `--results`, all-capped trips, daily net platform money; 5 days × 3 seeds |

Settings added to `data/pack/reference/settings.json` (generator output unchanged): `routing_fallback`,
`traffic_mode` (env `TRAFFIC_MODE`), `traffic_buffer_pct` 10, `driver_modes.max_detour_km` 15,
`pricing.min_fare_rs` 200, `pricing.d1_saving_split` 0.5.

## 5. Data facts (hard-won – don't rediscover)

- **CEDA Agri-Market** (agmarknet.ceda.ashoka.edu.in): downloads need a one-time sign-in (email + organisation + terms + **OTP typed by the user**). Session is stored in `data/scrapers/.ceda_profile/` (git-ignored, personal – never publish). Never fill the OTP or a user's details without them asking.
- The popup's date field rejects old start dates → use **API mode**: `POST /api/quantities` from inside the signed-in page, body
  `{state_id 8, district_id 110, commodity_id, start_date, end_date, data_type "quantity", chart_type "datadownload", calculation_type "d"}`.
  IDs: wheat 1, mustard 12, onion 23, potato 24, bajra 28, tomato 78.
- **API returns max 1,000 rows, newest first** → script halves windows that hit the cap.
- `data/raw/ceda_api/jaipur_<crop>_quantity.csv` – daily per market, 2001–2025. **All crops miss 31 May–5 Aug 2024 at source.**
- `data/raw/agmarknet/` = older manual downloads: **capped and gappy – do not train on it.** `real/arrivals.csv` is monthly – never train on it.
- **Pack v2.1:** Muhana mandi = team point 26.80630, 75.74921 (`settings.json → locations.muhana_mandi`; the team should still check it on a map). **No Chomu location** – `cc099` Biharipura collection centre (4.4 km away) stands in. The cc099 → Muhana corridor has at most 1 load per day; the D1 demo uses **veh022** (Chauru → Muhana, 1 Dec, 07:00, 3 loads). Livestock in space units (`max_heads` in vehicles.csv ignored). FPO lots share `order_id`. A PMGSY village is literally called "Mandi" (Phagi).
- Delhivery hour factor = parcel trucks incl. hub waiting (upper bound) – OSRM times only, never stacked with demo traffic; its shape makes 2 pm slower than 8 am, so demo traffic uses `traffic_demo_factors` instead.

## 6. Results (synthetic data – say so)

**Final eval, 5 days × 3 seeds (15 day-runs per mode), 10 s, OR-Tools vs solo on the cheapest vehicle (₹/qtl):**

| Traffic | OR-Tools ₹/qtl | Solo ₹/qtl | Saving (median) | Unserved OR/solo | Late OR/solo | Daily net platform money | All-capped trips/day |
| --- | --- | --- | --- | --- | --- | --- | --- |
| off | 78–118 | 99–147 | 12–24 % (20 %) | 1 / 1 | 0 / 0 | ₹590–4,257 | 0–2 |
| demo | 81–132 | 101–153 | 7–23 % (18 %) | 10 / 10 | 5 / 3 | −₹7,958–3,998 | 1–5 |

0 shippers above solo. Pitch: "about 20 % cheaper per quintal than booking the cheapest vehicle alone, synthetic data".
Return loads are **not** a pitch number (flip between runs). Demo-traffic unserved/late loads are named in DEMO.md.

**Forecast (real CEDA, Jaipur weekly, test Nov 2024–Nov 2025, WAPE):** wheat 0.34 / mustard 0.34 / bajra 0.41 (XGBoost);
onion / potato / tomato: moving average wins (0.43 / 0.38 / 0.36).

## 7. Open issues (known, not fixed)

- **All-capped trips:** some pooled trips cost more than their shippers' solo trips added up (solver minimises fleet cost) → platform subsidy; one demo day nets −₹7,958 (step W run; −₹2,919 in the N1 run – solver noise). N1 unpool splits only
  when free vehicles make it cheaper: 1 of 45 trips. Real fix needs the solver to move the busy cheap vehicles (N1b).
- Demo traffic: planner uses the average factor, so a leg in the 07–10 peak can arrive late (counted as `late`).
- Driver trips: one accepted trip per A→B is extended by later accepts; accepted trips on a *different* route are not counted in a new search.
- D2 searches from the vehicle's home (no GPS) – shown on screen.
- Booking page is bilingual inline (no toggle); livestock booking not clicked through in the browser.
- Deferred: PostGIS (T30), OSRM road distances (T31), auth (T32), Li & Lim benchmark (T44), field work (T60–T64).

## 8. Gotchas

- **Two `next dev` servers in `frontend/` share `.next`:** when the user's :3000 rebuilds, a second server on :3001 serves a
  bundle with `localhost:8000` baked in (NEXT_PUBLIC_API_URL is inlined) – a click-test then writes into the user's backend.
  Click-test from a copy: `rsync -a --exclude node_modules --exclude .next frontend/ $SCRATCH/fe/`, symlink `node_modules`,
  `.env.local` = `NEXT_PUBLIC_API_URL=http://localhost:8001`, `npx next dev -p 3001` there.
- Speech (N4a): Chrome needs a user click before `speechSynthesis.speak` works; the auto "driver found" speech relies on the
  earlier Confirm click. "Google हिन्दी" is a network voice (needs internet at the demo).

- **Race fixed (N3a):** plan-changing endpoints share one lock (`PLAN_LOCK`); a request waits while a re-plan (~10 s) runs.
- Re-plan leaves started / delivered trips out of the solve (N3c); live D3 adds loads only after the stop the truck is heading to (`optimizer/live.py`).
- Tracking is simulated (N3b): `demo_speedup` 10 in settings; tests move the clock and call `/arrive`. Driver cancel no longer takes the vehicle off for the day – only those loads are hidden for it.
- `--reload` restarts the backend on every code change: in-memory bookings and accepts are gone after each edit.
- Cancel window tests move the clock with `monkeypatch.setattr(app.main, "_now", ...)`.
- Backend since session 5 runs with `--reload` (started by the assistant at the user's request).

- API state is in memory: a backend restart (incl. `--reload`) loses plans, bookings, accepts and rejects.
- `POST /plans/{day}` re-plans from scratch (accepted trips back to proposed); `_replan` (quote, cancel, reject) keeps accepted trips.
- Driver-mode trips (`drvNNNNN`) live in `STATE["driver_trips"]`, not in the day plan; their loads and vehicle are removed from planning.
- `share_rs` = base (driver's part); `price_rs` = what the shipper pays; orders have `price_rs`, `platform_fee_rs`, `driver_rs`, `solo_price_rs`.
- OR-Tools time limit is wall-clock: running several evals in parallel slightly worsens OR-Tools results.
- Leftovers (git-ignored now): `ruralload_data_pack.zip`, empty `ruralload_data_pack/`, `data/ruralload_data_pack*.zip`, `data/pack_v1/` (tracked) – ask before deleting.
