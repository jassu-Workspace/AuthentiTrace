# AuthentiTrace

Checks whether uploaded media (image, video, audio) is likely authentic, and records each verdict in a hash-chained ledger so later edits are detectable.

**Status:** prototype. Verdicts are rule-based and not calibrated. In the first benchmark the app approved every fake image, so do not use a verdict as proof. Trained models are included for research only; they do not affect verdicts.

## How it works
1. `POST /api/v1/jobs/` saves the file, computes its SHA-256 and returns `202` with a job id. Poll `GET /api/v1/jobs/{id}`; when `done` it carries the report id. The web app uses this path. (`POST /api/v1/upload/` is the older blocking version.)
2. Five signal plugins score the file in worker threads, each with a timeout: Content, Reality, Behavioral, Network, Integrity.
3. A scoring engine combines them into a trust score, a risk category and an action (`APPROVE`, `FLAG`, `RESTRICT`, or `MANUAL_REVIEW` when no signal has evidence).
4. The result is appended to a ledger table (SQLite by default). Each row has a sequence number, and its hash covers the previous row, its time and the pipeline versions. Every new head is also written to an anchor file.
5. `GET /api/v1/reports/{id}` returns a report. `GET /api/v1/dashboard/audit` re-walks the chain and compares it with the anchor file, so edited, missing or truncated rows are reported.

## Machine learning research
The project trains a 293-million-parameter Vision Transformer (ViT-L/32) to separate real images from altered or generated ones.

| Test (ROC-AUC, 0.5 is a coin flip) | V1 | V3 |
|---|---:|---:|
| Familiar image sources | 0.965 | 0.995 |
| Unseen splicing source (Columbia) | 0.46 | 0.69 |
| Unseen copy-move source (COVERAGE) | 0.50 | 0.51 |

Main finding: near-perfect scores on familiar data did not carry over to unseen data. Source-separated tests exposed this before release.

- [Models: method, results and limits](models/README.md)
- [Training notebooks](notebooks/README.md)
- [Full benchmark](authenti_trace/docs/plan/baseline.md)

## Run it
Backend (Python 3.12). The virtual environment works on Linux and macOS with [uv](https://docs.astral.sh/uv/):
```bash
cd authenti_trace/backend
uv venv -p 3.12 .venv && source .venv/bin/activate
uv pip install -r requirements-dev.txt
python -m pytest -q   # use --basetemp=.pytest_tmp if Windows temp cleanup fails
python -m uvicorn app.main:app --reload --port 8000
```
Frontend (Node):
```bash
cd authenti_trace/frontend
npm ci
npm run dev
```
Both at once, on Windows only: `authenti_trace/s.ps1` (flags: `-BackendOnly`, `-FrontendOnly`, `-NoBrowser`, `-BackendPort`, `-BrokerUrl`).

## Configuration
The most used settings. `authenti_trace/.env.example` lists all of them.

| Variable | Used by | Default |
|---|---|---|
| `DATABASE_URL` | backend | `sqlite+aiosqlite:///<backend>/authentitrace.db` |
| `STORAGE_DIR` | backend | `<backend>/storage` |
| `CORS_ALLOW_ORIGINS` | backend | `http://localhost:3000,http://127.0.0.1:3000` |
| `LEDGER_ANCHOR_PATH` | backend | `<backend>/ledger_anchor.jsonl` (empty disables). Delete it together with the database. |
| `MEDIA_RETENTION_DAYS` | backend | `0` (keep forever). Set `30` or your policy in production. |
| `SIGNAL_TIMEOUT_SECONDS` | backend | `60` |
| `JOB_MAX_ATTEMPTS` | backend | `2` |
| `API_KEYS` | backend | unset, which turns authentication off. Set it, plus `REQUIRE_API_KEYS=true`, in production. |
| `CELERY_BROKER_URL` | backend | unset: jobs run inside the API process |
| `BACKEND_URL`, `BACKEND_API_KEY` | frontend server | `http://127.0.0.1:8000` and no key. Used by the `/api` proxy. |
| `NEXT_PUBLIC_API_URL` | frontend | `http://127.0.0.1:8000` in dev; relative paths through the `/api` proxy in production if unset. Leave it unset when the backend has keys. |

## Database
Schema changes are Alembic migrations in `backend/alembic/versions`. The API applies them at startup. Manual: `cd backend && python -m alembic upgrade head`. Old databases are upgraded in place (old rows keep their original hashes, `hash_version` 1).

Re-score stored media under the current pipeline version (appends new rows, never edits old ones): `python -m app.services.rescore`.

## Layout
- `models` — model card, settings and test reports. Weights are not in git.
- `notebooks` — Kaggle training notebooks.
- `authenti_trace/backend/app` — API, services, signal plugins, ledger.
- `authenti_trace/frontend/src` — Next.js pages and API helper.
- `authenti_trace/docs/plan` — master plan, phases 0-6, status.
- `authenti_trace/docs/HANDOFF.md` — what is built, and what still needs the owner.
- `authenti_trace/docs/runbooks` — deploy, restore, monthly refresh, missed fake.
- `authenti_trace/docs/archive` — old documents. They describe a stack that is not built.
- `authenti_trace/CLAUDE.md` — goals, targets and working rules.

## Roadmap
See `authenti_trace/docs/plan/00-MASTER-PLAN.md` and `authenti_trace/docs/plan/STATUS.md`.
