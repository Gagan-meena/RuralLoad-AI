# PRD – RuralLoad AI

Product Requirements Document. Last updated: 16 Dec 2026 (scope expanded – details in `SCOPE_V2.md`).

## 1. One line

RuralLoad AI pools nearby rural shipments into shared, fairly priced trips and fills empty return legs, so tempos and tractors stop running half-empty.

## 2. Context

- **Event:** Tech4Bharat, GAVS 2026 hackathon. Theme: Rural FMCG and logistics. Problem 5.3 (Applied AI Systems).
- **Stage:** prototype development. Grand Finale (live demo + pitch) at Bangalore Palace on **27 Dec 2026**.
- **Judging:** technical merit and entrepreneurial potential.
- **Pilot geography:** Rajasthan, Jaipur district. Since data pack v2 (16 Dec): real PMGSY locations around Muhana Mandi – notified mandis in Sanganer, Phagi, Dudu and Amber blocks, 60 panchayat-HQ villages (Sambhar, Dudu, Phagi, Sanganer, Amber, Jhotwara), collection centres and warehouses. Earlier cluster (Chomu, Bagru, Phulera, Sambhar towns) replaced. Not yet field-confirmed.

## 3. Problem (from problem statement 5.3)

Farmers with produce ready, and small units waiting for materials, struggle to find an affordable vehicle at the right time. People phone a driver they know, wait, pay for a full trip on a part load, and the vehicle usually comes back empty. Neighbouring loads are never combined, and a cancellation means starting over.

Consequences: high freight cost per unit, produce spoils while waiting, transporters lose money on every empty return.

What makes it hard: a large combinatorial problem with uncertain demand; informal transporters must be brought on board.

## 4. Users

| User | Need | What they do in RuralLoad AI |
| --- | --- | --- |
| Farmer | Cheap, timely transport for harvest | Book a load (voice or app), see shared trip and price breakdown, confirm |
| FPO | Move many members' produce together | Book pooled shipments for members |
| Tempo / tractor owner | Full trips, paid return legs | Register vehicle, see proposed bundles and earnings, accept or reject |
| Mandi trader / commission agent | Know what is arriving | Share expected arrivals and dispatch needs (aggregated view) |
| Input dealer / small factory | Deliver fertilizer, seeds, materials to villages | Post deliveries that become return loads |
| Merchant / trader | Send goods cheaply | S3 goods bookings at merchant rate; fills drivers' return trips |
| Driver (owner-driver) | Never drive empty | D1 "going to X, fill my vehicle", D2 "find loads near me", D3 "loaded but have space" |
| Farmer needing farm work | Tractor + operator for jutai / buai / katai | Farm-work job request, priced per acre (roadmap module) |

**Modes (16 Dec):** driver D1 / D2 / D3; shipper S1 multi-drop, S2 single drop, S3 merchant goods; livestock as its own load type (heads, suitable vehicles only, never mixed with food). See `SCOPE_V2.md` §1–2.

## 5. Rules the product must follow (non-negotiable)

1. Every shipper on a shared trip sees how their price was calculated.
2. Transporters take loads by choice. The system only proposes; nothing is assigned automatically.
3. Booking, price acceptance and cancellation need explicit user confirmation.
4. The LLM never decides routes, prices or availability; the optimizer does.
5. Quantum-inspired methods are optional and must be benchmarked against a simple baseline.
6. Synthetic data is always labelled synthetic. Savings are measured, never claimed in advance.
7. Anyone can reject a request with no penalty and no extra charge; re-matching never raises a confirmed price.
8. Simulated parts (ID verification, traffic, models trained on synthetic data) are labelled "demo" in the UI and the pitch; real inputs carry their source ("Real (PMGSY / VAHAN / CEDA / Delhivery)").

## 6. Features and priority

| # | Feature | Priority |
| --- | --- | --- |
| F1 | Shipment requests (farmer, FPO, input dealer) | Must |
| F2 | Vehicle registration | Must |
| F3 | Matching and load pooling | Must |
| F4 | Multi-stop route optimization (OR-Tools PDPTW) | Must |
| F5 | Fair cost sharing with visible breakdown | Must |
| F6 | Return-load matching | Must |
| F7 | Transporter accept / reject | Must |
| F8 | Re-plan on cancellation or breakdown | Should |
| F9 | Map dashboard | Should |
| F10 | Mandi demand view | Should |
| F11 | Hindi voice booking with confirmation | Should |
| F12 | ML demand forecast | Nice |
| F13 | QUBO + simulated annealing benchmark | Nice |
| F14 | Driver modes D1 / D2 / D3 (vehicle may end at the driver's destination) | Must |
| F15 | Shipper modes S1 multi-drop / S2 / S3 merchant goods | Must |
| F16 | Mileage-based pricing (diesel ÷ kmpl + driver time + wear + tolls) with farmer 5 % / merchant 15 % margin | Must |
| F17 | Livestock load type | Should |
| F18 | Ratings both ways; free rejection | Should |
| F19 | Anti-cheat: demo verification, farmer-rate quota, anomaly flags | Should |
| F20 | Traffic-aware ETAs (demo time-of-day factors; Google later) | Nice |
| F21 | ML: ETA correction, load ranking, cancellation risk, best mandi to sell (synthetic → labelled) | Nice |
| F22 | Farm-work jobs (jutai / buai / katai) | Nice – roadmap if time runs out |
| F23 | Driving-hours limit + helper cost | Nice – roadmap |
| – | Rajasthani and more languages, GPS tracking, payments, real ID checks, live traffic | Out of scope for the finale |

## 7. Success metrics

Measured on synthetic scenarios, comparing solo booking vs FCFS vs OR-Tools:

- Cost per quintal (₹)
- Vehicle utilization (load-km ÷ capacity-km)
- Empty-return distance and share of total km
- On-time delivery and fulfillment rate
- Fairness: number of shippers whose share exceeds their solo-trip cost (target: 0)
- Solver time and objective value
- Voice: recognition accuracy, task completion, correct confirmations

## 8. Finale demo (the one story to show)

A farmer speaks in Hindi → creates a shipment → RuralLoad AI finds nearby compatible loads → OR-Tools builds a shared trip → the assistant explains each farmer's price → the farmer confirms by voice → the transporter accepts → a return load fills the trip home → a vehicle drops out and only affected shipments are re-planned.

Expanded demo (V9 writes `DEMO.md`): driver D1 "going to Chomu" gets loads along the way · farmer S1 sells at two mandis · same load priced for a farmer vs a merchant · reject + re-match without a higher price · rating · livestock load · farm job · forecast of busy weeks.

## 9. Open questions

- Prototype-round submission deadline and required artefacts (repo, video, deck).
- Exact pilot cluster after road checks.
- Hindi speech-to-text / text-to-speech provider and LLM provider.
- Team size and roles.
- Field interviews: answers to the six problem-statement questions – plus typical load, price per trip, how often empty, how far drivers would detour (to replace pricing assumptions).
- Margins, driver rate, wear: assumptions until field data (`data/pack/reference/settings.json`).
