# RuralLoad AI – data pack (v2, more real data)

Put this folder in the repo as `data/pack/`. Regenerate: `python data/pack/generate_pack.py --seed 42 --month 12`.

## Real data included

| Folder | What | Source | Used for |
| --- | --- | --- | --- |
| `real/arrivals.csv`, `real/ceda/` | Monthly arrivals (tonnes), Jaipur district, 6 crops, Dec 2014 – Oct 2025 | CEDA Agri-Market Data (Agmarknet) | Demand forecast; crop mix per month |
| `real/pmgsy/jaipur_rural_facilities.csv` | 2,631 geotagged rural facilities in Jaipur district: 19 notified mandis, 250 collection centres / pack houses, 12 warehouses, 1 cold storage, 503 panchayat HQs, 207 veterinary hospitals, fuel stations, banks… | PMGSY rural facilities (github.com/pratapvardhan/rural-facilities-pmgsy) | Real villages, mandis, local markets, vet hospitals on the map |
| `real/vahan/` | Monthly new registrations 2020–2026 of goods carriers, tractors, tractor-trolleys, goods three-wheelers, animal ambulances for Jaipur-area transport offices (Jaipur RJ14/RJ59/RJ141, Chomu RJ41, Dudu RJ47, Shahpura RJ52, Kotputli RJ32) | VAHAN via github.com/Vonter/india-vehicle-stats | Fleet mix (rural: ~50% tractors) |
| `real/delhivery/` | 1,052 Rajasthan-internal truck trip segments with actual vs OSRM time/distance; factors by distance and start hour from 25,992 trips | Delhivery case-study dataset (github.com/iamjaspreetsingh/DelhiveryCaseStudy) | Travel-time correction: real trips take ~1.8–2.3× OSRM time |
| `reference/settings.json` | Diesel price, vehicle specs, yields, farm-work rates, travel-time factors, fleet mix, each with `source`; others marked `assumption: true` | Web sources, listed per value | Pricing, quotas, ETAs |

## Synthetic data (every row `is_synthetic = 1`), now built on the real data above

| File | Rows | Notes |
| --- | --- | --- |
| `synthetic/locations.csv` | 237 | **Real** PMGSY coordinates and names (Muhana Mandi + 13 notified mandis, 148 collection centres / warehouses / cold storage, 60 villages = panchayat HQs in Sambhar, Dudu, Phagi, Sanganer, Amber, Jhotwara blocks, 15 vet hospitals). `is_synthetic = 0` here. |
| `synthetic/users.csv` | 119 | Farmers, FPOs, merchants, input dealers, drivers with demo IDs |
| `synthetic/vehicles.csv` | 40 | Fleet mix from VAHAN (≈ half tractor-trolleys) |
| `synthetic/shipments.csv` | ~1,030 | Crop mix from real December arrivals; ~20% go to local markets / collection centres (NSS finding), 12% multi-mandi |
| `synthetic/driver_route_intents.csv` | 30 | D1 / D3 demo cases |
| `synthetic/farm_jobs.csv` | 120 | Jutai / buai / katai with real per-acre rate ranges |
| `synthetic/trip_history.csv` | 4,000 | Travel times = OSRM-style estimate × **real Delhivery hour factors** |
| `synthetic/load_offers_history.csv` | 5,000 | Accept / reject history for load ranking |
| `synthetic/ratings.csv` | ~7,200 | Both directions |
| `synthetic/booking_history.csv` | ~1,200 | 4 fake "farmers" (really merchants) labelled for fraud detection |
| `synthetic/voice_test_phrases.csv` | 20 | Hindi / English test phrases |

## Caveats to say out loud

- PMGSY mandi points are labelled only "Mandi" with block and habitation; check names on OpenStreetMap before the demo.
- VAHAN counts are **new registrations**, not vehicles in use.
- Delhivery trips are hub-to-hub parcel trucks; their time may include waiting at hubs, so the factor is an upper bound for village trips.
- Trips, users, bookings and ratings are still simulated; validate prices and loads with a few farmer and driver calls.

## Still not available online (collect yourselves)

- Village-level rural trip prices and loads (phone 5 farmers + 3 drivers).
- Real Hindi voice recordings.
- Mandi-wise (not district) daily arrivals: use the Agmarknet portal / CEDA scraper per market when needed.
