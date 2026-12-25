# Phase 7: Pilot Readiness Implementation Plan

> **For agentic workers:** use superpowers:executing-plans, inline. Do not dispatch subagents (project rule). Steps use checkbox (`- [ ]`) syntax.

Status: **DRAFT, waiting for the user's approval.** No source file has been changed.

**Goal:** Make the system safe enough for a private pilot in which a person checks every file.

**Architecture:** No new services or dependencies. Heuristic signals stop counting "found nothing wrong" as evidence, so only a trusted signature or a trained model can approve a file. Reviewers can decide on any verdict, and the original report shows that decision.

**Tech Stack:** Python 3.12, FastAPI, SQLAlchemy, pytest; Next.js, React, TypeScript.

**Spec:** open findings 1 to 5 and 7 in `docs/plan/STATUS.md`, and the "Hard targets" in `CLAUDE.md` section 3.

## Decision for the user

After Task 2, **almost every ordinary photo goes to human review** until a trained model is configured. Today they are approved.

- This is the rule already written in `CLAUDE.md`: "Weak evidence gives `UNSURE` and human review. Never default-approve."
- It reverses two tests marked "Crucial", which say a web photo with no metadata must get `APPROVE`. Their valid concern, not accusing normal photos, still holds: the result is "cannot tell", never `FLAG` or `RESTRICT`.
- Rejected option: keep approving photos that carry camera metadata. Anyone can write that metadata with a free tool.

## Trial results (scratch copies, 2026-12-25)

| Input | Today | After Task 2 |
|---|---|---|
| Blank white JPEG | `APPROVE` 82.76 | `FLAG` 65 |
| Computer-made image, no metadata | `APPROVE` 90.72 | `MANUAL_REVIEW` |
| Same image with a typed-in "Apple iPhone" tag | `APPROVE` 92.24 | `MANUAL_REVIEW` |
| Random flicker video, registries filled | `APPROVE` 92.91 | `MANUAL_REVIEW` |
| Image tagged "Stable Diffusion" | `MANUAL_REVIEW` | `MANUAL_REVIEW` |

- Task 2 breaks exactly 7 tests, all in `test_forensic_signals.py`. Each one asserts the old behavior.
- Pillow 13.0.0: 135 tests pass. One advisory remains (CVE-2026-137940), with no fixed version listed.
- Next.js 16.5.3 plus `npm audit fix`: 0 production vulnerabilities; build and tsc pass; lint gives 1 new error.
- `1742296` cherry-picks with no conflict. `.gitattributes` clears the 122 false changes.

## Global Constraints

- Branch `phase-7-pilot-readiness` from `main`. One local commit per task. No push and no pull request.
- Stage files by name.
- A signal with no evidence returns `score=50.0, confidence=0.0`.
- Ledger rows are append-only, and `payload_for()` does not change.
- Error messages to clients are fixed strings.
- Pin exact versions. Add no new dependency.

## Review Focus

1. Registries filled with real entries, then an ordinary image: must go to review. Today a registry miss counts as evidence. (Task 2)
2. A video with random flicker: must not pass as a "live pulse". (Task 2)
3. Old media re-scored under the new rules: the queue must say why each row needs a person. (Task 2)
4. Someone opens the original report after a reviewer rejected it: must see the rejection, not only "Likely authentic". (Task 3)
5. A review of a review row: must be refused. (Task 3)

---

### Task 1: Clean base and ledger retry

**Files:** Create `.gitattributes`. Modify `backend/app/services/ledger_service.py` and `backend/tests/test_phase3_architecture.py` (both through the cherry-pick).

- [ ] **Step 1:** Create the branch. Commit the current documentation changes, including root `CLAUDE.md` and this plan.
- [ ] **Step 2:** Create `.gitattributes` with `* text=auto eol=lf`. Run `git add --renormalize .` and commit.
  Expected: `git status --short` prints nothing.
- [ ] **Step 3:** Run `git cherry-pick 1742296`.
- [ ] **Step 4:** Run `test_writers_without_a_shared_lock_do_not_fork_the_chain` 20 times.
  Expected: 20 passes. `main` failed 3 of 20.

