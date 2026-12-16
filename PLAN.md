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
- **Library code kept:** pricing (solo price on the cheapest vehicle + breakdown; `optimizer/pricing.py::solo_quote`,
  `app/quote.py`) and the corridor filter (`optimizer/driver.py`).
- **Hidden from the app (code not deleted):** day picker, Plan day, comparison table, `/transporter`, D1/D2/D3 tabs,
  FPO lots, multi-drop.
- **Database:** SQLite `data/app.db` (SQLModel, `backend/db/`), created on startup; data survives restarts and `--reload`.

## Steps

| Step | What | Time | Status |
| --- | --- | --- | --- |
| S1 | Save old version, what's broken, DB with roles + demo users | 20 min | done 16 Dec (tag: user runs it) |
| S2 | Simple backend: post load, post ride, accept, start, deliver, cancel | 20 min | |
| S3 | Login screen + farmer screens | 20 min | |
| S4 | Rider screens (find loads, I'm going to ___, my trip) | 20 min | |
| S5 | Tracking, rating, speaker button | 20 min | |

Farmer flow: माल भेजें → price → waiting for driver → driver found (name, phone) → on the way → delivered → rate driver.
Rider flow: लोड खोजें (map + list) → accept; or "मैं ___ जा रहा हूँ" → loads along the way.
