# DESIGN – Frontend spec for RuralLoad AI

How the interface should look, behave and function. Last updated: 16 Dec 2026 (new screens §4.5–4.8 from `SCOPE_V2.md`).

## 1. Principles

- **Built for low digital literacy:** big buttons, icons with words, one main action per screen.
- **Hindi first,** English toggle. Numbers in Indian format (₹1,250; quintals).
- **Voice everywhere:** a microphone button on every farmer screen.
- **Show the why:** every price has a "How was this calculated?" breakdown.
- **Mobile first** (most users on Android phones); the map dashboard also works on a laptop for the demo.

## 2. Stack

Next.js (App Router, TypeScript) + react-leaflet. Calls the FastAPI backend at `http://localhost:8000` (set via `NEXT_PUBLIC_API_URL`).

## 3. Visual style

- Colours: deep green `#1F4D3A` (primary), mustard `#E3A72F` (accent, highlights and return loads), light tint `#EEF3EF` (cards), white background.
- Fonts: system sans-serif; Devanagari-friendly (e.g. Noto Sans / Noto Sans Devanagari).
- Status colours: proposed = mustard, accepted = green, rejected/cancelled = grey, unserved = red outline.
- Map: loaded legs solid green, empty legs dashed grey, return-load legs mustard.

## 4. Screens

### 4.1 Farmer / FPO – "Send my produce"

1. **Home:** big mic button "बोलकर बुक करें" (Book by voice) + "New shipment" button + list of my shipments with status.
2. **New shipment form:** village (pre-filled), mandi (dropdown), commodity (icons), quantity in quintals (stepper), ready time, latest delivery time, perishable toggle.
3. **Trip offer:** vehicle type, pickup time, drop ETA, **my price** large, "solo trip would cost ₹X", button "How was this calculated?" opening: my quantity, my distance, total trip cost, method, my share.
4. **Confirm:** read-back + "Yes, book" / "No". Nothing books without this.
5. **Status:** proposed → accepted by transporter → picked up → delivered. Re-plan banner if changed, with new price to confirm.

### 4.2 Transporter – "My trips"

1. **Proposed trips:** cards with route (villages in order), total km, empty km, load (quintals / capacity), earnings (₹), return load badge.
2. **Trip detail:** stop list with ETAs + small map.
3. **Accept / Reject:** two big buttons. Reject asks for a reason (optional).
4. **My vehicle:** capacity, home village, availability hours, commodities allowed; "Unavailable today" switch (triggers re-plan).

### 4.3 Mandi / dashboard – "Today in the cluster" (main demo screen)

- Left: Leaflet map with villages, mandis, vehicle homes, and each trip drawn in stop order.
- Right: day picker, method switch (Solo / FCFS / Optimized), "Plan day" button, metric cards: cost per quintal, utilization, empty-km share, served / requests, vehicles used.
- Bottom: comparison table from `GET /compare/{day}`.
- Demo buttons: "Vehicle breaks down" (pick a vehicle) → re-plan animation.
- Banner: "Synthetic data – pilot scenario".

Built (T23): `/transporter` – vehicle picker (demo, no login), trip cards with earnings / km / empty km / max load / return badge, Stops and map, Accept / Reject with optional reason.

### 4.4 Voice assistant panel

- Mic button → listening state → transcript shown → assistant reply shown and spoken.
- Confirmation step always shows the details card with Yes / No buttons as a fallback to voice.
- Error state: "Voice not available, use the buttons."
- Browser Web Speech API in hi-IN (Chrome); typing fallback; nothing books without read-back + "हाँ" / Yes tap.

### 4.5 Role picker (demo login)

Driver / Farmer / Merchant big tiles → pick a seeded user. "Demo" badge.

### 4.6 Driver – three tabs

- **D1 "कहीं जा रहा हूँ · Going somewhere":** destination (map or search) + free capacity → suggested loads on the map with the route line and earnings; accept / reject each.
- **D2 "लोड ढूँढें · Find loads":** list + map, sorted by earnings per km.
- **D3 "जगह खाली है · I have space":** current load + route → like D1 with remaining capacity.
- "Farm jobs" tab (if V8 is built): nearby jutai / buai / katai jobs for owners with the implement.

### 4.7 Farmer / merchant – "Send goods" (replaces 4.1 form)

Pickup, **one or many destinations** (S1), crop / goods / livestock (heads + animal), quantity or heads, deadline → matched trip, route on map, price card with "How was this calculated?" (fuel, driver time, wear, margin, share %, solo price, saving) → confirm. Merchant sees the merchant rate. "Demo verification" badge on profile. "Farm work" tab for jutai / buai / katai.

### 4.8 My trips + ratings, traffic toggle

- Status, ETA; after delivery rate the other side (1–5 stars + comment).
- Map toggle "Traffic: demo – 8 am / 2 pm" shows the same route with different ETAs; label says demo.
- Every screen: "Demo data" label while synthetic data is in use; real inputs labelled with their source ("Real (PMGSY / VAHAN / CEDA / Delhivery)").
- Map markers by location type: mandi, village, collection centre / warehouse / cold storage (local market), veterinary hospital (livestock).

## 5. Behaviour

- Loading: skeleton cards; optimizer runs can take up to ~10 s, show "Finding shared trips…".
- Empty states with a clear next action.
- Errors from the API shown in plain words (see SECURITY.md §6).
- All money rounded to whole rupees; distances to 0.1 km.

## 6. API used by each screen

| Screen | Endpoints |
| --- | --- |
| Farmer | `POST /shipments`, `GET /plans/{day}`, `POST /shipments/{id}/cancel` |
| Transporter | `GET /plans/{day}`, `POST /trips/{id}/accept`, `POST /trips/{id}/reject`, `POST /vehicles/{id}/unavailable` |
| Dashboard | `GET /locations`, `GET /vehicles`, `POST /plans/{day}`, `GET /compare/{day}` |
| Voice | `POST /agent/message` → `backend/agent/tools.py` |
| Driver D1/D3, D2 | `POST /driver/route-loads`, `GET /driver/nearby-loads` |
| Driver loads map (N2) | `GET /requests/open?day&bbox&vehicle_id` (public fields only), `POST /driver/offers` + `/trips/{id}/accept`, `POST /loads/{id}/reject` |
| Farmer after Confirm (N2) | `GET /orders/{id}/status?user_id` every 3 s, `POST /orders/{id}/cancel` |
| Ratings, flags | `POST /ratings`, `GET /admin/flags` (to build, V5) |
