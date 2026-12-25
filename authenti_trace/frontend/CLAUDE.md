# CLAUDE.md — frontend

Read `../CLAUDE.md` first. This file covers `frontend/` only.

## Stack
Next.js 16.1.6 (App Router, `next dev --webpack`, `output: "standalone"`, `skipTrailingSlashRedirect`), React 19.2.3, TypeScript 5. Plain CSS in `src/app/globals.css` (no Tailwind in this app).

## Layout
- `src/app/page.tsx` landing; `upload/` (job upload with status polling); `report/[id]/` (plain-language result); `review/` (queue and decisions); `verify/` (chain proof by record id or file hash); `dashboard/` (counts, ledger audit, backlog, drift, latest accuracy).
- `src/app/api/[...path]/route.ts` — server proxy to the backend. Adds `BACKEND_API_KEY`, forwards the path exactly (the backend's routes end in `/`), allows only `/api/v1/`. Used when `NEXT_PUBLIC_API_URL` is empty (production).
- `src/lib/api.ts` (`apiRequest`, `ApiError`, safe messages), `types.ts` (response shapes, `signalsOf`), `explain.ts` (plain-language wording).
- `src/components/SiteHeader.tsx`.

## Rules
- All backend calls go through `apiRequest` / `apiUrl`. No hard-coded hosts, no keys in client code, no `NEXT_PUBLIC_` secrets.
- Types match `backend/app/schemas/verification.py`. Telemetry keys starting with `_` are not signals: use `signalsOf`, `decisionOf`, `reviewOf`.
- Every page needs loading, error, empty and "cannot tell" (MANUAL_REVIEW / UNKNOWN) states. Never show raw server text; use the mapped messages.
- Scores are shown as "raw score (uncalibrated)" unless `_decision.calibrated` is true.
- Accessibility: labels on inputs, `role="alert"` for errors, `role="status"` for progress, keyboard-reachable controls, visible focus.
- Run `npm run lint`, `npx tsc --noEmit` and `npm run build` before saying a change is done. `next build` fails with EBUSY if a standalone server from `.next/standalone` is still running.

## Known limits
- There are no frontend tests. Lint, tsc and the build are the only checks.
- `src/app/page.tsx` makes claims the product cannot support ("guarantee the authenticity", "court-admissible", PRNU and illuminant checks that do not exist). Do not copy them; rewrite them.
- `Dockerfile` copies `public/`, which does not exist, so the image build fails at that step.
- No user login: the proxy gives every visitor the proxy key's rights. Put the app behind SSO or basic auth (`docs/plan/security-review.md`).
- Platform body limits (about 4.5 MB on Vercel functions) apply to uploads through the proxy.
- No formal accessibility audit has been done.
