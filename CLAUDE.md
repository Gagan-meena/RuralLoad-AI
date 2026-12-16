# RuralLoad AI – context for AI assistants

Before writing code, read these (all at the **repo root**; `docs/` is empty):

00. `PLAN.md` – **RESET 16 Dec: simple booking app (farmer + rider, SQLite); section 0 + steps S1–S5**
0. `HANDOFF.md` – where the last session stopped, how the user works, hard-won data facts
0b. `SCOPE_V2.md` – the expanded plan (driver/shipper modes, pricing, anti-cheat, data pack + its known problems, step prompts V1–V9)
1. `PRD.md` – what we are building and the non-negotiable rules
2. `ARCHITECTURE.md` – components, API, data model, optimizer
3. `RULES.md` – coding rules and workflow (uv only, tests, units)
4. `TASKS.md` – pick the top open ticket
5. `MEMORY.md` – decisions, current status, known issues
6. `SECURITY.md` and `DESIGN.md` – when touching auth, data access or UI

Commands (repo root): `uv sync` · `uv run uvicorn app.main:app --app-dir backend --reload` · `uv run pytest -q` · `uv run python eval/compare.py --days 3`
Frontend: `cd frontend && npm run dev` (http://localhost:3000, API from `NEXT_PUBLIC_API_URL`).

After finishing a ticket: tick it in TASKS.md and add a line to MEMORY.md.