### Task 2: No approval without evidence

**Files:**
- Modify: `backend/app/signals/heuristic_signals.py`, `backend/app/signals/integrity.py`
- Modify: `backend/app/services/verification_service.py`, `backend/app/services/rescore.py`
- Test: `backend/tests/test_forensic_signals.py`, `backend/tests/test_phase4_detection.py`, `backend/tests/test_phase3_architecture.py`

**Interfaces:** Produces `build_telemetry(signals: List[SignalResult], scoring: ScoringResult) -> Dict[str, Any]` in `verification_service.py`. It includes `_decision`. `process_verification` and `rescore_outdated` both use it.

- [ ] **Step 1: Write failing tests** in `test_phase4_detection.py`, each through `analyze_media`:
  - `test_no_ordinary_image_is_approved`, parametrized over blank white, gradient, and gradient with Apple EXIF: `enforcement_action in ("MANUAL_REVIEW", "FLAG")`. Also assert the two gradients get exactly `MANUAL_REVIEW`.
  - `test_filled_registries_do_not_approve_an_unknown_image`: set both registries to one unrelated entry, use the gradient, expect `MANUAL_REVIEW`.
  - `test_random_flicker_video_is_not_approved`: 90 frames of random brightness, both registries filled, expect `MANUAL_REVIEW`.
  - `test_only_trusted_credentials_can_approve`: patch `heuristic_signals.read_c2pa`. `trusted=True` gives `APPROVE`. `verified=True, trusted=False` gives `MANUAL_REVIEW`, because anyone can sign their own file.
  - In `test_phase3_architecture.py`, extend the re-score test: the new row has `signal_telemetry["_decision"]["reason"]`.
- [ ] **Step 2:** Run them. Expected: FAIL, with `APPROVE` where review is expected.
- [ ] **Step 3: Change these branches.** All other branches stay as they are.

  | Signal | Branch | New score, confidence |
  |---|---|---|
  | Content | nothing found | 50, 0 |
  | Reality | metadata missing | 50, 0 |
  | Reality | C2PA verified and trusted | 99, 1.0 (was 0.95, just under the 1.0 evidence limit) |
  | Behavioral | image, focus looks normal | 50, 0 |
  | Behavioral | video, pulse found | 92, 0 (keep the metadata) |
  | Network | not in the registry | 50, 0 |
  | Integrity | not in the registry | 50, 0 |

  Rewrite each reason to say what was checked and that finding nothing is not evidence of authenticity. Remove "verified" from those texts.
- [ ] **Step 4:** Add `build_telemetry` and use it in both callers. Set `VERSIONS["pipeline"]` to `"5.0"`.
- [ ] **Step 5:** Update the 7 old tests to the table above. Rename the web-photo end-to-end test to `test_web_photo_without_metadata_goes_to_review`. It asserts `MANUAL_REVIEW` and that the action is not `FLAG` or `RESTRICT`.
- [ ] **Step 6:** Run the full suite. Expected: all pass. Commit.

### Task 3: Reviewers can decide on any verdict

**Files:**
- Modify: `backend/app/services/ledger_service.py`, `backend/app/api/v1/endpoints/reviews.py`, `backend/app/api/v1/endpoints/reports.py`, `backend/app/schemas/verification.py`
- Create: `frontend/src/components/ReviewForm.tsx`
- Modify: `frontend/src/app/review/page.tsx`, `frontend/src/app/report/[id]/page.tsx`, `frontend/src/lib/types.ts`
- Test: `backend/tests/test_phase5_product_api.py`

**Interfaces:**
- `reviewed_ids(db) -> Dict[str, str]`: original row id to review row id. It was a set; `in` and `len` still work for the current callers.
- `ReportResponse.reviewed_by: Optional[str] = None`: id of the review row. Only `GET /reports/{id}` fills it.
- `ReviewForm({ recordId, onDone }: { recordId: string; onDone: (review: Report) => void })`: the form that is now inside `ReviewItem`, moved unchanged.

