# Kaggle Joint Training Implementation Plan

> Execute inline with `superpowers:executing-plans`. The user prohibits subagents and authorizes implementation.

**Goal:** Deliver a self-contained two-T4 Kaggle notebook, complete joint image-category training, measured export gates, and an OpenAI-compatible API.

**Architecture:** Train one pretrained ConvNeXt-Tiny binary classifier across all declared manipulation categories. Keep reusable training code in `backend/training/`; embed the exact tested sources in the notebook so Kaggle needs no repository checkout. Export calibrated two-class ONNX probabilities and a versioned sidecar. Add a bounded, authenticated `/v1/chat/completions` image-classification adapter and `/v1/models` to the current FastAPI service.

**Tech Stack:** Python 3.12, PyTorch/torchvision, CUDA DDP, FP16, Pillow, NumPy, ONNX Runtime, FastAPI, existing ledger services.

**Spec:** `authenti_trace/docs/plan/kaggle-image-model-assessment.md` and the user's explicit notebook/API request.

## Global constraints

- All categories participate in the same training pipeline and deployed checkpoint.
- Image-only scope: original, brightness, resize, recompression, splice, copy-move, inpainting, face morph, face swap, retouching, generation.
- No training on heuristic-generated labels. Use source annotations and controlled derivatives.
- No raw dataset files or model weights in git. No commits, pushes, deployment, or Kaggle session launch.
- Preserve existing uncommitted work. Use current non-main branch.
- Dataset availability is external; provide concrete sources and adapters, and fail closed when categories or lineage are missing.
- OpenAI compatibility means the nonstreaming Chat Completions vision request/response subset, not a language model or the full OpenAI API.
- Image input is a bounded base64 data URL. No remote image fetching or prompt-driven behavior.
- Production/model-quality claims require measured, held-out results; untrained artifacts must never be advertised as trained models.

## Review focus

- Identity, donor, original/derivative, and duplicate leakage across splits.
- Missing subtype data silently yielding a supposedly complete model.
- DDP hangs, uneven batches, gradient accumulation, resume provenance, and rank-zero-only output.
- Misleading probability calibration, threshold selection, and test-set reuse.
- Unauthenticated/oversized image requests, model failures, remote URLs, raw exceptions, and unbounded concurrent inference.

## Task 1: Dataset and evaluation foundations

Files: `backend/training/data.py`, `backend/training/evaluation.py`, `backend/training/sources.json`, `backend/tests/test_training_data.py`.

- [x] Add failing tests for path containment, source/identity grouping, duplicate grouping, controlled edits, full category coverage, deterministic splits, test locks, calibration, and unsupported input.
- [x] Implement normalized manifest validation, concrete dataset adapters, controlled edit generation, locked four-way splits, and category diagnostics.
- [x] Implement calibration, development-only decision selection, test metrics, and confidence bounds.
- [x] Run dataset/evaluation tests and inspect outputs.

## Task 2: Joint training and export

Files: `backend/training/model.py`, `backend/training/train.py`, `backend/training/export.py`, `backend/tests/test_training_model.py`.

- [x] Add failing tests for the binary model contract, exact parameter count, sampler balance, preprocessing parity, checkpoint resume validation, nonfinite scores, and export parity.
- [x] Implement complete-scope CUDA DDP training with measured ETA, joint subtype sampling, FP16 scaling, full-state resume, and held-out checkpoint selection.
- [x] Implement calibration-aware ONNX export with sidecar, reproducibility metadata, artifact hashes, and validation gates.
- [x] Run CPU forward/backward and ONNX parity tests; state two-T4 throughput is unverified locally.

## Task 3: Self-contained Kaggle notebook

Files: `backend/training/build_notebook.py`, `notebooks/AuthentiTrace_T4x2.ipynb`, `backend/training/README.md`.

- [x] Test that notebook code compiles, source payloads match tested modules, commands use argument lists, and training refuses incomplete datasets.
- [x] Provide cells for hardware/dependencies, concrete source setup, import/validation, all-category coverage, split locking, compute estimate, training/resume, validation/calibration, final test, ONNX export, and API usage.
- [x] Include download/attachment paths and honest access requirements; do not silently substitute synthetic morphs or retouching for research datasets.
- [x] Generate and validate the notebook.

## Task 4: OpenAI-compatible inference

Files: `backend/app/api/v1/endpoints/openai.py`, `backend/app/services/model_inference.py`, `backend/app/main.py`, `backend/tests/test_openai_api.py`.

- [x] Add failing integration tests for Bearer authentication, models listing, valid classification and ledger recording, unavailable model, request/byte/pixel limits, corrupt MIME, remote URLs, unsupported options, uncertainty, and inference failures.
- [x] Reuse current API keys and rate limits; require keys on this new external-facing surface.
- [x] Validate and decode one image; return a fixed classification JSON inside Chat Completions content.
- [x] Use calibrated model decisions and ledger recording without optimistic heuristic fusion.
- [x] Run API integration and existing backend tests.

## Task 5: Delivery checks

- [x] Run tests and lint; run frontend checks if backend integration changes require them.
- [x] Review the diff using `engineering:code-review`.
- [x] Audit using installed `securitymaxxing` diff/audit command instructions; fix findings and rerun checks.
- [x] Update shared/local status with exact verification and unverified training/deployment work.
- [x] Deliver the notebook, parameter count, compute assumptions, API paths, and remaining access requirements.

Local implementation checks only. Real-data training and two-T4 performance remain unverified.
