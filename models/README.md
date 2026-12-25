# Image forensics models

Research models that estimate whether one image is real or altered. **Neither model is reliable on unseen images. Do not use them for decisions.**

## Method
| Item | V1 | V3 |
|---|---|---|
| Algorithm | Vision Transformer (ViT-L/32), supervised transfer learning | Same network, fine-tuned from V1 |
| Network | First 23 of 24 encoder blocks, 293,128,194 parameters | Same |
| Starting weights | ImageNet-1K (torchvision) | V1 |
| Input | 512 × 512 RGB, 32-pixel patches | Same |
| Output | Two classes: real, altered or generated | Same |
| Loss | Weighted cross-entropy | Weighted cross-entropy, label smoothing 0.05 |
| Optimizer | AdamW, learning rate 1e-5, weight decay 0.05 | AdamW, 1e-6 (body) and 2e-5 (head), weight decay 0.02 |
| Schedule | Cosine decay, 3 epochs | 10% warm-up then cosine decay, 2 epochs |
| Calibration | Temperature scaling | Platt scaling |
| Hardware | 2 × NVIDIA T4 on Kaggle, mixed precision, distributed data parallel | Same |
| Images | 200,000 (about 140,000 for training) | 189,417 (159,095 for training) |
| Format | ONNX | ONNX |

V1 treats resized, brightened and compressed photos as altered. V3 treats them as real.

## Results
ROC-AUC: 0.5 is a coin flip, 1.0 is perfect.

| Test | V1 | V3 |
|---|---:|---:|
| Own test or validation images, ROC-AUC | 0.965 | 0.995 |
| Columbia splicing (unseen source), ROC-AUC | 0.46 | 0.69 |
| COVERAGE copy-move (unseen source), ROC-AUC | 0.50 | 0.51 |
| NIST16 edits (unseen source), ROC-AUC | not measured | 0.55 |

The high scores on familiar sources do not carry over to unseen sources. Both models learned dataset patterns.
Full results and limits: [baseline.md](../authenti_trace/docs/plan/baseline.md).

## Files
| Path | In git | Content |
|---|---|---|
| `v1/`, `v3/` `*.json` | Yes | Settings, data counts, thresholds and test reports |
| `detector.onnx` (1.2 GB each) | No | Model weights |
| `*.zip` (1.2 GB each) | No | Original Kaggle bundles |
| `donors.json` | No | Source file records |

The weights are too large for a normal git repository. Check `detector.json` for the SHA-256 of each `detector.onnx`.
The first training run is V1. The V2 notebook was prepared, but no V2 result is recorded.

## Data terms
Training used public research datasets, including MS COCO, SDXL, IMD2020, 140k Real and Fake Faces, CASIA v1, MagicBrush and RealVisXL.
Some sources limit use to research. Check every source's terms before you publish or reuse the weights.