- [ ] **Step 1: Write failing tests**
  - `test_any_verdict_can_be_overturned`: `reject` on the `APPROVE` row and `approve` on the `RESTRICT` row both return 201, and the audit stays intact.
  - `test_a_review_row_cannot_be_reviewed`: returns 422.
  - `test_original_report_points_to_its_review`: `reviewed_by` is `None` before the review, and the review row's id after it.
  - In `test_review_rules`, remove the assertion that an `APPROVE` row returns 422.
- [ ] **Step 2:** Run them. Expected: FAIL with 422 and a missing field.
- [ ] **Step 3:** In `decide`, replace the `REVIEWABLE_ACTIONS` check with: refuse when `risk_category == REVIEW_CATEGORY`, detail `"This record is itself a review"`. `REVIEWABLE_ACTIONS` still defines the queue and the backlog count, so approved files do not flood the queue.
- [ ] **Step 4:** Fill `reviewed_by` in `get_report_by_id`. Keep the 503 handling.
- [ ] **Step 5:** Move the form into `ReviewForm`. On the report page:
  - `reviewed_by` set: show "A reviewer decided on this record" with a link to that record.
  - Otherwise, for `APPROVE` and `RESTRICT` rows: show `ReviewForm` under the heading "Disagree with this verdict?".
  - On success, open the new review record.
- [ ] **Step 6:** Run backend tests, lint, tsc and build. In a browser, reject an approved record and open the original again. Commit.

### Task 4: Upgrade vulnerable packages

**Files:** Modify `backend/requirements.txt`, `frontend/package.json`, `frontend/package-lock.json`, `frontend/src/app/verify/page.tsx`.

- [ ] **Step 1:** Set `Pillow==13.0.0`. Run the full backend suite. Expected: all pass.
- [ ] **Step 2:** Run `npm install --save-exact next@16.5.3 eslint-config-next@16.5.3`, then `npm audit fix`.
  Expected: `npm audit --omit=dev` reports 0 vulnerabilities.
- [ ] **Step 3:** Add the same `eslint-disable-next-line` comment that `review/page.tsx` uses, above `run(initial)` in `verify/page.tsx`. It is an initial load from the URL.
- [ ] **Step 4:** Run lint, tsc and build. Expected: all exit 0. Open all five pages in dev mode. Commit.

### Task 5: Web image build

**Files:** Modify `frontend/Dockerfile`.

- [ ] **Step 1:** Delete the line `COPY --from=build /app/public ./public`. The app has no `public/` folder.
- [ ] **Step 2:** Copy `.next/static` into `.next/standalone/.next/` and run `node .next/standalone/server.js`. Expected: `/upload` returns 200. Commit.
  This does not prove the Docker build. This machine has no Docker.

### Task 6: Gate and docs

- [ ] **Step 1:** Run the full backend suite, ruff, lint, tsc and build. Run `ponytail:ponytail-review` and `securitymaxxing:diff` on the branch. Fix every finding.
- [ ] **Step 2:** Close findings 1 to 5 and 7 in `docs/plan/STATUS.md`, with proof. Finding 4 stays "not verified on Docker".
- [ ] **Step 3:** Remove the matching warnings from the three `CLAUDE.md` files, `HANDOFF.md`, `deploy.md` and `missed-fake-incident.md`. Update `docs/STATUS.md` and the pinned versions in `frontend/CLAUDE.md`. Commit.

## After release

`python -m app.services.rescore` re-checks old media under pipeline 5.0 and adds new rows. Old approvals will then appear in the review queue. Run it on purpose, not automatically. Back up first.

## Not in this plan

- Login for the web app: needs a choice of provider or host.
- First run on Docker and Postgres: needs a machine with Docker.
- Landing page claims (finding 6) and S3 re-scoring (finding 8): separate small changes.
- An image tagged by a known AI generator goes to review, not `RESTRICT`. That is safe, so it stays.
- Two reviewers who submit at the same moment can both succeed. Both decisions stay in the ledger.
- Better detection. This plan makes the system honest, not more accurate. Accuracy needs labeled data and a trained model.
