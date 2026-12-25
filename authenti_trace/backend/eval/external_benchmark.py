"""Benchmark the installed image model and the whole app on public images that V1 and V3 never train on.

Usage (from backend/, needs requirements-dev.txt and pyarrow; downloads about 0.4 GB once):
    python -m eval.external_benchmark prepare
    python -m eval.run_eval --manifest eval/data/external/manifest.csv --split test --out eval/results/external.json
    python -m eval.external_benchmark report eval/results/external.json

Final reporting only. Never tune a model, threshold or weight on these images.
"""
import csv
import io
import json
import os
import random
import sys
from pathlib import Path

import numpy as np
from PIL import Image

from app.signals.onnx_detector import DEFAULT_MODEL_PATH
from training import v3
from training.automatic import fetch
from training.evaluation import _auc, action, wilson_upper

ROOT = Path(__file__).parent / "data" / "external"
SOURCES = {"columbia_splicing": "ThaneJoss/Columbia", "coverage_copy_move": "ThaneJoss/COVERAGE"}
# The test shard. V3 uses the train shard for its own final test.
SWAPS = [v3.SWAP, "bef3ff0a292a73d3b6fdfe9d0f3acad2c454a8bd", "data/face_test.parquet", 0,
         "659f1ba1ab490521a6ba2b73d604635276ea4ddc26de96dc2898003445439cf6"]
SWAP_SAMPLE = 200  # fakes only, so keep them from dominating the totals


def load(spec):
    import pyarrow.parquet as pq
    return pq.read_table(fetch(spec, ROOT)).to_pylist()


def prepare():
    ROOT.mkdir(parents=True, exist_ok=True)
    items = []
    for name, repo in SOURCES.items():
        spec = next(s for s in v3.EXTRA if s[0] == repo)
        items += [(name, r["label"], r["image"]["bytes"]) for r in load(spec)]
    items += [("face_swap", 1, r["image"]) for r in random.Random(1337).sample(load(SWAPS), SWAP_SAMPLE)]
    rows = []
    for i, (name, label, data) in enumerate(items):
        with Image.open(io.BytesIO(data)) as im:
            clean, suffix = im.convert("RGB"), {"JPEG": "jpg", "PNG": "png"}[im.format]
        original, reshared = ROOT / f"{name}-{i}.{suffix}", ROOT / f"{name}-{i}-reshared.jpg"
        original.write_bytes(data)
        # Shrink and save as JPEG twice, as a chat app might. The same settings as the V3 stress test.
        v3.stress(clean, "reshare").save(reshared, "JPEG", quality=95)
        for path, transform in ((original, "clean"), (reshared, "reshared")):
            rows.append(dict(path=path.name, label="fake" if label else "real", media_type="image", source=f"{name}-{i}",
                             generator=name, transform=transform, split="test"))
    with (ROOT / "manifest.csv").open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, rows[0])
        writer.writeheader()
        writer.writerows(rows)
    print(len(rows), "images ready in", ROOT)


def share(flags):
    return round(float(np.mean(flags)), 4) if len(flags) else None


def measure(rows, policy):
    if any("ModelSignal" not in r["signals"] for r in rows):
        raise ValueError("ModelSignal is missing. Install a model in backend/models and run the evaluation again.")
    y = np.array([r["label"] == "fake" for r in rows])
    p = np.array([r["signals"]["ModelSignal"]["score"] / 100 for r in rows])
    model = np.array([action(float(v), policy) for v in p])
    app = np.array([r["action"] for r in rows])
    real, fake = ~y, y
    return {
        "real_n": int(real.sum()), "fake_n": int(fake.sum()),
        "model": {"roc_auc": _auc(y.astype(int), 1 - p), "fakes_caught_at_half": share(p[fake] < .5),
                  "real_called_fake_at_half": share(p[real] < .5), "fakes_approved": share(model[fake] == "APPROVE"),
                  "real_flagged": share(model[real] == "FLAG"), "real_approved": share(model[real] == "APPROVE"),
                  "sent_to_review": share(model == "MANUAL_REVIEW")},
        "app": {"fakes_approved": share(app[fake] == "APPROVE"),
                "fakes_approved_upper95": round(wilson_upper(int((app[fake] == "APPROVE").sum()), int(fake.sum())), 4) if fake.any() else None,
                "real_flagged": share(np.isin(app[real], ["FLAG", "RESTRICT"])), "real_approved": share(app[real] == "APPROVE"),
                "sent_to_review": share(app == "MANUAL_REVIEW")},
    }


def report(rows, policy):
    out = {}
    for transform in sorted({r["transform"] for r in rows}):
        part = [r for r in rows if r["transform"] == transform]
        out[transform] = {"all": measure(part, policy)}
        for name in sorted({r["generator"] for r in part}):
            out[transform][name] = measure([r for r in part if r["generator"] == name], policy)
    return out


if __name__ == "__main__":
    if sys.argv[1:] == ["prepare"]:
        prepare()
    elif len(sys.argv) == 3 and sys.argv[1] == "report":
        model = Path(os.getenv("IMAGE_MODEL_PATH") or DEFAULT_MODEL_PATH)  # the same choice as the app
        sidecar = json.loads(model.with_suffix(".json").read_text())
        data = json.loads(Path(sys.argv[2]).read_text())
        print(json.dumps({"model": sidecar["version"], "latency_s": data["summary"]["latency_s"],
                          **report(data["rows"], sidecar["decision_policy"])}, indent=1))
    else:
        raise SystemExit(__doc__)
