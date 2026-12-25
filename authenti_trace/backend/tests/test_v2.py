import json
from pathlib import Path

import numpy as np
import pytest


def test_parent_integrity_and_strict_loading(tmp_path):
    torch = pytest.importorskip("torch")
    from training.v2 import find_parent, initialize
    from training.train import save_checkpoint
    source = torch.nn.Linear(2, 2)
    model = torch.nn.Linear(2, 2)
    path = tmp_path / "best.pt"
    with pytest.raises(ValueError):
        find_parent(tmp_path)
    state = dict(model=source.state_dict(), config=dict(architecture="vit_l32_23", input_size=512),
                 dataset_digest="data", cpu_smoke=False, epoch=1, optimizer={"fake": 3})
    save_checkpoint(path, state)
    assert find_parent(tmp_path) == path
    with pytest.raises(ValueError, match="dataset"):
        initialize(model, path, "changed")
    meta = initialize(model, path, "data")
    assert meta["epoch"] == 1 and "optimizer" not in meta
    assert torch.equal(source.weight, model.weight)
    with pytest.raises(RuntimeError):
        initialize(torch.nn.Linear(3, 2), path, "data")
    save_checkpoint(path, {**state, "cpu_smoke": True})
    with pytest.raises(ValueError):
        initialize(model, path, "data")
    path.write_bytes(b"changed")
    with pytest.raises(ValueError, match="integrity"):
        initialize(model, path, "data")


def test_targeted_examples_and_weights(tmp_path):
    pytest.importorskip("torch")
    from PIL import Image
    from training.v2 import focus, focus_weights
    from training.model import Images
    from training.automatic import IMD
    path = tmp_path / 'base.png'
    Image.new("RGB", (32, 32), (100, 100, 100)).save(path)
    rows = [dict(source=source, subtype=kind, label=int(kind!="original"), path=str(path),
                 pixel_sha256=f"{i:064x}", split="train") for i,(source,kind) in enumerate([
                     ("base","original"), ("base","brightness"), (IMD,"original"), (IMD,"real_world_edit"),
                     ("base","ai_generated")])]
    out = focus(rows)
    assert len(rows) == 5 and len(out) > 5
    weights = focus_weights(out)
    assert weights.mean().item() == pytest.approx(1)
    assert sum(w for w,r in zip(weights,out) if r["source"] == IMD and r["label"] == 0) == pytest.approx(
        sum(w for w,r in zip(weights,out) if r["source"] == IMD and r["label"] == 1))
    i = next(i for i,r in enumerate(out) if "brightness_factor" in r)
    ds = Images(out,32)
    assert ds[i][1] == 1 and not ds[i][0].equal(ds[0][0])
    with pytest.raises(ValueError):
        focus(rows + [dict(rows[0], split="test")])


def test_calibration_handles_prior_shift_and_onnx(tmp_path):
    from training.evaluation import probabilities, fit_platt
    logits = np.zeros((100,2))
    labels = np.array([0]*20+[1]*80)
    with pytest.raises(ValueError):
        fit_platt(logits, labels, split="test")
    t,b = fit_platt(logits, labels, split="calibration")
    assert probabilities(logits, t, b)[0,0] == pytest.approx(.2, abs=.002)
    torch = pytest.importorskip("torch")
    pytest.importorskip("onnx")
    ort = pytest.importorskip("onnxruntime")
    from training.export import export_onnx
    model = torch.nn.Sequential(torch.nn.AdaptiveAvgPool2d(1), torch.nn.Flatten(), torch.nn.Linear(3,2))
    samples = np.random.default_rng(1).normal(size=(3,3,32,32)).astype('float32')
    path = tmp_path / "v2.onnx"
    export_onnx(model, path, samples, temperature=t, bias=b, metadata={})
    actual = ort.InferenceSession(str(path)).run(None, {"image":samples})[0]
    expected = probabilities(model(torch.from_numpy(samples)).detach().numpy(), t, b)
    np.testing.assert_allclose(actual, expected, atol=1e-5)


