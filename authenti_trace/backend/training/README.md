# AuthentiTrace joint image training

## V3 • Routine processing is real

**Result: V3 failed its external test (ROC-AUC 0.556). See `docs/plan/baseline.md` before reusing this recipe.**

Use [the V3 notebook](../../../notebooks/AuthentiTrace_V3_T4x2.ipynb) with the V1 output attached, Internet enabled and two T4 GPUs.
Use the V1 best.pt and its checksum. V2 is unnecessary. Select Run All in a private session.
The V1 and V2 sections below describe the previous label policy.

V3 keeps prior training, validation and calibration assignments. It removes V1 test rows.
Photographs remain negative after brightness, resize or JPEG changes. Content edits and generated images stay positive.
The old 200K manifest verifies V1 provenance. Filtering and new sources change the final count.
COCO, unused faces, CASIAv1, RealVisXL and MagicBrush extend the training data. MagicBrush also feeds validation and calibration.
Columbia, COVERAGE, NIST16, bitmind/face-swap and FLUX are used only for the final test.
The face-swap and FLUX sources supply only positives. Read their recall alongside results from mixed-class sources.
Face morphing, retouching and generative fill have no independent test. The sidecar lists them in `unproven_categories`.
V3 becomes `validated` only when each tested category and all three stress tests pass their limits.
COVERAGE holds exactly 100 edits, the gate minimum. One dropped image or one false approval keeps the result experimental.
An interrupted export can run again with the same checkpoint and data. A finished export cannot.
Edit files in this folder, then run `python -m training.build_notebook`. Never edit the notebook directly; a test compares them.
Inputs shrink to 512 px and the model reads 32 px patches. Small edits can disappear.
Use development-metrics.json for routine-edit false alarms. The test report uses different labels and sources than V1.
The five-hour target includes preparation. Actual T4 runtime and accuracy require measurement.


Open [the V2 fine-tuning notebook](../../../notebooks/AuthentiTrace_V2_T4x2.ipynb) to reuse your saved V1 weights.
Use [the original training notebook](../../../notebooks/AuthentiTrace_T4x2.ipynb) for a new V1 experiment.
It embeds these training modules and needs no repository checkout.

The Kaggle classifier fine-tunes **293,128,194 parameters** across 12 categories.
It uses the first 23 pretrained ViT-L/32 blocks with interpolated positional embeddings and a binary head.
It estimates original versus altered/generated. It cannot identify the exact edit or localize pixels.

## V2 from the saved V1 run

1. Import `AuthentiTrace_V2_T4x2.ipynb` into a fresh private notebook.
2. Use **Add Input** to attach your saved V1 notebook output. Include exactly one `checkpoints/best.pt` and adjacent `best.pt.sha256`.
3. Select **GPU T4 ×2**, enable Internet and click **Run All**.
4. Keep `authentitrace-v2-run/checkpoints/` for further research. The inference bundle is `authentitrace-v2-model-bundle.zip`.

The inference ZIP lacks training weights. Attach only trusted outputs. A matching digest checks integrity, not authorship.
The notebook regenerates the 200,000 images using the V1 pipeline. The checkpoint must match the regenerated manifest digest.
Different encoders, library versions or splits can change that digest. Restore the original environment if that happens.

V2 loads the complete V1 model and starts a new AdamW optimizer, scheduler and gradient scaler.
Two epochs use an initial learning rate of 0.000002 and weight decay of 0.02.
Each epoch covers the training split plus additional brightness variants and IMD repeats.
Weights assign 39% to general originals, 16% to brightness and 5% each to IMD originals and edits.
The remaining 35% covers the other edit types equally. This changes training exposure without adding independent subjects.

The selection loss combines 60% macro loss, 20% brightness loss and 20% class-balanced IMD loss.
The original weights remain eligible. The report identifies V1 when neither fine-tuned epoch beats its validation score.
Calibration fits a positive slope and an offset on calibration data. ONNX includes both. Do not recalibrate at inference.
The original V1 metrics displayed for comparison come from the supplied 200K run log.
V2 reuses that test partition, so its results guide development only. Independent real-world evaluation remains necessary.

The five-hour budget includes data preparation and reserves 45 minutes for scoring and export.
At the supplied V1 throughput of about 34.5 images per second, two expanded epochs need about 2 hours 40 minutes for training alone.
Plan around four hours overall. This estimate assumes similar hardware and data transfer times.

## V1 Run All

