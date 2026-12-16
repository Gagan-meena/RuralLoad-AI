# PLAN – simple booking app (reset 16 Dec 2026)

The optimizer version is kept in git (tag `v1-optimizer`, commit `f5f1654`) for the pitch numbers.
From here the app is a plain rural "book a vehicle" app (like Uber for loads).

## 0. New plan (from the user's reset, 16 Dec)

- **Roles:** farmer, rider. One user can have both. A farmer who owns a vehicle can post "my vehicle is going
  empty" (a ride offer).
- **Load request (farmer):** pickup, drop, crop/goods, quantity_qtl, ready time → price →
  status open → accepted → started → delivered | cancelled.
- **Ride offer (rider or farmer with a vehicle):** from, to, depart time, free_qtl → shows loads along the way.
- **Real-time:** a rider accepts an open load, first come first served. No daily batch planning in the app.
- **Pricing (S2 rule, 16 Dec):** price = pickup → drop km on the smallest vehicle type that fits (fuel + driver time +
  wear, settings.json) × (1 + margin by role); no empty drive from a vehicle's home; minimum fare ₹200 always (top-up to
  the driver). `backend/app/simple_pricing.py`. The optimizer's solo pricing (`pricing.solo_quote`, `app/quote.py`) stays as library code.
- **Corridor filter:** detour A → pickup → drop → B minus A → B ≤ 15 km (same rule as `optimizer/driver.py`).
- **Hidden from the app (code not deleted):** day picker, Plan day, comparison table, `/transporter`, D1/D2/D3 tabs,
  FPO lots, multi-drop.
- **Database:** SQLite `data/app.db` (SQLModel, `backend/db/`), created on startup; data survives restarts and `--reload`.

## Steps

| Step | What | Time | Status |
| --- | --- | --- | --- |
| S1 | Save old version, what's broken, DB with roles + demo users | 20 min | done 16 Dec (tag `v1-optimizer` created in S2) |
| S2 | Simple pricing + `/v2` API on SQLite + plain page `/v2` | 20 min | done 16 Dec |
| S3 | Login screen + farmer screens (`/v2`, `/v2/farmer`, `/new`, `/load/[id]`) | 20 min | done 16 Dec |
| S4 | Rider screens (find loads, I'm going to ___, my trip) – `/v2/rider` | 20 min | done 16 Dec |
| S5 | Tracking, rating, speaker button (+ mic) | 20 min | done 16 Dec (rating was done in S3/S4) |
| S6 | `/v2` is the front door (old pages redirect), reset demo button, "मेरी गाड़ी खाली जा रही है" for farmers with a vehicle | 20 min | done 16 Dec |
| S7a | AI: mandi arrivals forecast card (trained model on real CEDA data + synthetic recent weeks) | 15 min | done 16 Dec |
| S7b | AI: optimizer suggests which loads to take together on a ride (OR-Tools) | | suggested |
| S7 | DEMO.md for the new flow (3-min script + backup plan) | | suggested |
| S8 | No-internet plan: cached tiles, typed fallback first, tracking speed switch | | suggested |

Farmer flow: माल भेजें → price → waiting for driver → driver found (name, phone) → on the way → delivered → rate driver.
Rider flow: लोड खोजें (map + list) → accept; or "मैं ___ जा रहा हूँ" → loads along the way.