def test_v2_notebook(tmp_path):
    from training.build_notebook import build
    path = build(tmp_path / "v2.ipynb", v2=True)
    assert path.read_bytes() == (Path(__file__).parents[3]/"notebooks/AuthentiTrace_V2_T4x2.ipynb").read_bytes()
    code = []
    for cell in json.loads(path.read_text())["cells"]:
        if cell["cell_type"] == "code":
            text = "".join(cell["source"])
            compile(text, "cell", "exec")
            if not cell["metadata"]:
                code.append(text)
    source = "\n".join(code)
    assert "--init-from" in source and "find_parent" in source and "authentitrace-v2-run" in source
    assert "--resume" not in source


def test_v2_training_selection_calibration_and_export(tmp_path, monkeypatch):
    torch = pytest.importorskip("torch")
    pytest.importorskip("onnxruntime")
    pytest.importorskip("onnx")
    from PIL import Image
    from training import model, train, finish
    from training.automatic import IMD
    from training.data import SUBTYPES, validate_rows, manifest_digest

    def lightweight(*args, **kwargs):
        return torch.nn.Sequential(torch.nn.AdaptiveAvgPool2d(1), torch.nn.Flatten(), torch.nn.Linear(3, 2))

    monkeypatch.setattr(train, "build_model", lightweight)
    monkeypatch.setattr(model, "build_model", lightweight)
    monkeypatch.setattr(torch.cuda, "is_available", lambda: False)
    rng = np.random.default_rng(7)
    rows = []
    for split in ("train", "val", "calibration", "test"):
        for category in (*SUBTYPES, "real_world_edit", "imd_original"):
            path = tmp_path / f"{split}-{category}.png"
            Image.fromarray(rng.integers(0, 256, (32, 32, 3), dtype=np.uint8)).save(path)
            subtype = "original" if category == "imd_original" else category
            rows.append(dict(path=str(path), split=split, group=path.stem, lineage=[path.stem], subtype=subtype,
                             label=int(subtype != "original"),
                             source=IMD if category in ("real_world_edit", "imd_original") else "other"))
    rows = validate_rows(rows)
    path = tmp_path / "manifest.json"
    path.write_text(json.dumps(rows))
    parent = tmp_path / "best.pt"
    cfg = dict(architecture="vit_l32_23", input_size=512)
    train.save_checkpoint(parent, dict(config=cfg, model=lightweight().state_dict(), epoch=1, cpu_smoke=False,
                                       optimizer={"invalid": True}, dataset_digest=manifest_digest(rows)))
    cfg.update(v2=True, pretrained=False, cover_all=True, num_workers=0, minimum_per_subtype_split=1,
               require_two_gpus=False, epochs=1, batch_per_gpu=4, accumulation=1)
    out = tmp_path / "output"
    with pytest.raises(ValueError, match="init-from"):
        train.run(cfg, rows, out, cpu_smoke=True)
    train.run(cfg, rows, out, init_from=parent, cpu_smoke=True)
    last = train.load_checkpoint(out/"last.pt")
    assert last["epoch"] == 0 and last["parent"]["epoch"] == 1
    assert last["history"][0]["processed"] == 24
    assert "invalid" not in last["optimizer"]
    chosen = train.load_checkpoint(out/"best.pt")
    assert chosen["best_loss"] <= last["parent"]["validation"]["selection_loss"]
    result = finish.finish(out/"best.pt", path, out/"artifacts")
    assert result["release_status"] == "experimental"
    assert result["version"].startswith("authentitrace-v2-")
    assert result["parity_max_abs_error"] < 1e-4
    assert np.isfinite(result["original_logit_offset"])
    report = json.loads((out/"artifacts/test-report.json").read_text())
    assert report["selected_weights"] in ("V1", "V2")
    assert report["by_source"][IMD]["n"] == 2