1. Import the notebook into a fresh private Kaggle session.
2. Select **GPU T4 ×2** and enable **Internet**.
3. Click **Run All**. Download `authentitrace-model-bundle.zip` after evaluation.

The default downloads pinned subsets from [140k Real and Fake Faces](https://huggingface.co/datasets/TheKernel01/140k-Real-and-Fake-Faces),
[MS COCO](https://huggingface.co/datasets/bitmind/MS-COCO-unique) and [SDXL](https://huggingface.co/datasets/bitmind/stable-diffusion-xl).
Use each source according to its terms. Keep the outputs private for research.
[IMD2020](https://huggingface.co/datasets/ThaneJoss/IMD2020) supplies real-world edits and reference photographs.
The notebook groups numbered edits with originals by source ID and reports IMD2020 separately.

| Source | Photographs | AI-generated | Real-world edits | Controlled edits |
|---|---:|---:|---:|---:|
| Faces | 28,000 | 20,000 | 0 | 126,000 |
| COCO | 5,000 | 0 | 0 | 15,000 |
| SDXL | 0 | 4,000 | 0 | 0 |
| IMD2020 | 200 | 0 | 1,800 | 0 |
| Total | 33,200 | 24,000 | 1,800 | 141,000 |

Preparation requires exactly 200,000 distinct decoded images. Around 70% enter training.
Validation, calibration and final testing each receive about 10%. Related groups move together.
The exact counts appear in coverage.json. A complete epoch uses every training row, with limited padding.

All source shards use SHA-256 verification. Each download allows three attempts.
The sample lives under `/tmp/authentitrace-200k`. The output directory includes split counts, donor records and checkpoint files.
Donor records identify actual files used for blending and compositing. They cannot establish distinct human identities.
Face blends, masked composites and smoothing approximate morphs, swaps and retouching.
They lack the diversity of real forgeries. The automatic checkpoint stays experimental and the public API rejects it.

## Optional annotated benchmarks

The [benchmark catalog](sources.json) lists additional datasets outside Run All.
Use `training.data.prepare` with CASIA2, TGIF and GenImage roots or explicit FFHQ-Morphs and ForgeryNet manifests.
Official donor identities require authorized annotations. Never infer them from filenames without a documented mapping.

Every split must contain all categories: original, brightness, resize, recompression, splicing, copy-move,
inpainting, face morph, face swap, retouching, and AI generation. Run All also requires real-world edits.
Controlled brightness/resize/recompression samples are positive edit examples under the requested policy.
Originals and their derivatives stay together. Splice/morph donors and source identities stay together.
Identical decoded images share a group even when their containers differ.
Connected donor groups may make the requested split coverage impossible; preparation refuses such a dataset.
Near-duplicates with changed pixels still require correct source/identity annotations.

Dataset "real" labels often mean natural photographic content, not proof of a never-edited camera file.
TGIF originals include crops; ImageNet-derived real photos can also be processed.
Those annotations cannot establish ground truth for every historical resize or brightness operation.
Use documented camera originals and controlled derivatives for those specific tests.
Report natural-image corpus results separately from the controlled-edit results.

## Compute and memory

The notebook uses 512×512 RGB, FP16 and an effective batch of 32 (4 per GPU × 2 GPUs × 4 accumulation steps).
Each GPU keeps a model replica. The PyTorch allocator caps each process at 80% of its device memory.
CUDA context and communication buffers add overhead. GPU utilization fluctuates independently of memory use.
Four network workers fetch pinned shards while up to four CPU workers decode images.
Temporary Parquet files are removed before edit generation. Preparation caps each image at 512 pixels on its longest side.
Use a fresh session with 48 GiB free on shared storage or 32 GiB scratch and 16 GiB working storage.
These preflight targets do not guarantee capacity. PNG sizes depend on content.
Small batches and one persistent loader worker per rank target 24 GiB host RAM.
Both GPUs validate disjoint slices. Final scoring uses persistent replicas and joins results in input order.

Training attempts three epochs with fused CUDA AdamW and cosine decay. The five-hour timer includes setup and downloads.
The trainer reserves 45 minutes for evaluation and export. It checks the clock every ten optimizer steps.
It skips another epoch when measured time plus 20% exceeds the remaining training window.
For 140,000 training images, three epochs in three training hours require about 39 combined images per second.
A partial epoch still gets validation and checkpointing. Resume starts at the next epoch. Slow transfers or export can exceed five hours.
The first epoch records throughput and peak reserved GPU memory. No T4 benchmark or accuracy guarantee is available.

## Training, resume, evaluation and artifacts

`torchrun` starts one process per GPU. One job jointly trains every category.
Validation selects the checkpoint using equally weighted original and alteration-subtype loss.
Temperature fitting uses a separate calibration split. Validation then selects decision thresholds.
Final testing is claimed once in each experiment directory and is never used to tune parameters.
Related source groups form the evidence units for safety confidence bounds.

Checkpoint files include model, optimizer, scaler, scheduler, per-rank RNG states, configuration and dataset digest.
Retain each checkpoint's adjacent `.sha256` file. Loading uses `weights_only=True`.
Resume refuses a changed world size, configuration, annotation set or file content.
New training refuses to overwrite an existing run implicitly.

The final bundle contains:

- `detector.onnx`: calibrated two-class float32 probabilities, dynamic batch size.
- `detector.json`: preprocessing, class order, hashes, decision policy and release status.
- `test-report.json`: overall, subtype, source, generator and transform results, plus quality-gate failures.
- `development-policy.json`: temperature, thresholds and acceptance criteria.
- Dataset lock and training configuration.

An export fails if ONNX and PyTorch predictions disagree beyond `1e-4` absolute probability.
Failed research quality gates produce an **experimental** artifact, which the new API refuses to serve.
CPU smoke-test weights always remain experimental. Passing a test-set gate does not establish production readiness.
Independent external evaluation, actual T4 training, deployment load, latency and drift checks remain necessary.
The default research error targets are declared criteria; they are not measured achievements.

The legacy ONNX fusion confidence remains zero until full-pipeline calibration is measured.
The new API applies the calibrated classifier policy directly and records its decision in the ledger.

## OpenAI-compatible endpoint

Install the backend ML requirements and use an artifact whose `release_status` is `validated`:

```bash
python -m pip install -r requirements-ml.txt
export IMAGE_MODEL_PATH=/absolute/path/to/detector.onnx
export API_KEYS='research:your-own-long-random-key'
export REQUIRE_API_KEYS=true
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Keep `detector.json` beside `detector.onnx`. Restart the API after changing either artifact.
Use a reverse proxy with TLS when exposing the service. Configure its request and timeout limits too.

```python
import base64
import json
import os
from pathlib import Path
from openai import OpenAI

client = OpenAI(
    base_url="http://127.0.0.1:8000/v1",
    api_key=os.environ["AUTHENTITRACE_API_KEY"],
)
image = base64.b64encode(Path("photo.jpg").read_bytes()).decode("ascii")
response = client.chat.completions.create(
    model="authentitrace-image",
    response_format={"type": "json_object"},
    messages=[{"role": "user", "content": [
        {"type": "text", "text": "Analyze this image."},
        {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{image}"}},
    ]}],
)
result = json.loads(response.choices[0].message.content)
print(result)
```

`GET /v1/models` lists only a validated configured model.
`POST /v1/chat/completions` accepts one base64 PNG/JPEG/WebP data URL, bounded to 10 MiB and the configured pixel limit.
Bearer authentication is mandatory even when legacy local-development routes permit anonymous access.
Two inference workers run per API process; excess requests receive 429.
The request returns fixed classifier JSON with scores, action, report ID and ledger hash.
Text instructions have no authority. No language model or OpenAI account is used for inference.

Supported API subset: nonstreaming vision messages, one image, optional `response_format={"type":"json_object"}`.
Streaming, tool calls, remote image URLs, arbitrary models, generation controls and the Responses API are unsupported.
The endpoint returns a validation error for unsupported fields rather than silently pretending to implement them.
Token billing/counts are not fabricated for this non-language model.

API keys represent trusted research operators. Existing report APIs are shared and lack tenant isolation.
This change does not make the existing project a production multitenant service.
Rate limits and inference capacity are per process; deployment-wide enforcement requires gateway controls.

Security assumption: an attacker controlling image pixels can affect classifier scores, not execute tools or code.
Outputs never grant authorization. Uploaded images exist only in worker-owned temporary storage for this endpoint.

## Regenerate and verify

From `authenti_trace/backend/`:

```bash
python -m training.build_notebook
python -m pytest -q
python -m ruff check app alembic tests eval scripts training --select F
```

Training/model/export tests require a compatible torch/torchvision pair and ONNX packages.
They skip when torch is unavailable; such a skipped run does not verify training.
The application itself does not require torch or torchvision to serve ONNX models.
