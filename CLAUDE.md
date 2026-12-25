# CLAUDE.md: AuthentiTrace (repo root)

AuthentiTrace checks whether an uploaded image, video or audio file is likely authentic, then records each verdict in a hash-chained ledger. It is a prototype: verdicts are rule-based and scores are uncalibrated. The first benchmark (2026-12-25) approved every fake; see `authenti_trace/docs/plan/baseline.md`.

The full brief (goals, score targets, rules, hazards) is imported here:

@authenti_trace/CLAUDE.md

## Where things are
| Path | What |
|---|---|
| `authenti_trace/backend/` | FastAPI API, signal plugins, ledger, Celery worker. Rules: `authenti_trace/backend/CLAUDE.md` |
| `authenti_trace/frontend/` | Next.js 16 web app. Rules: `authenti_trace/frontend/CLAUDE.md` |
| `authenti_trace/docs/` | Plan, spec, runbooks, handoff. `docs/archive/` is out of date on purpose |
| `docs/GOAL.md`, `docs/STATUS.md` | Local session notes. Git ignores them through `.git/info/exclude` |
| `.github/workflows/ci.yml` | Backend tests and lint, frontend lint, typecheck and build |

Paths written as `docs/...` inside `authenti_trace/CLAUDE.md` mean `authenti_trace/docs/...`.

## Which status file to update
- `authenti_trace/docs/plan/STATUS.md` is the shared record. It is in git. Findings and proof go here.
- `docs/STATUS.md` is the short local summary. Update it at the end of each session, and keep it under 60 lines.
