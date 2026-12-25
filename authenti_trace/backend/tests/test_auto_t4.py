import hashlib
import json

import numpy as np
import pytest
from PIL import Image


def test_vit_contract_and_budget():
    torch = pytest.importorskip("torch")
    from training.model import build_model
    from training.train import validate_config, stop_for_budget
    with torch.device("meta"):
        model = build_model(False, "vit_l32_23")
        assert 200_000_000 < sum(p.numel() for p in model.parameters() if p.requires_grad) < 300_000_000
        assert model(torch.empty(2, 3, 512, 512)).shape == (2, 2)
    with pytest.raises(ValueError):
        validate_config({"architecture": "vit_l32_23", "input_size": 384})
    assert stop_for_budget(5000, 4000, 900)
    assert not stop_for_budget(5000, 3000, 900)


def test_auto_donors_and_integrity(tmp_path):
    pytest.importorskip("cv2")
    from training.automatic import derivatives, verified
    from training.data import _record, validate_rows, assign_splits, SUBTYPES
    items = []
    for i in range(2):
        path = tmp_path / f"{i}.png"
        Image.fromarray(np.random.default_rng(i).integers(0, 256, (128, 128, 3), dtype=np.uint8)).save(path)
        items.append(_record(path, "original", "faces", [str(i)]))
    assert verified(path, hashlib.sha256(path.read_bytes()).hexdigest())
    assert not verified(path, "0"*64)
    rows = assign_splits(validate_rows(items + derivatives(items, tmp_path, 42, faces=True)))
    assert {r["subtype"] for r in rows} == set(SUBTYPES) - {"ai_generated"}
    assert len({r["group"] for r in rows}) == 1
    for row in rows:
        if row["subtype"] in ("face_swap", "face_morph", "splicing"):
            assert row["lineage"] == ["0", "1"]
            assert row["source"].startswith("synthetic:")


def test_generated_notebook_matches(tmp_path):
    from pathlib import Path
    from training.build_notebook import build
    nb = build(tmp_path / "test.ipynb")
    assert nb.read_bytes() == (Path(__file__).parents[3] / 'notebooks/AuthentiTrace_T4x2.ipynb').read_bytes()
    source = "".join("".join(c["source"]) for c in json.loads(nb.read_text())["cells"] if not c["metadata"])
    assert "training.automatic" in source and "vit_l32_23" in source and "--nproc_per_node=2" in source


def test_shard_integrity_retry_and_cache(tmp_path, monkeypatch):
    requests = pytest.importorskip("requests")
    from training import automatic
    data = b"verified-shard"
    spec = ("owner/dataset", "1" * 40, 0, 1, hashlib.sha256(data).hexdigest())
    downloads = []

    class Reply:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def raise_for_status(self):
            pass

        def iter_content(self, size):
            yield b"broken" if len(downloads) == 1 else data

    def get(url, **kwargs):
        downloads.append(url)
        return Reply()

    monkeypatch.setattr(automatic.time, "sleep", lambda n: None)
    monkeypatch.setattr(requests, "get", get)
    assert automatic.fetch(spec, tmp_path).read_bytes() == data
    assert automatic.fetch(spec, tmp_path).read_bytes() == data
    assert len(downloads) == 2
    assert not list(tmp_path.glob("*.part"))


def test_parquet_mapping_and_duplicate_filter(tmp_path, monkeypatch):
    import io
    pa = pytest.importorskip("pyarrow")
    pq = pytest.importorskip("pyarrow.parquet")
    from training import automatic
    paths = {}
    for idx, repo in enumerate((automatic.COCO, automatic.SDXL, automatic.FACES)):
        records = []
        for i in (0, 0, 1, 2):
            buf = io.BytesIO()
            Image.new("RGB", (96, 112), (25 * idx, i, 80)).save(buf, "PNG")
            item = {"image": {"bytes": buf.getvalue()}}
            if repo == automatic.FACES:
                item.update(label=int(i == 2), generator=int(i == 2))
            records.append(item)
        paths[repo] = tmp_path / f"{idx}.parquet"
        pq.write_table(pa.Table.from_pylist(records), paths[repo])
    monkeypatch.setattr(automatic, "fetch", lambda spec, root: paths[spec[0]])
    pools = automatic.sources(tmp_path, 1)
    assert len(pools["faces"]) == 2
    assert pools["stylegan"][0]["label"] == pools["sdxl"][0]["label"] == 1
    assert pools["coco"][0]["label"] == pools["faces"][0]["label"] == 0
    assert len({r["lineage"][0] for pool in pools.values() for r in pool}) == 5


def test_partial_epoch_reports_processed_loss(tmp_path, monkeypatch):
    torch = pytest.importorskip("torch")
    from training import train
    from training.data import SUBTYPES, digest_file
    path = tmp_path / "image.png"
    Image.new("RGB", (32, 32), (20, 40, 60)).save(path)
    rows = [{"split": split, "subtype": kind, "label": int(kind != "original"),
             "path": str(path), "sha256": digest_file(path), "source": "test", "lineage": ["test"]}
            for split in ("train", "val", "calibration", "test") for kind in SUBTYPES]
    model = torch.nn.Sequential(torch.nn.AdaptiveAvgPool2d(1), torch.nn.Flatten(), torch.nn.Linear(3, 2))
    for param in model.parameters():
        torch.nn.init.zeros_(param)
    monkeypatch.setattr(train, "build_model", lambda *args: model)
    monkeypatch.setenv("AUTHENTITRACE_TRAIN_UNTIL", "1")
    config = {"input_size": 32, "epochs": 3, "batch_per_gpu": 1, "accumulation": 1, "learning_rate": 1e-12,
              "num_workers": 0, "minimum_per_subtype_split": 1, "pretrained": False, "require_two_gpus": False}
    train.run(config, rows, tmp_path, cpu_smoke=True)
    history = json.loads((tmp_path / "history.json").read_text())
    assert len(history) == 1 and history[0]["partial_epoch"] and history[0]["processed"] == 10
    assert history[0]["train_loss"] == pytest.approx(np.log(2), abs=1e-5)


def test_large_sample_counts_and_paths():
    from training.automatic import TARGETS, SHARDS, IMD, shard_url, expected_size
    assert expected_size(TARGETS) == 200_000
    assert TARGETS["tampered"] == 1800 and TARGETS["imd_real"] == 200
    specs = [s for s in SHARDS if s[0] == IMD]
    assert len(specs) == 8
    assert shard_url(specs[0]).endswith("/imd2020/parquet/full-00000-of-00008.parquet")
    assert len({s[-1] for s in SHARDS}) == len(SHARDS)


def test_each_training_example_seen_in_full_epoch():
    pytest.importorskip("torch")
    from training.model import JointSampler
    rows = [{"subtype": "original"}] * 17 + [{"subtype": "face_morph"}] * 101
    a, b = [JointSampler(rows, rank, 2, 4, 4, cover_all=True) for rank in range(2)]
    assert set(a) | set(b) == set(range(len(rows)))
    assert len(a) == len(b) == 64


def test_real_edit_grouping():
    from training.automatic import imd_label
    sample = {"filename_source_id": "abc", "label": 1, "manipulation": "tampered"}
    assert imd_label(sample) == ("tampered", "imd:abc")
    with pytest.raises(ValueError):
        imd_label(dict(sample, label=0))
