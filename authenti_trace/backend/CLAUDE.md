# CLAUDE.md — backend

Read `../CLAUDE.md` first. This file covers `backend/` only.

## Layout
- `app/main.py` — app, CORS, lifespan (check auth config, run Alembic migrations, purge old media, recover jobs). Every router except `/health` has the API-key check and the general rate limit.
- `app/api/v1/endpoints/` — `jobs.py` (POST 202 + GET status), `upload.py` (older blocking call), `reports.py` (report, `/proof`, `/by-hash`), `reviews.py` (pending list, decisions), `dashboard.py` (metrics, audit, quality), `ops.py` (`/health` public, `/ops/metrics`).
- `app/services/` — `media_service.py` (save, hash, type and size checks, retention), `verification_service.py` (`analyze_media` = signals + score, `process_verification` = + ledger), `scoring_engine.py` (abstain rules), `calibration.py`, `ledger_service.py` (chain, anchor, audit, proof, reviews), `job_runner.py`, `object_store.py` (local, S3), `rescore.py`, `drift.py` + `drift_check.py`, `backup.py`.
- `app/signals/` — `base.py` (ISignalPlugin), `heuristic_signals.py`, `integrity.py`, `provenance.py` (C2PA), `registry.py`, `onnx_detector.py`.
- `app/security.py` (API keys, rate limits), `app/metrics.py`, `app/celery_app.py`, `app/database/` (engine, `migrate.py`), `alembic/` (migrations).
- `eval/` — evaluation harness (see `eval/README.md`). `scripts/load_test.py`. `registry/` — threat lists (empty on purpose).
- `tests/` — one file per area; run all with `python -m pytest -q --basetemp=.pytest_tmp`.

## Data flow
upload -> `save_upload_and_hash` (type, size, pixel checks) -> job row -> `run_job` (in-process or Celery) -> `analyze_media` (signals in threads, timeout) -> `calculate_trust_score` (abstain or verdict) -> `commit_verification` (hash chain + anchor) -> report.

## Rules for this folder
- Signals are stateless plugins behind `ISignalPlugin`. A check with no evidence returns `confidence=0`. It must never add positive evidence. `ContentSignal`, `RealitySignal` and `BehavioralSignal` break this rule today (finding 1 in `../docs/plan/STATUS.md`).
- Only `commit_verification` and `commit_review` write ledger rows. Rows are append-only. Re-scoring and reviews add rows.
- Hashed fields come from `payload_for()` only. Changing them needs a new `hash_version` and a verifier for old rows.
- Schema changes are Alembic migrations (`alembic/versions`). Do not call `create_all` in the app.
- Read ORM attributes into locals before the next `commit()`: sessions expire objects after commit (this caused a real bug).
- Error messages to clients are fixed strings. Log details on the server. Never store exception text in the ledger.
- Stored extension comes from the MIME map; the first bytes must match the declared type.
- New env settings go in `.env.example` and the root README table.
- Reviews are accepted only for actions in `REVIEWABLE_ACTIONS` (`MANUAL_REVIEW`, `FLAG`). Other rows return 422.
- `rescore.py` looks for media in `STORAGE_DIR` only, so it skips media kept in S3. Its rows also have no `_decision` key.
- Keys starting with `_` in `signal_telemetry` (`_decision`, `_review`) are not signals.

## Tests
- Needs `requirements-dev.txt` (and `ruff` for lint, installed separately). A test for each new branch. Use file-backed SQLite for concurrency tests (in-memory shares one connection).
- Real-process checks done by hand: Redis + two Celery workers, a keyed backend behind the frontend proxy (see `docs/plan/capacity.md`, `docs/plan/STATUS.md`).

## What needs the user (do not fake)
Labeled data, a trained model and its sidecar JSON, registry entries, calibrated limits. See `docs/HANDOFF.md`.
