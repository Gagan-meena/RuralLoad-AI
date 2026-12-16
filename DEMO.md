# Demo notes – read before presenting

> **Restart the backend before each demo run** – accepts, rejects, bookings and plans live in memory.

## Not done yet (be honest if asked)

- My trips + rating screen, and ratings both ways (shipper ↔ driver) – ratings shown are demo data only
- Re-match after a driver rejects a booked load; farmer quota (anti-cheat) not enforced in booking
- Hindi voice bot: cards are read aloud (🔊, browser voice, needs a Hindi voice such as Chrome's "Google हिन्दी" and internet); no voice input / voice booking yet. Farm work booking; driving-hours limit
- Livestock booking: works in the API and tests, not clicked through in the browser
- Extra ML models (demand forecast, ETA, price) – roadmap only
- Straight lines between stops, not roads (no OSRM in the demo)
- No GPS: the truck position is simulated from the planned route ("डेमो ट्रैकिंग (GPS नहीं)", 10× speed)

All shipments, users and vehicles are **demo data** (synthetic, data pack v2.1). Places come from PMGSY; the Muhana mandi point is the team's (26.8063, 75.74921 – check it on a map).

## Pitch numbers (5 days × 3 seeds = 15 day-runs, 16 Dec)

| Setting | OR-Tools vs solo on the cheapest vehicle (₹/qtl) | Unserved / late (OR-Tools, 15 days) |
| --- | --- | --- |
| `TRAFFIC_MODE=off` | **12–24 % lower, median 20 %** | 1 / 0 |
| `TRAFFIC_MODE=demo` (default) | **7–23 % lower, median 18 %** | 10 / 5 (solo 10 / 3 – same impossible windows) |

Say "about 20 % cheaper per quintal than each shipper booking the cheapest vehicle alone, on synthetic data". Synthetic data – never claim it as measured in the field.
Platform money is not always positive: with demo traffic one day lost ₹7,958 (subsidy to keep drivers whole); over 15 days the platform keeps ₹14,783 net (traffic off: ₹38,002, every day positive). A re-run on 16 Dec (step N1) gave worst day −₹2,919, Σ ₹20,687 (demo) and Σ ₹38,529 (off) – OR-Tools varies between runs; quote ranges, not one day.

If asked why the platform ever pays: a few shared trips cost more than their shippers' solo trips together, because the cheapest vehicles are busy elsewhere. After solving we split such a trip when free vehicles can do it cheaper (step N1); on synthetic data that happened once in 30 day-runs – the free vehicles were usually dearer.

Return loads are **not** a pitch number (pooled vs separate flips between runs).

## Loads that fail for every method with demo traffic (not a planner bug)

Under `TRAFFIC_MODE=demo` these happen for OR-Tools, FCFS and solo alike – the deadlines can't be met in the 07–10 peak (×1.4), even with the load alone on the cheapest suitable vehicle. With traffic off they are served on time.

| Day | Load | What | Window | Result |
| --- | --- | --- | --- | --- |
| 1 Dec | s00026 | 40 qtl tomato, v1021142 → mandi-amber-6 + mandi-amber-5 (2 drops) | ready 05:32, deadline 09:41 | unserved |
| 2 Dec | s00051 | 30 qtl tomato, v160648 → mandi-dudu-10 | ready 06:58, deadline 10:06 | unserved |
| 2 Dec | s00052 | 16 qtl tomato, v160648 → mandi-dudu-10 (same village and window as s00051) | ready 06:58, deadline 10:06 | unserved |
| 2 Dec | s00054 | 24 qtl tomato → mandi-amber-11 (veh017) | deadline 11:28 | **late**: arrives 11:38 (10 min) |

If someone asks: "The planner refuses a load it can't deliver on time instead of promising and missing it; the one late arrival is a leg in the morning peak that our buffer (10 %) didn't fully cover."

## Money (shown on the breakdown)

- price = base × (1 + margin): farmer/FPO 5 %, merchant/input dealer 15 %. The margin **is** the platform fee; the driver gets the base.
- Nobody pays more than their solo price (solo trip on the cheapest vehicle × the same margin); minimum fare ₹200 (never above solo).
- The driver always gets the full trip cost. If capped shippers can't cover it, the uncapped ones on the trip pay more (within their caps), then the platform fee; any rest is `platform_subsidy_rs` (1–3 Dec, demo traffic: ₹5,036 subsidy vs ₹11,748 fees kept).
- D1/D3/D2 (driver goes anyway): base = extra cost the load causes + 50 % of (solo − extra cost), capped at solo.

## Click path (screens)

- `/driver` opens on veh022 (Chauru → Muhana, 1 Dec, 07:00): 3 loads on the way → "सभी स्वीकार करें" → one trip, ₹1,479. The Chomu corridor (veh021, cc099 → Muhana) has only 1 load that day.
- `/book`: farmer, onion 10 qtl, "Add a mandi" → 6 + 4 qtl (a wrong sum shows the error) → Get price → breakdown card → Confirm. FPO 45 qtl → 2 lots, one price.
- After Confirm: "ड्राइवर ढूँढ रहे हैं…" with a pulsing pickup and "shown to N nearby drivers" (vehicles that fit, based within 25 km – nobody is notified, the load is on their map). Accept the trip on `/transporter` (or on the driver map) → within 3 s "ड्राइवर मिल गया" with name, vehicle, rating, phone. On the found card: "रद्द करें (N मिनट बचे)" counts down 15 min; on `/transporter` (day, vehicle) the same trip shows ▶ Start ride + the same countdown. Start ride → the farmer sees "🚚 रास्ते में" and can no longer cancel (backend 409 "रद्द करने का समय निकल गया"); Delivered → "पहुँच गया".
- Tracking (N3b, simulated, 10× speed): after the driver is found the farmer sees a 🚚 on the map (moves every 3 s once the ride starts) and "📍 मेरी गाड़ी कहाँ है?" → "ड्राइवर X km दूर, लगभग N मिनट में पहुँचेगा", after pickup "आपका माल मंडी से X km दूर, N मिनट". `/driver` → pick the driver → tab "मेरी ट्रिप" → day: Start ride, 📍 Next stop reached, ✓ Delivered, Cancel (15-min countdown). If the farmer cancels, the driver gets a red banner "किसान ने बुकिंग रद्द की" (OK closes it for good).
- Live D3 (N3c): once the ride is started, मेरी ट्रिप shows "➕ रास्ते में और लोड" – free space bar (capacity − on board now) and loads that fit the rest of the route; "इस ट्रिप में जोड़ें" adds it to the same trip (earlier stops and prices unchanged). Speed switch ×10 / ×30 / ×60 top-left on the map; the farmer card says "आपसे पहले N पड़ाव" when other stops come first.
- `/driver` → tab "नक्शे पर लोड": every open load in view as 🌾 / 📦 / 🐄 at its village; tap → card (village only, no farmer name or phone) → Accept / Reject.
- Restart the backend before a demo run: accepts, rejects and bookings live in memory.
