# Frontend (to build)

Next.js + Leaflet app with three screens, all reading the FastAPI backend at `http://localhost:8000`.

```bash
npx create-next-app@latest . --ts --app --eslint --no-tailwind
npm install leaflet react-leaflet
```

Screens:

1. **Farmer / FPO**: create a shipment, see the shared trip and the price breakdown (`price_shares`), confirm.
2. **Transporter**: see proposed trips with stops, earnings and return load; accept or reject (`/trips/{id}/accept`).
3. **Map dashboard**: `GET /locations` + `POST /plans/{day}`; draw each trip's stops in order, empty legs dashed.

## Run (from `frontend/`)

```bash
npm install
cp .env.example .env.local   # NEXT_PUBLIC_API_URL=http://localhost:8000
npm run dev                  # http://localhost:3000
```

Start the backend first from the repo root: `uv run uvicorn app.main:app --app-dir backend --reload`.
Map tiles: © OpenStreetMap contributors.
