# RULES – how we build RuralLoad AI

Rules for humans and AI coding assistants working in this repo. Read before changing code.

## Product rules (never break)

1. Every shipper sees how their price was set: any change to pricing must keep the `price_shares` breakdown (quantity, direct km, weight, trip cost, share, solo-trip cost).
2. Transporters choose: trips are created as `proposed`; only `POST /trips/{id}/accept` by the vehicle owner makes them `accepted`.
3. Booking, price acceptance and cancellation need explicit confirmation (UI button or spoken yes after read-back).
4. The LLM never computes routes, prices or availability. It only calls backend tools.
5. Synthetic data keeps `is_synthetic: true`; results slides say "synthetic".
6. Never claim savings or solver superiority that has not been measured.
7. No hard-coded prices, yields or vehicle specs: read them from `data/pack/reference/settings.json`.
8. Simulated features (verification, traffic, synthetic-trained models) are labelled "demo" in UI and results.

## Code rules

- Python 3.12, managed with **uv**. Add packages with `uv add <pkg>`; never edit `uv.lock` by hand; never use pip in this repo.
- Run everything from the repo root: `uv run …`. Backend import root is `backend/` (`--app-dir backend`; pytest `pythonpath = ["backend"]`).
- Optimizer code lives in `backend/optimizer/`; API code in `backend/app/` must not contain optimization logic.
- Integer arithmetic inside OR-Tools callbacks (paise, minutes, quintals).
- Units in names: `_km`, `_min`, `_qtl`, `_rs`.
- Keep functions small and typed where practical; docstring at the top of each module saying what it does.
- Every new endpoint gets a test in `backend/tests/`. `uv run pytest -q` must pass before committing.
- No secrets in git; use `.env` (ignored).
- Frontend: TypeScript, functional components, API base from `NEXT_PUBLIC_API_URL`.

## Workflow

1. Pick the top open ticket in `TASKS.md`.
2. Build it, with a test.
3. Run `uv run pytest -q` (and `uv run python eval/compare.py --days 3` if the optimizer changed).
4. Tick the ticket; add a line to `MEMORY.md` (what changed, any decision).
5. Commit with a clear message.

## When unsure

Check `PRD.md` for what to build, `ARCHITECTURE.md` for where it goes, `SECURITY.md` for who may do it, `DESIGN.md` for how it looks. If still unclear, ask rather than guess.
