# Plan status

Update after every finished task. Add proof (test output, build output, or diff) next to each completed item.

Current state (2026-12-25): phases 0-6 are on `main`, squashed into `e149329`. Phases 1, 2 and 4 wait for user decisions and data. The branch names below are history.

## Open findings (check of 2026-12-25)

Checked on Linux with Python 3.12 and Node 26, on a scratch copy. Passed: 135 backend tests, ruff F, eslint, tsc, `next build`, Alembic upgrade, one job from upload to report, a 5-upload load test, ledger audit, backup, restore, verify and drift check. All five pages answered 200 in dev mode.

| # | Finding | Evidence | Fix |
|---|---|---|---|
| 1 | **Default approval.** Images with no evidence of origin are approved. | Three computer-made images with no metadata (blank white, gradient, blurred noise) all got `APPROVE`, scores 82.76 to 90.72. This is a probe, not an error rate. Cause: Content, Reality and Behavioral signals return high scores at confidence 0.80 to 0.92 when they find nothing wrong (`heuristic_signals.py`). | Give "found nothing" low or zero confidence, so these files go to `MANUAL_REVIEW`. |
| 2 | **Ledger race test is flaky on `main`.** | 3 of 20 runs failed. On `docs/project-plan`, 0 of 20 failed, with 16 writers instead of 8. | Bring `1742296` to `main`. |
| 3 | **Vulnerable packages.** | pip-audit: Pillow 12.3.0 has 43 advisories, fixed in 13.0.0. npm audit (production): 7 packages, with `next` 16.1.6 rated critical. | Upgrade Pillow and Next.js, then rerun all checks. |
| 4 | **Web image cannot build.** | `frontend/Dockerfile` copies `/app/public`; `frontend/public/` does not exist. Found by reading, not by a Docker run. | Remove that line or add the folder. |
| 5 | **Some verdicts cannot be corrected.** | `POST /reviews/{id}` on an `APPROVE` row returned 422. `REVIEWABLE_ACTIONS` also leaves out `RESTRICT`. The missed-fake runbook depends on this call. | Allow a review of any verdict row that is not itself a review. |
| 6 | **Landing page overclaims.** | `page.tsx` says "guarantee the authenticity" and "court-admissible", and lists PRNU and illuminant checks that are not in the code. | Rewrite it to match the README. |
| 7 | **Line endings.** | 122 tracked files show as modified; none has a content change when line endings are ignored. | Add `.gitattributes` with `* text=auto eol=lf`. |
| 8 | **Re-score skips S3 media.** | `rescore.py` searches `STORAGE_DIR` only (found by reading). | Fetch through the object store. |

Not checked: Docker, Postgres, Redis and Celery on Linux, S3 against a real bucket, a trained model, accessibility, large files.

| Phase | State | Branch | Proof / notes |
|---|---|---|---|
| 0 Stabilize | done | phase-0-stabilize | 24 backend tests pass; ruff F clean; `npm run lint` 0 errors (1 `<img>` warning); `npm run build` ok; upload smoke test ok |
| 1 Problem | drafted, awaiting approval | phase-1-spec | `docs/spec/problem-spec.md`. Niche is a provisional default. Competitor notes: `docs/spec/competitors.md`. 1.1 and 1.5 still open |
| 2 Evaluation | tooling done, baseline blocked | phase-2-eval | `backend/eval/` (metrics, make_splits, run_eval) + 11 tests. Baseline needs user data: see `docs/plan/baseline.md` |
| 3 Architecture | done in code; Postgres never run | phase-3-architecture | 54 tests pass. 50 simultaneous uploads: all 202, all done (p95 5.4 s), `/metrics` stayed up, audit intact. Celery/Redis and S3 were added later (see the log). Open: a real Postgres run |
| 4 Detection | code done, model and numbers need you | phase-4-detection | abstain path, real C2PA, ONNX plug-in, fusion/calibration/attack tools, 92 tests. Real model, baseline and tuned thresholds need your data and GPU |
| 5 Product | done (no formal accessibility audit) | phase-5-product | job-status upload, plain-language report, UNSURE state, review queue, verify page, quality dashboard; 103 backend tests; lint, tsc and build clean; walked through in a browser |
| 6 Operations | done in code; deploy and real-data items need you | phase-6-ops | 131 backend tests; auth, rate limits, file checks, metrics, backup/restore, drift check, Docker, CI, runbooks. See docs/HANDOFF.md |

## Scores

