# Plan status

Update after every finished task. Add proof (test output, build output, or diff) next to each completed item.

Current phase: Phase 0 done on branch `phase-0-stabilize` (not pushed). Waiting for user decisions before Phases 1 and 2.

| Phase | State | Branch | Proof / notes |
|---|---|---|---|
| 0 Stabilize | done | phase-0-stabilize | 24 backend tests pass; ruff F clean; `npm run lint` 0 errors (1 `<img>` warning); `npm run build` ok; upload smoke test ok |
| 1 Problem | drafted, awaiting approval | phase-1-spec | `docs/spec/problem-spec.md`. Niche is a provisional default. 1.1, 1.4, 1.5 still open |
| 2 Evaluation | tooling done, baseline blocked | phase-2-eval | `backend/eval/` (metrics, make_splits, run_eval) + 11 tests. Baseline needs user data: see `docs/plan/baseline.md` |
| 3 Architecture | not started | — | — |
| 4 Detection | not started | — | needs user: data, GPU |
| 5 Product | not started | — | — |
| 6 Operations | not started | — | — |

## Scores

| Area | Start | Now | Target |
|---|---|---|---|
| Problem | 82 | 82 | 95+ |
| Architecture | 60 | 60 | 90+ |
| Solution | 35 | 35 | 85+ |

## Open questions for the user
1. Niche and buyer?
2. Source of real and fake media?
3. GPU option?
4. Acceptable false-approval and false-alarm rates?

## Log
- Plan created. No code changed.
- Phase 0 executed. Closed audit findings 1, 5, 7, 9, 10, 12, 13, 14. Also closed the cleanup part of 2.
- 0.3: tracking stopped for media and `.db` files. Git history still contains old media; purging it needs the user's OK (filter-repo, force-push).
- 0.12: production without `NEXT_PUBLIC_API_URL` uses relative paths; documented in `frontend/VERCEL_DEPLOYMENT.md`. No code change.
- Added: scoring returns `UNKNOWN` / `MANUAL_REVIEW` when every signal has zero confidence.
- Not run: `securitymaxxing:diff`, a fresh-clone install test, Python 3.12 run (local Python is 3.14).
- Phase 1: spec drafted with a provisional niche (claim/listing photos). No numbers invented. Competitor research not done.
- Phase 2: harness built (`backend/eval/`). `analyze_media()` split from the ledger path; signals run in threads with a timeout. No baseline: no labeled data.
