# Kaggle image model assessment

Date: 2026-12-25. This is an assessment and proposed training path, not an approved implementation plan.

## Confirmed scope

- A user uploads one image. There is no trusted original for comparison.
- Detect image editing, face morphing, manipulation, and full AI generation.
- Flag resizing, compression, and brightness edits too.
- Hobby project and college research; no commercial use is planned.
- Use Kaggle's two T4 GPUs for training. The user reports a TPU queue position of 1220 and prefers GPU access.
- Deliver one complete joint training pipeline and one deployed model covering every agreed image category.
- Do not divide task coverage into a basic detector followed by later capability upgrades.

This is blind image forensics. A detector estimates evidence of alteration from the uploaded image.
It cannot reliably establish every past edit without an original or a trusted capture history.
For example, the same pixels can result from different capture and editing histories.
Missing metadata does not prove editing. Existing metadata does not prove an untouched image.
Define camera-original files as the reference class; cameras themselves already process sensor measurements.

## Findings in this checkout

| Finding | Owning source | Consequence |
|---|---|---|
| ONNX image inference already exists | `backend/app/signals/onnx_detector.py`, `OnnxImageDetector` | Export a compatible classifier instead of replacing the backend. |
| Detector loads through `IMAGE_MODEL_PATH` | `load_configured_detector`, `backend/app/services/verification_service.py` | Configure a model before starting the API and workers. |
| Input is float32 NCHW; output is two logits or probabilities | `OnnxImageDetector._predict_real` | A one-value sigmoid export does not meet the current contract. |
| Preprocessing uses RGB, bilinear resize, division by 255, then mean/std normalization | `OnnxImageDetector._predict_real` | Match validation and exported inference exactly. |
| No labeled files exist in `backend/eval/data/` | Directory listing during this assessment | There is no real accuracy baseline yet. |
| No training notebook or trained weight artifact appears in the inspected backend | File inventory | Training and export remain new work. |
| Heuristics award positive evidence when they find no anomaly | `ContentSignal`, `RealitySignal`, `BehavioralSignal` | A trained detector alone does not fix the final decision policy. |
| Source-group splitting and a test lock already exist | `backend/eval/make_splits.py` | Reuse them, but verify identity isolation and unseen-method holdouts separately. |
| Fusion and calibration fitting already exist | `backend/eval/fit_fusion.py`, `fit_calibration.py` | Fit them on development data, never the locked test set. |

Imported `authenti_trace/AGENTS.md` and backend/frontend `AGENTS.md` files are absent.
The corresponding `CLAUDE.md` files provide the project brief and were inspected.
No application code changes or training runs occur during this assessment.

## Complete joint training proposal

Fine-tune pretrained ConvNeXt-Tiny as a binary classifier: `camera_original` versus `altered_or_generated`.
Include every required manipulation category in training from the beginning.
Use 384 by 384 RGB inputs as the proposed configuration; its effectiveness remains unmeasured.
Retain subtype labels for reporting: brightness, resize, recompression, copy-move, splice, inpainting, face morph, and full generation.
Map these classes to the existing manifest labels `real` and `fake` for backend evaluation.
These labels describe the declared editing policy, not whether the depicted event is true.

Train one classifier jointly across the complete dataset and export one checkpoint through the existing ONNX interface.
It predicts an overall score; it does not identify the edited region or reliably name the editing method.
Small local alterations can disappear during resizing.
Measure this limitation explicitly before accepting the model's local-edit coverage.
Use subtype-balanced sampling so fully generated images do not dominate training over subtle edits or face morphs.
One joint model does not imply one training attempt will satisfy every target.
Accept the checkpoint only against the complete held-out subtype evaluation, with uncertainty handling and calibration.

No architecture receives a promised accuracy score before measurement.

## Data comes first

1. Collect camera-original files with documented provenance and permitted training use.
2. Produce controlled brightness, resizing, and recompression variants from those originals.
3. Include manually verified splices, copy-move edits, inpainting, face morphs, and fully generated images.
4. Keep each original and every derivative in the same split.
5. Keep both donors of a splice or morph out of other splits.
6. Keep face identities separate across splits; linked identities may require grouping connected donor sets together.
7. Reserve unseen manipulation tools, generator families, and an external dataset for final generalization checks.
8. Check class and subtype coverage after splitting; the current hash splitter does not enforce stratification.

Manifest columns already supported: `path,label,media_type,source,generator,transform`.
Additional training metadata can record `manipulation_type`, `source_dataset`, and `mask_path`.
The current evaluation runner ignores those extra fields; report their slices in the training notebook initially.
Use `source` for an origin group, not simply a dataset name.

Do not teach the network that JPEG files are real and PNG files are fake.
Balance encoding and resolution distributions across classes where the task permits.
For controlled resize and recompression detection, include diverse original resolutions and camera encodings to prevent trivial shortcuts.
Under the requested policy, brightness and recompression are positive edit examples, not label-preserving augmentation for original images.
Fixed tensor resizing is model preprocessing; it does not establish whether an earlier resize occurred.
Measure how much that preprocessing destroys the evidence being sought.

Research candidates, subject to their original terms:

| Purpose | Candidate | Important limit |
|---|---|---|
| Splicing and other manipulations | [IMD2020 paper](https://openaccess.thecvf.com/content_WACVW_2020/papers/w4/Novozamsky_IMD2020_A_Large-Scale_Annotated_Dataset_Tailored_for_Detecting_Manipulated_Images_WACVW_2020_paper.pdf) and [NIST OpenMFC](https://mfc.nist.gov/) | Verify access, image provenance, masks, and permitted uses before selection. |
| Full AI generation | [GenImage](https://github.com/GenImage-Dataset/GenImage) | [Dataset terms](https://github.com/GenImage-Dataset/GenImage/blob/main/License) restrict commercial use. |
| Face morphs | [Idiap FFHQ-Morphs](https://www2.idiap.ch/fr/dataset/ffhq-morphs) | Its published terms include noncommercial restrictions. |
| Localization comparison | [TruFor](https://github.com/grip-unina/TruFor) | Its published software license limits use to informational and nonprofit purposes. |

A research dataset is not automatically suitable for a commercial product.
The confirmed research purpose aligns with the candidates' stated noncommercial scope; attribution and other terms still apply.
Dataset selection remains unresolved; no downloads occur.

## Kaggle two-T4 sequence

1. Select GPU T4 x2 in the Kaggle session and inspect `nvidia-smi`, CUDA availability, and the installed PyTorch version.
2. Confirm that two devices are visible before launching a distributed job.
3. Check one forward pass, backward pass, and optimizer step on a small subset using one GPU.
4. Use PyTorch DistributedDataParallel with one process per GPU and a distributed sampler for full training.
5. Start ConvNeXt-Tiny at 384 by 384, with eight images per GPU and two gradient accumulation steps.
6. This gives an effective batch of 32 images: eight times two GPUs times two accumulation steps.
7. Use FP16 autocast with gradient scaling; measure memory before increasing batch size.
8. Fine-tune the classification head, then unfreeze the backbone at a lower learning rate.
9. Save weights, optimizer and scaler states, random states, label mapping, preprocessing, and split identifiers.
10. Save validation predictions for each subtype, source dataset, generator, and edit strength.
11. Export the selected checkpoint on CPU as float32 ONNX and compare its predictions with PyTorch.

The batch size is a proposed starting point; actual memory and throughput remain unmeasured.
Each T4 has 16 GB of memory. Data parallelism keeps a model replica on each GPU; memory is not one pooled 32 GB allocation.
Use the native PyTorch CUDA stack already provided by Kaggle where compatible.
GPU availability, session duration, and remaining quota need checking in the actual account.
No Kaggle session is connected or executed here.

## Evaluation and release conditions

Measure classifier precision/recall, ROC-AUC, and confusion matrices for every manipulation subtype.
Include tiny edits, weak brightness changes, repeated JPEG saves, unseen tools, and difficult camera-original negatives.
Report uncertainty intervals and sample counts; a single overall accuracy can hide a failed subtype.
Tune model selection, fusion, calibration, and decision thresholds on separate development partitions where practical.
Keep the final test set untouched until those choices are fixed.

Evaluate the complete backend after standalone classifier evaluation.
Report false approvals, false alarms, manual-review rate, calibration, and CPU p95 latency.
A low false-approval rate achieved by reviewing everything is not useful detection.
Retain `MANUAL_REVIEW` when evidence is weak; do not treat a softmax maximum as measured reliability.
Resolve optimistic heuristic evidence before relying on automatic approvals.

Export `detector.onnx` with companion `detector.json`.
Use two outputs in the declared order, such as `[camera_original, altered_or_generated]`, with `real_index=0`.
Record input dimensions, normalization, model version, and a validation-supported signal weight in the sidecar.
Test corrupt inputs, inference failures, preprocessing parity, class order, and model hash/version recording before integration.
ONNX export compatibility and CPU latency are unverified until that artifact exists.

## References checked

- [Torchvision ConvNeXt-Tiny](https://docs.pytorch.org/vision/main/models/generated/torchvision.models.convnext_tiny.html): architecture and pretrained weights.
- [NVIDIA T4 specifications](https://www.nvidia.com/en-us/data-center/tesla-t4/): 16 GB memory and FP16 support.
- [PyTorch DistributedDataParallel](https://docs.pytorch.org/tutorials/intermediate/ddp_tutorial.html): distributed training across GPUs.
- The TPU references below record the initial assessment; the active training proposal now uses CUDA GPUs.
- [Kaggle TPU announcement](https://www.kaggle.com/discussions/product-announcements/607202): accelerator update.
- [PyTorch/XLA deprecation notice](https://docs.pytorch.org/xla/release/r2.8/learn/pytorch-on-xla-devices.html): migration direction.
- [Introducing TorchTPU](https://pytorch.org/blog/introducing-torchtpu/): native PyTorch backend.
- [TorchTPU precision](https://torchtpu.readthedocs.io/en/latest/numerical_precision/): precision behavior.
- [Fake or JPEG?](https://arxiv.org/abs/2403.17608): compression and resolution biases in generated-image detection datasets.

Kaggle's general documentation pages return no readable content through the web tool.
No account quota, exact notebook image, training speed, accuracy, or production readiness is verified.
