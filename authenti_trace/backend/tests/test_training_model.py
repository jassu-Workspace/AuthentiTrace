"""Exercise real training math and exported inference, using CPU locally."""
import json

import numpy as np
import pytest
from PIL import Image


def test_classifier_parameter_count_and_backward():
    torch = pytest.importorskip("torch")
    from training.model import build_model
    torch.set_num_threads(2)
    model = build_model(pretrained=False)
    assert sum(p.numel() for p in model.parameters()) == 27_821_666
    outputs = model(torch.randn(2, 3, 32, 32))
    assert tuple(outputs.shape) == (2, 2)
    torch.nn.functional.cross_entropy(outputs, torch.tensor([0, 1])).backward()
    assert torch.isfinite(model.classifier[-1].weight.grad).all()


def test_preprocessing_matches_authentitrace_pillow_contract(tmp_path):
    pytest.importorskip("torch")
    from training.model import preprocess
    path = tmp_path / "x.png"
    Image.new("RGB", (9, 13), (255, 0, 128)).save(path)
    actual = preprocess(path, 32).numpy()
    assert actual.shape == (3, 32, 32)
    np.testing.assert_allclose(actual[:, 0, 0], [2.2489083, -2.0357143, 0.4264926], atol=1e-5)


def test_balanced_sampler_partitions_one_global_sequence():
    pytest.importorskip("torch")
    from training.model import JointSampler
    rows = [{"subtype": "original"}] * 100 + [{"subtype": "splicing"}] * 3 + [{"subtype": "face_morph"}] * 3
    a = JointSampler(rows, 0, 2, 8, 2, seed=7)
    b = JointSampler(rows, 1, 2, 8, 2, seed=7)
    first, second = list(a), list(b)
    assert len(first) == len(second) and len(first) % 16 == 0
    combined = [rows[i]["subtype"] for i in first + second]
    assert 0.3 <= combined.count("original") / len(combined) <= 0.7
    assert "splicing" in combined and "face_morph" in combined
    a.set_epoch(1)
    assert list(a) != first


def test_resume_rejects_different_dataset_or_training_configuration():
    pytest.importorskip("torch")
    from training.train import validate_resume
    config = {"seed": 1, "input_size": 32, "epochs": 2, "batch_per_gpu": 1, "accumulation": 1, "learning_rate": 0.001}
    with pytest.raises(ValueError, match="dataset"):
        validate_resume({"dataset_digest": "old", "config": config, "world_size": 2}, "new", config, 2)
    with pytest.raises(ValueError, match="configuration"):
        validate_resume({"dataset_digest": "same", "config": config, "world_size": 2}, "same",
                        {**config, "input_size": 64}, 2)


def test_export_two_class_calibration_parity(tmp_path):
    torch = pytest.importorskip("torch")
    pytest.importorskip("onnxruntime")
    pytest.importorskip("onnx")
    from training.export import export_onnx
    from training.evaluation import probabilities
    model = torch.nn.Sequential(torch.nn.AdaptiveAvgPool2d(1), torch.nn.Flatten(), torch.nn.Linear(3, 2)).eval()
    sample = np.random.default_rng(3).normal(size=(3, 3, 32, 32)).astype(np.float32)
    result = export_onnx(model, tmp_path / "detector.onnx", sample, temperature=2.0,
                         metadata={"version": "test", "input_size": [32, 32]})
    assert result["parity_max_abs_error"] < 1e-5
    import onnxruntime as ort
    session = ort.InferenceSession(str(tmp_path / "detector.onnx"), providers=["CPUExecutionProvider"])
    actual = session.run(None, {"image": sample})[0]
    expected = probabilities(model(torch.from_numpy(sample)).detach().numpy(), 2.0)
    np.testing.assert_allclose(actual, expected, atol=1e-5)
    sidecar = json.loads((tmp_path / "detector.json").read_text())
    assert sidecar["real_index"] == 0 and sidecar["output_kind"] == "probabilities"


def test_training_config_rejects_zero_batches_and_unbounded_dimensions():
    pytest.importorskip("torch")
    from training.train import validate_config
    with pytest.raises(ValueError, match="batch_per_gpu"):
        validate_config({"batch_per_gpu": 0})
    with pytest.raises(ValueError, match="input_size"):
        validate_config({"input_size": 100000})


def test_complete_cpu_training_checkpoint_resume_and_convnext_export(tmp_path):
    torch = pytest.importorskip("torch")
    pytest.importorskip("onnxruntime")
    from training.data import SUBTYPES, validate_rows
    from training.train import run, load_checkpoint
    from training.finish import finish
    torch.set_num_threads(2)
    rows = []
    for split in ("train", "val", "calibration", "test"):
        for index, subtype in enumerate(SUBTYPES):
            path = tmp_path / f"{split}-{subtype}.png"
            Image.fromarray(np.random.default_rng(index + len(rows)).integers(0, 256, (32, 32, 3), dtype=np.uint8)).save(path)
            rows.append({"path": str(path), "label": int(subtype != "original"), "subtype": subtype,
                         "source": "explicit-cpu-smoke", "lineage": [path.stem], "group": path.stem,
                         "split": split, "generator": "smoke"})
    rows = validate_rows(rows)
    manifest = tmp_path / "manifest.json"
    manifest.write_text(json.dumps(rows))
    config = {"input_size": 32, "epochs": 1, "batch_per_gpu": 4, "accumulation": 1,
              "num_workers": 0, "minimum_per_subtype_split": 1, "pretrained": False, "require_two_gpus": False}
    run(config, rows, tmp_path / "checkpoints", cpu_smoke=True)
    checkpoint = tmp_path / "checkpoints" / "last.pt"
    state = load_checkpoint(checkpoint)
    assert state["epoch"] == 0 and state["cpu_smoke"] is True
    run(config, rows, tmp_path / "checkpoints", resume=checkpoint, cpu_smoke=True)
    sidecar = finish(tmp_path / "checkpoints" / "best.pt", manifest, tmp_path / "artifacts")
    assert sidecar["release_status"] == "experimental" and sidecar["quality_gate_passed"] is False
    assert sidecar["parity_max_abs_error"] < 1e-4
