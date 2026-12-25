# Joint training and API review

Date: 2026-12-25. Review runs inline because the user prohibits subagents.

## Scope and entry points

Reviewed the new `backend/training/` modules, generated Kaggle notebook, tests, and API modules.
Reviewed the surrounding `app/main.py`, API-key limiter, upload checks, ONNX adapter and ledger commit path.
Existing unrelated working-tree changes remain outside this review.

The new HTTP entry points are `GET /v1/models` and `POST /v1/chat/completions`.
Both require configured API keys and a constant-time Bearer-key comparison.
The POST endpoint accepts one bounded base64 PNG/JPEG/WebP image and fixed classifier options.
Request text has no model/tool authority. Remote URLs are rejected before any network operation.

Training entry points are local Python CLI arguments and notebook configuration.
These inputs belong to the research operator, not anonymous API callers.
Dataset paths remain within declared source roots during manifest import.
Image files are validated before training and hashed before resume or export.
Checkpoint loading uses `weights_only=True` and checks the adjacent SHA-256 file.
Pretrained backbone downloads use torchvision's fixed weight enumeration.

The API reads configured model files and writes verdicts through the existing ledger writer.
Inference uses generated temporary paths. A bounded worker owns image cleanup after cancellation.
The server performs no outbound HTTP requests for API image inputs.
Secrets remain in environment configuration and never enter notebook outputs or model predictions.

## Engineering review

- One binary model covers every declared category in a common training job.
- Joint sampling balances original images against alteration subtypes.
- All DDP ranks receive equal batch and accumulation counts.
- Checkpoints retain optimizer, scheduler, scaler, RNG states, dataset identity and exact configuration.
- Resume rejects mismatched configuration, world size, content or annotations.
- Calibration and model selection use development data; final test evaluation is locked.
- Related variants count as one safety-evidence group for confidence bounds.
- ONNX parity compares actual PyTorch and Runtime probabilities.
- Experimental and CPU smoke-test artifacts cannot appear as validated API models.
- The compatibility surface returns fixed classifier JSON rather than pretending to implement a language model.

Findings fixed during implementation:

1. Repeated derivatives originally inflated safety evidence. Bounds now count independent lineage groups.
2. Cancelling queued inference could leak a capacity slot. Shielded workers now retain cleanup ownership.
3. The existing ledger race test failed with five retries. Bounded retries now include random backoff.
4. The backend image parser remained on the previously flagged Pillow version. Its pin now matches Pillow 13.0.0.
5. Notebook dependency installation followed torchvision import. Pillow now upgrades before that import.
6. Resume did not initially recheck media bytes. Training now validates content hashes before GPU work.

## Security audit

Traced the request body through size checks, schema validation, MIME checks, image decoding and temporary inference.
Traced classifier output into finite probability validation, fixed decisions and parameterized ledger persistence.
Traced operator-supplied CSV paths through containment checks and strict provenance requirements.
Checked subprocess calls: all use argument arrays, without shell execution.
Checked model outputs: they cannot choose paths, URLs, SQL, tools, caller identity or executable code.
Checked failure paths: unavailable models, nonfinite output, excess capacity and bad inputs fail explicitly.
Checked API authentication and rate-limit inheritance independently of legacy local-development behavior.

No remaining blocking finding is identified in the reviewed additions.
This is a source and local-test review, not a live deployment penetration test.

## Deployment and research limitations

- Dataset acquisition and source identity annotations are external prerequisites.
- Dataset "real" labels do not establish that a file has never undergone benign processing.
- No real two-T4 training, throughput benchmark or real-data accuracy measurement occurs locally.
- Connected donor graphs can prevent split coverage; preparation refuses unsafe splits.
- A passed internal research gate does not establish robustness on independent deployment data.
- Existing report routes are shared between trusted research operators and lack tenant isolation.
- Existing heuristic fusion still needs independent validation before automatic approvals.
- Existing web login, deployment, Postgres, distributed rate enforcement and other project findings remain separate.
- Inference capacity and API rate limits are per process; public deployment needs gateway controls.
- API model hashes detect mismatched artifacts; they do not authenticate an untrusted model publisher.
- Final-test locking prevents casual reruns within an experiment; it cannot prevent deliberate external test leakage.

Verdict: the implementation is suitable for research execution after attaching the required data.
Do not advertise the untrained package as a production-validated detector or a multitenant service.
Next step: run the notebook on the declared data and retain its measured evaluation reports.

## Joint image notebook and API (2026-12-25)

- Implemented `notebooks/AuthentiTrace_T4x2.ipynb` and the nonstreaming vision subset of Chat Completions.
- One 27,821,666-parameter ConvNeXt-Tiny trains jointly across 11 categories and returns a binary score.
- The backend suite passed 175 tests with five warnings. Ruff F checks passed.
- Two CPU processes completed distributed training. CPU tests covered checkpoint resume and ONNX parity.
- Frontend lint, TypeScript and production build passed. The notebook matches its generator byte for byte.
- Attach datasets and donor annotations before training. Two-T4 performance and real-data accuracy remain unverified.
- No trained release or deployment. See `authenti_trace/backend/training/README.md` for setup and limits.

## Automatic T4 notebook revision

- The notebook selects 23 pretrained ViT-L/32 blocks and a new binary head at 512×512. All 293,128,194 parameters train.
- The CPU backward pass reached every parameter. Random-weight ONNX export produced a maximum probability difference of 3.28e-7.
- The AuthentiTrace ONNX adapter read the resulting 512×512 model and processed a single image.
- Two Gloo processes exercised synchronized time-based stopping with the small CPU fixture.
- The backend suite reported 181 passed and five deprecation warnings. Ruff F checks passed.
- A cancellation test previously assumed a worker finishes within 50 ms. It now waits for the executor queue to drain.
- The local checks do not establish GPU runtime, GPU memory, pretrained accuracy or performance on external data.

### Download and release review

Checked network inputs through Parquet decoding, generated names, manifests, checkpoint loading, and release decisions.
The downloader uses fixed HTTPS repository revisions, bounded files, temporary paths and verified SHA-256 digests.
Local image paths derive from pixel hashes. Source filenames never select filesystem paths.
Torchvision supplies the pretrained weight URL. Rank zero loads weights with hash checking and restricted deserialization.
Keep the cache trusted. A file digest does not authenticate the underlying dataset or prove labels.
Donor IDs identify files. The sample lacks verified human identity disjointness and official real-world manipulation annotations.
The synthetic benchmark always adds a release failure. The API continues to reject experimental models.
No public API behavior changed in this revision.

The partial-epoch regression test reproduced an understated loss when an epoch stopped after ten of eleven batches.
The trainer now divides by completed batches across ranks. The regression reports the expected log(2) loss.
The final review checked paired source records, checksum failures, duplicate grouping, DDP timeout handling and export parity.
The timer checks both ranks at accumulation boundaries. Evaluation and downloads can still exceed the five-hour target.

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

Review covered rank-zero loading before DDP broadcast, fresh optimizer state, split isolation, selection fallback and calibration parity.
The parent directory stays read-only. Only trusted V1 inputs should supply both the file and checksum.
V2 writes a distinct experiment directory. No service authentication or experimental release checks changed.
The two-process test used a small model. The transfer does not guarantee improvement on each metric.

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
