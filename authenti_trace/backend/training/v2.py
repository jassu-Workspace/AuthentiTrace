"""Transfer V1 weights while retaining the original data partitions."""
from collections import Counter
from pathlib import Path

import numpy as np

from training.automatic import IMD
from training.evaluation import probabilities


def find_parent(root):
    paths = sorted(p for p in Path(root).rglob("best.pt")
                   if p.is_file() and p.with_suffix(".pt.sha256").is_file())
    if len(paths) != 1:
        raise ValueError("Attach exactly one trusted V1 best.pt with best.pt.sha256 as a Kaggle input.")
    return paths[0]


def initialize(model, path, digest):
    from training.train import load_checkpoint
    path = Path(path)
    state = load_checkpoint(path)
    cfg = state["config"]
    if state.get("cpu_smoke") is not False or cfg.get("v2") or (
            cfg["architecture"], cfg["input_size"]) != ("vit_l32_23", 512):
        raise ValueError("Expected a V1 ViT-L/32 512 checkpoint from GPU training")
    if state["dataset_digest"] != digest:
        raise ValueError("V1 dataset mismatch. Restore the V1 data and library versions before fine-tuning.")
    model.load_state_dict(state["model"], strict=True)
    return {"sha256": path.with_suffix(".pt.sha256").read_text().strip(), "epoch": state["epoch"]}


def focus(rows):
    """Keep all base examples. Add on-the-fly edits and distribute rare-source loss across batches."""
    out = list(rows)
    factors = (.75, .84, .90, .94, .97, 1.03, 1.06, 1.10, 1.16, 1.25)
    for r in rows:
        if r["split"] != "train":
            raise ValueError("Focus examples require training rows only")
        if r["source"] == IMD:
            out.extend([r] * (7 if r["label"] == 0 else 1))
        elif r["label"] == 0:
            factor = factors[int(r["pixel_sha256"][:8], 16) % len(factors)]
            out.append({**r, "brightness_factor": factor, "label": 1, "subtype": "brightness"})
    return out


def focus_weights(rows):
    import torch

    def category(r):
        return "imd_original" if r["source"] == IMD and r["label"] == 0 else r["subtype"]

    categories = [category(r) for r in rows]
    counts = Counter(categories)
    mass = {"original": .39, "imd_original": .05, "real_world_edit": .05, "brightness": .16}
    others = counts.keys() - mass.keys()
    if not others or not mass.keys() <= counts.keys():
        raise ValueError("V2 needs IMD originals and edits, brightness controls and general examples")
    mass.update({k: .35 / len(others) for k in others})
    return torch.tensor([len(rows) * mass[k] / counts[k] for k in categories], dtype=torch.float32)


def validation_summary(logits, rows):
    from training.train import validation_loss
    if any(r["split"] != "val" for r in rows):
        raise ValueError("Checkpoint selection requires validation only")
    p = probabilities(logits)
    labels = np.array([r["label"] for r in rows])
    losses = -np.log(np.clip(p[np.arange(len(rows)), labels], 1e-12, 1))
    imd = np.array([r["source"] == IMD for r in rows])
    masks = [np.array([r["subtype"] == "brightness" for r in rows]), imd & (labels == 0), imd & (labels == 1)]
    if not all(m.any() for m in masks):
        raise ValueError("Validation needs brightness and both IMD classes")
    macro = validation_loss(logits, rows)
    bright, real, edit = [float(losses[m].mean()) for m in masks]
    return {"selection_loss": .6 * macro + .2 * bright + .1 * (real + edit),
            "macro_nll": macro, "brightness_nll": bright, "imd_balanced_nll": (real + edit) / 2,
            "brightness_recall": float((p[masks[0], 0] < .5).mean()),
            "imd_balanced_accuracy": float(((p[masks[1], 0] >= .5).mean() + (p[masks[2], 0] < .5).mean()) / 2)}