| Area | Start | Now | Target |
|---|---|---|---|
| Problem | 82 | 82 | 95+ |
| Architecture | 60 | ~80 (self-estimate) | 90+ |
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
- Phase 3 done on SQLite with an in-process job runner. Deviations: no Celery/Redis (YAGNI at this load; `enqueue()` is the swap point), no Postgres (none available; Docker daemon was off), no S3 adapter. These keep Architecture below 90.
- Phase 3 load test (local, SQLite): 50 simultaneous 640x480 JPEG uploads, 202 for all, p50 4.6 s and p95 5.4 s to done, dashboard probe p95 0.64 s, audit intact. Not a production capacity number.
- Found by that test: job id read after commit (fixed, regression test added); recovered jobs with missing media wrote ledger rows (now fail with MEDIA_MISSING).
- Anchor file is a shortcut: anyone who can edit both the DB and the file can rewrite both. Copy it to storage the DB admin cannot write.
- Not run: `securitymaxxing:diff`/`audit`/`ship-check` (required at Phase 3 end by CLAUDE.md), Python 3.12, frontend build after Phase 3 (no frontend change).
- Phase 3 completed: Celery path (tested with a real Redis 3.0.504 and two worker processes: 50 jobs, audit intact), atomic job claiming, stale-job recovery, S3/local object stores (moto-tested), Postgres URL supported (untested, no Postgres here). 62 tests.
- Phase 4: forged C2PA byte markers no longer score 98 (found while wiring the real library). Empty registries and unreadable files now carry zero weight. New abstain rules use uncalibrated limits (`SCORING_MIN_EVIDENCE`, `SCORING_MAX_DISAGREEMENT`). Stripped-metadata fakes can still be approved: only a trained detector fixes that.
- Phase 5: new endpoints `/reviews`, `/reports/{id}/proof`, `/reports/by-hash/{hash}`, `/dashboard/quality`. Review decisions are new ledger rows. Telemetry keys that start with `_` are not signals.
- Phase 6: found by testing the real proxy: Next.js trailing-slash redirect broke streamed uploads (fixed with `skipTrailingSlashRedirect` and exact path forwarding). Compose and Dockerfiles were not run (no Docker daemon). See `docs/HANDOFF.md` for everything that needs you.

## Kaggle image model assessment (2026-12-25)

- Confirmed scope: single-image uploads; detect edits, morphs, manipulation and AI generation, including brightness and resizing.
- Assessment: `kaggle-image-model-assessment.md`. Proposed ConvNeXt-Tiny baseline retains the two-output ONNX contract.
- Proof from source inspection: `OnnxImageDetector._predict_real` uses RGB/bilinear resize, float32 NCHW and two outputs; `eval/data/` is empty.
- Every past edit cannot be established reliably from one image. Scores require measured uncertainty and a manual-review path.
- Current PyTorch documentation replaces PyTorch/XLA with TorchTPU; inspect the actual Kaggle runtime before notebook implementation.
- GenImage, FFHQ-Morphs and TruFor have published noncommercial/nonprofit restrictions. Commercial data and model selection remain unresolved.
- No application code changes, dataset downloads, training, Kaggle execution, or accuracy claims. Tests/builds are not rerun for this documentation assessment.
- Compute update: user confirms hobby/college research and selects two Kaggle T4 GPUs after a reported TPU queue position of 1220. Assessment now proposes CUDA DDP, FP16 and a measured starting batch; no GPU run occurs.
- Scope correction: one complete joint training pipeline and one deployed checkpoint must cover every agreed image category; staged capability delivery is rejected.

## Joint image notebook and API (2026-12-25)

- Implemented `notebooks/AuthentiTrace_T4x2.ipynb` and the nonstreaming vision subset of Chat Completions.
- One 27,821,666-parameter ConvNeXt-Tiny trains jointly across 11 categories and returns a binary score.
- The backend suite passed 175 tests with five warnings. Ruff F checks passed.
- Two CPU processes completed distributed training. CPU tests covered checkpoint resume and ONNX parity.
- Frontend lint, TypeScript and production build passed. The notebook matches its generator byte for byte.
- Attach datasets and donor annotations before training. Two-T4 performance and real-data accuracy remain unverified.
- No trained release or deployment. See `authenti_trace/backend/training/README.md` for setup and limits.

## Automatic Kaggle training revision

- The standalone notebook uses 293,128,194 trainable parameters and 512×512 images. Select T4 ×2 and enable Internet.
- Local public data preparation produced 23,800 rows and 4,900 paired donor records across 11 categories.
- Counts were 16,580 training, 2,467 validation, 2,294 calibration and 2,459 test. Every category had at least 130 per split.
- Source file IDs and decoded pixel hashes stayed within their assigned splits. Donor identities remain unverified.
- The notebook now overlaps the three initial downloads. Fixture tests checked parallel loading. The full local download ran sequentially.
- The suite passed 181 tests. CPU ONNX parity, distributed stopping and backward propagation passed. See kaggle-joint-training-review.md.
- Automated proxy training remains experimental. Kaggle runtime, pretrained accuracy and production release remain unverified.

