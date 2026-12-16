# SECURITY & ACCESS – RuralLoad AI

Plain-English rules for who can log in, who can see what, and what happens when things break. Last updated: 16 Dec 2026.

> Current prototype status: **no authentication yet**; the API is open on localhost with in-memory data. Everything below is the target for the build. For the finale demo, run locally and use only synthetic data.

## 1. How users log in

| User | Method | Why |
| --- | --- | --- |
| Farmer, FPO, transporter, input dealer, mandi trader | Mobile number + one-time code (OTP) by SMS | Most rural users have a phone number, not an email or password |
| Voice users | Same phone number; the call or app session is tied to it | No typing needed |
| Admin (team) | Email + password + second factor | Small number of trusted operators |

- Sessions use short-lived tokens (for example 24 hours) with refresh.
- Limit OTP attempts (for example 5 per hour per number) to stop guessing.
- For the hackathon demo, a fixed list of demo accounts is acceptable; say so on the slide.

## 2. Roles and permissions

| Action | Farmer | FPO | Transporter | Mandi trader | Input dealer | Admin |
| --- | --- | --- | --- | --- | --- | --- |
| Create own shipment | ✓ | ✓ (for members) | – | – | ✓ | ✓ |
| See own shipments and price breakdown | ✓ | ✓ (members) | – | – | ✓ | ✓ |
| See other shippers' names or phone numbers | ✗ | ✗ | Only on trips they accepted | ✗ | ✗ | ✓ |
| Register / edit own vehicle | – | – | ✓ | – | – | ✓ |
| See proposed trips for own vehicle | – | – | ✓ | – | – | ✓ |
| Accept / reject a trip | – | – | ✓ (own vehicle only) | – | – | ✗ (never on their behalf) |
| See aggregated demand at a mandi | – | ✓ | ✓ | ✓ | ✓ | ✓ |
| Run optimizer / re-plan | System only | System only | – | – | – | ✓ |

Key rule: nobody can accept a trip for a transporter, including admins and the voice agent.

## 3. Row-level security (database)

- `shipments`: a user reads/writes only rows where `shipper_id` = their id (FPO: rows of its members).
- `vehicles`: owner only.
- `trips` / `trip_stops`: the vehicle owner, and shippers whose shipment is on the trip (they see stops and ETA, not other shippers' identities).
- `price_shares`: a shipper sees their own row in full, plus the trip total and the method; other shippers' rows are shown without names.
- `mandi_demand`: aggregated only, no individual shipments.
- Implement with PostgreSQL row-level security policies keyed on the session's user id and role.

## 4. Voice agent and LLM rules

- The LLM can only call the tools in `backend/agent/tools.py`; it has no direct database access.
- `create_shipment`, `accept_trip`, `modify_shipment`, `cancel_shipment` require a read-back and a clear spoken yes (`CONFIRM_REQUIRED`).
- Low recognition confidence → ask again; never act on an ambiguous command.
- The agent never invents prices, routes or vehicles; all numbers come from backend responses.
- Do not send phone numbers or names to the LLM unless needed for the current step.
- Store voice recordings only with consent; delete after transcription by default.

## 5. Data protection

- Personal data: names, phone numbers, village, shipments. Keep the minimum.
- Phone numbers shown to the other party only after a trip is accepted.
- Secrets (database password, API keys) in environment variables / `.env`, never in git.
- Synthetic data is marked `is_synthetic`; never mix it with real field data in results.

## 6. Error handling

| Failure | What the user experiences | System response |
| --- | --- | --- |
| Optimizer finds no plan | "No shared trip right now; we'll try again" | Request stays open; retry on next planning run |
| Shipment cannot be served | Told it is unserved, with reason (capacity, deadline) | Listed in `unserved_ids` |
| Transporter rejects | Shippers told their trip is being re-planned | Today: vehicle excluded for the day, re-plan, new prices sent for confirmation. **Planned (V5, free rejection):** exclude only that trip / load pairing; no penalty; no price may go above the last confirmed one |
| Vehicle breakdown | Same as reject | `/vehicles/{id}/unavailable` |
| OSRM down | No visible change | Straight-line fallback, logged |
| LLM or speech service down | "Voice is unavailable, please use the buttons" | App screens keep working |
| Bad input (deadline before ready time, unknown location) | Clear message in Hindi/English | HTTP 400 with reason |
| SMS/OTP fails | Option to resend after 60 s | Rate-limited |

## 6b. Verification and anti-cheat (expanded scope, 16 Dec)

- Farmers verify with Farmer ID / PM-Kisan + village; merchants with GSTIN or mandi licence. **For the finale this is simulated** (`DemoVerifier`; IDs ending in 0 fail) and labelled "Demo verification". Never call a real government API without the team's decision and access.
- Farmer-rate quota: farmer-rate quintals ≤ land × yield (settings); above it → merchant rate.
- Anomaly flags (volume, many crops, many pickup villages, non-mandi drops) → admin review queue `GET /admin/flags`; merchant rate until reviewed. Flags are suggestions; a person decides.
- Verification numbers (Farmer ID, GSTIN) are personal data: never sent to an LLM, shown masked.

## 7. Edge cases to handle before the finale

- Shipment larger than every vehicle → unserved with reason.
- Same farmer books twice by mistake → warn about a duplicate for the same day, place and commodity.
- Price share higher than the solo-trip cost → capped at solo cost (done, T10).
- Livestock never on the same trip as food or goods; only on `allows_livestock` vehicles.
- Transporter accepts, then cancels late → re-plan and notify; track reliability later.
- Perishable produce near deadline → higher priority in the optimizer.
- Empty day (no requests) → friendly empty state, not an error.
- Slow network → small payloads; voice answers short.
