# RuralLoad AI

Intelligent rural freight matching and dynamic optimization. Tech4Bharat (GAVS 2026), problem 5.3:
*rural freight moves half-empty, late and at high cost.*

Nearby farmers', FPOs' and input dealers' loads are pooled into shared trips, routed with OR-Tools,
priced with a visible breakdown, and offered to transporters, who accept or reject. Empty return legs
are filled with input-dealer loads.

> The app runs on data pack v2.1 (`data/pack/`): **real** PMGSY locations (Muhana Mandi at the team-confirmed point)
> and reference values with sources (`reference/settings.json`); users, vehicles and bookings are **synthetic** (demo data).
> The older generator scenario (`data/generated/`) is no longer used by the API.

## Quick start (uv, no Docker needed)

Install uv once: <https://docs.astral.sh/uv/getting-started/installation/>. Then, from the repo root:

```bash
uv sync                                                    # creates .venv with Python 3.12 + all packages from uv.lock
uv run uvicorn app.main:app --app-dir backend --reload     # http://localhost:8000/docs
```

Add a package later with `uv add <name>` (dev-only: `uv add --dev <name>`); commit `pyproject.toml` and `uv.lock`.

Try it in the browser at `http://localhost:8000/docs`:

1. `POST /plans/2026-12-01` – optimise one day; returns trips, stops, price shares, metrics
2. `POST /trips/{trip_id}/accept` – transporter accepts a proposed trip
3. `POST /vehicles/{vehicle_id}/unavailable?day=2026-12-01` – breakdown; only affected trips are re-planned
4. `GET /compare/2026-12-01` – solo vs FCFS vs OR-Tools on the same day

Tests: `uv run pytest -q`

Comparison over several days: `uv run python eval/compare.py --days 5` → `eval/results.csv`

## What is in the repo

| Path | What it does | State |
| --- | --- | --- |
| `data/generator/generate.py` | Synthetic RuralFreight-India scenario: 50 villages, 3 mandis, 40 vehicles, ~30 requests/day + return loads, 30 days | Working |
| `backend/optimizer/pdptw.py` | OR-Tools pickup-and-delivery with capacity, time windows, commodity compatibility, penalties for unserved | Working |
| `backend/optimizer/core.py` | Instance building, route metrics, cost sharing (distance-weighted, marginal, equal) with solo-trip comparison | Working |
| `backend/optimizer/baselines.py` | Solo booking and FCFS baselines | Working |
| `backend/optimizer/distances.py` | OSRM table service if `OSRM_URL` is set, else straight-line × 1.3 | Working (fallback) |
| `backend/app/main.py` | FastAPI: shipments, vehicles, plans, accept/reject, cancel, re-plan, compare | Working, in-memory |
| `backend/db/schema.sql` | PostGIS schema | Ready, not yet wired to the API |
| `backend/agent/tools.py` | LLM tool definitions + confirmation gate | Ready for an LLM provider |
| `backend/qubo/assignment.py` | Simulated-annealing assignment experiment | Stub, small instances only |
| `backend/ml/forecast_baseline.py` | Moving-average forecast backtest on AGMARKNET/CEDA arrivals | Needs `data/raw/arrivals.csv` |
| `eval/compare.py` | Multi-day solo vs FCFS vs OR-Tools table | Working |
| `frontend/` | Next.js + Leaflet app | To build |

## Database (optional for now)

```bash
docker compose up -d db        # PostGIS on localhost:5432, schema loaded on first start
```

## OSRM (real road distances)

```bash
mkdir -p data/raw/osm && cd data/raw/osm
# download the Northern Zone (or Rajasthan) extract from Geofabrik's India page, rename to rajasthan-latest.osm.pbf
docker run -t -v "$PWD:/data" ghcr.io/project-osrm/osrm-backend osrm-extract -p /opt/car.lua /data/rajasthan-latest.osm.pbf
docker run -t -v "$PWD:/data" ghcr.io/project-osrm/osrm-backend osrm-partition /data/rajasthan-latest.osrm
docker run -t -v "$PWD:/data" ghcr.io/project-osrm/osrm-backend osrm-customize /data/rajasthan-latest.osrm
cd ../../.. && docker compose --profile osrm up -d osrm
export OSRM_URL=http://localhost:5000
```

## Rules the code keeps

- Every shipper sees how their price was set (`price_shares` breakdown, including their solo-trip cost).
- Trips are `proposed` until the transporter accepts; nobody is assigned automatically.
- Booking and cancellation through the voice agent need an explicit confirmation (`CONFIRM_REQUIRED`).
- Synthetic rows carry `is_synthetic: true`; savings are measured, not claimed.

## Known gaps

- Distance-weighted sharing can charge a few shippers more than a solo trip (3 cases over 3 test days). Next fix: cap each share at the solo cost and spread the difference.
- State is in memory; restart clears plans.
- Re-planning keeps accepted shipments on their vehicle but may reorder stops.
