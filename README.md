# AuthentiTrace

Checks whether uploaded media (image, video, audio) is likely authentic, and records each verdict in a hash-chained ledger so later edits are detectable.

**Status:** prototype. Detection is rule-based (no trained model yet) and scores are not calibrated. Do not use the verdict as proof. See the plan below.

## How it works
1. `POST /api/v1/upload/` saves the file and computes its SHA-256.
2. Five signal plugins score the file: Content, Reality, Behavioral, Network, Integrity.
3. A scoring engine combines them into a trust score, a risk category and an action (`APPROVE`, `FLAG`, `RESTRICT`, or `MANUAL_REVIEW` when no signal has evidence).
4. The result is appended to a SQLite ledger. Each row's hash covers the previous row.
5. `GET /api/v1/reports/{id}` returns a report. `GET /api/v1/dashboard/audit` re-walks the chain.

## Run it
Backend (Python):
```bash
cd authenti_trace/backend
python -m pip install -r requirements-dev.txt
python -m pytest -q
python -m uvicorn app.main:app --reload --port 8000
```
Frontend (Node):
```bash
cd authenti_trace/frontend
npm install
npm run dev
```
Both on Windows: `authenti_trace/s.ps1`.

## Configuration
| Variable | Used by | Default |
|---|---|---|
| `DATABASE_URL` | backend | `sqlite+aiosqlite:///<backend>/authentitrace.db` |
| `STORAGE_DIR` | backend | `<backend>/storage` |
| `CORS_ALLOW_ORIGINS` | backend | `http://localhost:3000,http://127.0.0.1:3000` |
| `NEXT_PUBLIC_API_URL` | frontend | `http://127.0.0.1:8000` in dev; relative paths in production if unset |

## Layout
- `authenti_trace/backend/app` — API, services, signal plugins, ledger.
- `authenti_trace/frontend/src` — Next.js pages and API helper.
- `authenti_trace/docs/plan` — master plan, phases 0-6, status.
- `authenti_trace/docs/archive` — old documents. They describe a stack that is not built.
- `authenti_trace/CLAUDE.md` — goals, targets and working rules.

## Roadmap
See `authenti_trace/docs/plan/00-MASTER-PLAN.md` and `authenti_trace/docs/plan/STATUS.md`.