## 200,000-image notebook

- The automatic dataset targets 33,200 photographs, 24,000 generated images, 1,800 IMD2020 edits and 141,000 controlled edits.
- Compared all 18 pinned shard paths, file sizes and hashes against upstream metadata. Verified and sampled one IMD shard locally.
- Reviewed download bounds, temporary directory cleanup, source ID grouping, no-op rejection, full-epoch sampling and release gates.
- Fixed paths and checksums control downloads. External filenames only contribute grouping IDs. Image filenames derive from pixel digests.
- Both ranks check dataset files and validate disjoint slices. The full-coverage sampler weights loss by subtype.
- A synthetic 200,000-row manifest passed coverage, donor isolation and two-rank sampler checks.
- Two CPU processes trained and validated a small fixture. The backend suite passed 184 tests with five warnings. Ruff F checks passed.
- Full image preparation, GPU training, five-hour completion, GPU scoring and trained performance remain unverified.

## V2 fine-tuning from V1 best.pt

- The V1 Kaggle log confirms three full epochs on two T4s in 4h 19m 55s overall. Epoch two minimized validation loss.
- V2 verifies the parent checksum, restricts checkpoint loading to weights-only deserialization and checks the regenerated dataset digest.
- Training uses extra brightness variants and balanced IMD originals and edits. Validation can retain V1 weights.
- Calibration fits a positive slope and offset. ONNX includes both. V1 test reuse keeps the release experimental.
- Local verification reported 189 passed, nine warnings and clean Ruff F checks. Two CPU processes exercised validation and fallback.
- The actual V1 checkpoint was unavailable locally. V2 GPU performance and accuracy remain unmeasured.

## V3 policy and external evaluation

- Routine edits on photographs count as real. V3 starts from V1 weights and excludes V1 test rows.
- 2026-12-25: fixed an export crash, repo and notebook drift, loss weights, stress-test overlap and phone rotation.
- External tests: Columbia, COVERAGE, NIST16, face swaps and FLUX. Morphs, retouching and generative fill have none.
- V3 can now reach `validated` for its tested categories only. The sidecar and API name the untested ones.
- All 208 tests and Ruff F pass. Kaggle downloads, T4 runtime and accuracy remain unverified.
- Still open: 512 px input can hide small edits. A fix needs a new architecture and full retraining.
- The V1 test bundle scored ROC-AUC 0.965 overall and 0.588 on IMD2020, which has only 21 real test photographs.
- Review found that Pillow `exif_transpose` raises on damaged EXIF. That could remove the detector's evidence. Only the rotation tag is read now.
- A 15-second fuzz run rotated 76,892 damaged images without an error. The old helper failed on about 2%.
- COVERAGE holds exactly 100 copy-move edits, the gate minimum. One dropped image or one false approval keeps V3 experimental.

## V1 model in the app (2026-12-25)

- `backend/models/` holds V1 (`detector.onnx`, `detector.json`). Git ignores it. The app finds it without a setting.
- V1 shows in each report with zero weight. It never changes a verdict. The `/v1` API still refuses it.
- The web app stores its fonts in `src/app/fonts`. Next 16.1.6 cannot read some Google Fonts links, which broke builds.
- Reports and the `/v1` API share one loaded copy. The app refuses a model file that does not match its sidecar.
- Live test on a throwaway database: 6 images reached a report, a corrupt file got 415, and the ledger audit was intact.
- Measured on an i7-1255U: about 0.6 s per upload, 5.8 s for 8 at once, 3.3 GB resident and 4.3 GB peak.
- 212 backend tests, Ruff F, ESLint, tsc and the web build pass.
- To install V3, replace both files in `backend/models/` and restart the API and workers.

## V1 benchmark (2026-12-25)

- 763 labeled public images plus a reshared copy of each. Details: `baseline.md`.
- **App: 100% of fakes approved.** Every image got the same score, 90.72. The rule-based checks separate nothing here.
- V1 alone: ROC-AUC 0.46 on splicing and 0.50 on copy-move. 0.5 is a coin flip.
- V1 scored 99.6% of reshared real photos as probably fake. It stays at zero weight.
- Speed: 0.73 s median, 1.08 s p95. Not measured: claim photos, AI images, professional edits.

## V3 result (Kaggle, 2026-12-25)

- **V3 failed its final test.** Validation ROC-AUC 0.995, but 0.556 on sources it never saw. It caught 9.8% of fakes.
- Splicing 0.69, copy-move 0.51, professional edits 0.55. AI images 10.9% caught, face swaps 7.1% caught.
- V3 no longer calls reshared photos fake. It now calls almost everything real. Keep it out of verdicts.
- Do not train a V4 with the same design. Benchmark a published forensic detector first. Details: `baseline.md`.
