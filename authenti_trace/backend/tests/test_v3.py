import pytest
import numpy as np

def test_policy():
    from training.v3 import revise
    for kind in ('brightness','resize','recompression'):
        row=dict(split='train', subtype=kind, label=1, pixel_sha256='abc')
        assert revise(row)['label']==0 and row['label']==1
        assert revise(dict(row,split='test')) is None
    assert revise(dict(row,subtype='ai_generated'))['label']==1

def test_score():
    from training.v3 import validation_summary
    rows=[dict(split='val',source='fixture',label=y,subtype=t) for y,t in [(0,'original'),(0,'brightness'),(1,'ai_generated'),(1,'real_world_edit')]]
    good=np.array([[3,0],[2,0],[0,3],[0,2]])
    assert validation_summary(good,rows)['selection_loss'] < validation_summary(-good,rows)['selection_loss']
    with pytest.raises(ValueError):
        validation_summary(good,[dict(r,split='test') for r in rows])


def test_v3_contract(tmp_path):
    import json
    from training.build_notebook import build
    from training.v3 import lr_factor, check, HOLDOUT
    assert lr_factor(9,100)==1 and lr_factor(0,100)<1 and lr_factor(100,100)==0
    cells=json.loads(build(tmp_path/'v3.ipynb',v3=True).read_text())['cells']
    for c in cells:
        if c['cell_type']=='code':
            compile(''.join(c['source']), 'cell','exec')
    rows=[]
    for split in ('train','val','calibration','test'):
        for source in HOLDOUT if split=='test' else ['base']:
            for y in (0,1):
                rows.append(dict(split=split,source=source,label=y,subtype='original' if not y else 'real_world_edit',
                                 lineage=[str(len(rows))],pixel_sha256=str(len(rows))))
    check(rows)
    rows[-1]['lineage']=rows[0]['lineage']
    with pytest.raises(ValueError):
        check(rows)


def rgb(seed, size=(64, 48)):
    from PIL import Image
    return Image.fromarray(np.random.default_rng(seed).integers(0, 256, (size[1], size[0], 3), dtype=np.uint8))


def test_v3_notebook_matches_repository_sources(tmp_path):
    from pathlib import Path
    from training.build_notebook import build
    committed = Path(__file__).parents[3] / "notebooks/AuthentiTrace_V3_T4x2.ipynb"
    assert build(tmp_path / "v3.ipynb", v3=True).read_bytes() == committed.read_bytes()


def test_no_single_photo_dominates_the_loss():
    pytest.importorskip("torch")
    from training.automatic import IMD
    from training.v3 import focus_weights
    rows = [dict(source="coco", subtype="original", label=0)] * 5000
    rows += [dict(source=IMD, subtype="original", label=0)] * 10
    rows += [dict(source="x", subtype="splicing", label=1)] * 1000
    w = focus_weights(rows).numpy()
    y = np.array([r["label"] for r in rows])
    for side in (0, 1):
        assert w[y == side].max() / w[y == side].min() <= 10.001
        assert w[y == side].sum() == pytest.approx(len(rows) / 2, rel=1e-4)


def test_tiny_validation_groups_do_not_steer_checkpoint_selection():
    from training.automatic import IMD
    from training.v3 import validation_summary
    rows = [dict(split="val", source="coco", label=0, subtype="original")] * 500
    rows += [dict(split="val", source=IMD, label=0, subtype="original")] * 5
    rows += [dict(split="val", source="x", label=1, subtype="splicing")] * 500
    good = np.array([[4., 0.]] * 505 + [[0., 4.]] * 500)
    bad = good.copy()
    bad[500:505] = [0., 4.]
    change = validation_summary(bad, rows)["selection_loss"] - validation_summary(good, rows)["selection_loss"]
    assert 0 < change < 0.05


def test_training_corruptions_never_reach_the_stress_test_settings(monkeypatch):
    import random
    from training import v3
    monkeypatch.setattr(v3, "stress", lambda *a: pytest.fail("training reuses the final stress function"))
    random.seed(1)
    np.random.seed(1)
    for i in range(80):
        assert v3.augment(rgb(i)).mode == "RGB"
    for low, high, held_out in v3.TRAIN_LIMITS.values():
        assert held_out < low or held_out > high


def test_generative_edits_are_measured_with_paired_originals():
    from training.v3 import MAGIC, category, magic_items, magic_split
    first = dict(img_id="7", turn_index=1, source_img="photo", target_img="edit")
    later = dict(img_id="7", turn_index=2, source_img="edit", target_img="edit2")
    assert [(r["image"], r["label"]) for r in magic_items(first)] == [("edit", 1), ("photo", 0)]
    assert [(r["image"], r["label"]) for r in magic_items(later)] == [("edit2", 1)]
    splits = [magic_split(str(i)) for i in range(2000)]
    assert splits.count("val") > 200 and splits.count("calibration") > 200 and splits.count("train") > 1200
    assert category(dict(source=MAGIC, label=0, subtype="original")) == "original"
    assert category(dict(source=MAGIC, label=1, subtype="real_world_edit")) == "generative_edit"


def test_related_external_images_count_as_one_evidence_group():
    from training.v3 import Near
    near = Near()
    near.add(0b1111, "test", "first")
    assert near.group(0b1110, "test") == "first"
    assert near.group(0b1110, "train") is None
    assert near.conflicts(0b1110, "train") and not near.conflicts(0b1110, "test")


def oriented(path, flag=6):
    im = rgb(3, (90, 40))
    exif = im.getexif()
    exif[274] = flag
    im.save(path, quality=100, subsampling=0, exif=exif)


def test_phone_rotation_is_applied_in_training_and_serving(tmp_path, monkeypatch):
    pytest.importorskip("torch")
    from types import SimpleNamespace
    from PIL import Image, ImageOps
    from app.signals.onnx_detector import OnnxImageDetector
    from training import automatic
    from training.model import MEAN, STD, preprocess
    path = tmp_path / "phone.jpg"
    oriented(path)
    upright = tmp_path / "upright.png"
    with Image.open(path) as im:
        ImageOps.exif_transpose(im).save(upright)
    expected = preprocess(upright, 32).numpy()
    np.testing.assert_allclose(preprocess(path, 32).numpy(), expected, atol=1e-6)
    detector = object.__new__(OnnxImageDetector)
    sent = {}
    detector.cfg = dict(input_size=[32, 32], mean=list(MEAN), std=list(STD), real_index=0)
    detector.input_name = "image"
    detector.session = SimpleNamespace(run=lambda _, feed: sent.update(feed) or [np.array([[.5, .5]])])
    detector._predict_real(str(path))
    np.testing.assert_allclose(sent["image"][0], expected, atol=1e-5)
    # V1 checksums depend on the original decoder, so only V3 sources ask for rotation.
    big = tmp_path / "big.jpg"
    im = rgb(4, (300, 200))
    exif = im.getexif()
    exif[274] = 6
    im.save(big, exif=exif)
    item = dict(image=dict(bytes=big.read_bytes()))
    assert automatic.decode(item)[0].size == (300, 200)
    assert automatic.decode(item, rotate=True)[0].size == (200, 300)


def test_serving_repeats_the_training_downscale(tmp_path):
    from types import SimpleNamespace
    from PIL import Image
    from app.signals.onnx_detector import OnnxImageDetector
    path = tmp_path / "large.png"
    image = rgb(5, (1500, 900))
    image.save(path)
    sent = {}
    detector = object.__new__(OnnxImageDetector)
    detector.cfg = dict(input_size=[64, 64], thumbnail=512, real_index=0)
    detector.input_name = "image"
    detector.session = SimpleNamespace(run=lambda _, feed: sent.update(feed) or [np.array([[.5, .5]])])
    detector._predict_real(str(path))
    image.thumbnail((512, 512))
    want = np.asarray(image.resize((64, 64), Image.Resampling.BILINEAR), dtype=np.float32) / 255
    np.testing.assert_allclose(sent["image"][0].transpose(1, 2, 0), want, atol=1e-6)


def test_interrupted_final_test_can_resume_until_the_model_is_exported(tmp_path):
    from training.finish import claim_final_test
    claim_final_test(tmp_path, "a", "data")
    claim_final_test(tmp_path, "a", "data")
    with pytest.raises(ValueError, match="already"):
        claim_final_test(tmp_path, "b", "data")
    (tmp_path / "detector.json").write_text("{}")
    with pytest.raises(ValueError, match="already"):
        claim_final_test(tmp_path, "a", "data")


def external_rows(tmp_path, n):
    from training import v3
    path = tmp_path / "x.png"
    rgb(1).save(path)
    rows = []

    def add(split, subtype, source, label, count=n):
        for i in range(count):
            key = f"{split}-{subtype}-{source}-{i}"
            rows.append(dict(path=str(path), sha256="fixed", split=split, subtype=subtype, source=source, label=label,
                             lineage=[key], pixel_sha256=key, group=key, generator="", transform="identity"))

    for split in ("train", "val", "calibration"):
        for kind in ("original", "brightness", "resize", "recompression"):
            add(split, kind, "base", 0)
        for kind in ("splicing", "copy_move", "face_swap", "ai_generated", "real_world_edit"):
            add(split, kind, "synthetic:base", 1)
    for source in v3.HOLDOUT:
        kind = v3.EXTERNAL_KIND.get(source, "real_world_edit")
        add("test", kind, source, 1)
        if source not in (v3.FLUX, v3.SWAP):
            add("test", "original", source, 0)
    return rows


@pytest.fixture
def release(tmp_path, monkeypatch):
    """Run the real finish() with chosen logits. Only file hashing, the network and ONNX export are replaced."""
    import json
    torch = pytest.importorskip("torch")
    from training import export, finish, model, train

    def run(predict):
        rows = external_rows(tmp_path, 120)
        manifest = tmp_path / "manifest.json"
        manifest.write_text(json.dumps(rows))
        net = torch.nn.Linear(1, 1)
        monkeypatch.setattr(torch.cuda, "is_available", lambda: False)
        monkeypatch.setattr(model, "build_model", lambda **k: net)
        monkeypatch.setattr(finish, "digest_file", lambda p: "fixed")
        monkeypatch.setattr(finish, "manifest_digest", lambda r: "data")
        monkeypatch.setattr(train, "load_checkpoint", lambda p: dict(
            dataset_digest="data", config=dict(v3=True, v2=True, architecture="vit_l32_23", input_size=32),
            model=net.state_dict(), parent={}, epoch=1, history=[], trainable_parameters=2))
        monkeypatch.setattr(train, "predict", lambda m, data, *a: predict(data))
        monkeypatch.setattr(export, "export_onnx", lambda m, p, x, *, temperature, metadata, bias: metadata)
        out = tmp_path / "artifacts"
        sidecar = finish.finish(tmp_path / "best.pt", manifest, out)
        return sidecar, json.loads((out / "test-report.json").read_text())

    return run


def perfect(data):
    return np.array([[-8., 8.] if r["label"] else [8., -8.] for r in data])


def test_v3_release_is_reachable_and_names_what_was_not_tested(release):
    sidecar, report = release(perfect)
    assert report["gate_failures"] == []
    assert sidecar["release_status"] == "validated" and sidecar["scope_complete"] is True
    assert sidecar["unproven_categories"] == ["face_morph", "inpainting", "retouching"]
    assert sidecar["thumbnail"] == 512
    assert set(report["stress_tests"]) == {"low_light", "blur", "reshare"}


def test_v3_release_fails_when_reshared_real_photos_are_flagged(release):
    def weak(data):
        out = perfect(data)
        for i, r in enumerate(data):
            if r.get("challenge") == "reshare" and not r["label"] and i % 5 == 0:
                out[i] = [-8., 8.]
        return out

    sidecar, report = release(weak)
    assert sidecar["release_status"] == "experimental"
    assert any("reshare" in f for f in report["gate_failures"])


def test_v3_release_fails_on_missed_external_face_swaps(release):
    def weak(data):
        return np.array([[8., -8.] if r["subtype"] == "face_swap" and r["split"] == "test" else row
                         for r, row in zip(data, perfect(data))])

    sidecar, report = release(weak)
    assert sidecar["release_status"] == "experimental"
    assert any("face_swap" in f for f in report["gate_failures"])


def test_v3_trains_and_exports_end_to_end(tmp_path, monkeypatch):
    import json
    torch = pytest.importorskip("torch")
    ort = pytest.importorskip("onnxruntime")
    pytest.importorskip("onnx")
    from training import finish, model, train, v3
    from training.data import digest_file, manifest_digest

    class Tiny(torch.nn.Module):
        def __init__(self):
            super().__init__()
            self.body = torch.nn.Conv2d(3, 4, 3)
            self.heads = torch.nn.Linear(4, 2)

        def forward(self, x):
            return self.heads(self.body(x).mean((2, 3)))

    for module in (train, model):
        monkeypatch.setattr(module, "build_model", lambda *a, **k: Tiny())
    monkeypatch.setattr(torch.cuda, "is_available", lambda: False)
    rows = external_rows(tmp_path, 2)
    for i, row in enumerate(rows):
        path = tmp_path / f"{i}.png"
        rgb(i, (32, 32)).save(path)
        row.update(path=str(path), sha256=digest_file(path))
    manifest = tmp_path / "manifest.json"
    manifest.write_text(json.dumps(rows))
    parent = tmp_path / "parent.pt"
    train.save_checkpoint(parent, dict(config=dict(architecture="vit_l32_23", input_size=512), model=Tiny().state_dict(),
                                       epoch=1, cpu_smoke=False, dataset_digest="v1"))
    config = dict(v2=True, v3=True, pretrained=False, cover_all=True, base_digest="v1", architecture="vit_l32_23",
                  input_size=512, epochs=1, batch_per_gpu=4, accumulation=1, num_workers=0, require_two_gpus=False)
    out = tmp_path / "run"
    train.run(config, rows, out, init_from=parent, cpu_smoke=True)
    assert manifest_digest(rows) == train.load_checkpoint(out / "best.pt")["dataset_digest"]
    sidecar = finish.finish(out / "best.pt", manifest, out / "artifacts")
    assert sidecar["release_status"] == "experimental" and sidecar["version"].startswith("authentitrace-v3-")
    assert sidecar["parity_max_abs_error"] < 1e-4
    ort.InferenceSession(str(out / "artifacts/detector.onnx"), providers=["CPUExecutionProvider"])
    assert v3.HOLDOUT == set(json.loads((out / "artifacts/test-report.json").read_text())["by_source"])


def test_preparation_reads_every_source_layout(tmp_path, monkeypatch):
    """Small local shards use the published column names and types. No network is involved."""
    import io
    import json
    pa = pytest.importorskip("pyarrow")
    import pyarrow.parquet as pq
    from training import automatic as auto, v3
    from training.data import _record
    seeds = iter(range(1000, 10**6))

    def encoded(kind="PNG", size=(128, 128)):
        out = io.BytesIO()
        rgb(next(seeds), size).save(out, kind)
        return out.getvalue()

    def base(root):
        root.mkdir(parents=True)
        rows = []
        for split in ("train", "val", "calibration", "test"):
            for subtype in ("original", "brightness", "ai_generated"):
                path = root / f"{split}-{subtype}.png"
                image = rgb(next(seeds), (128, 128))
                row = _record(path, subtype, auto.COCO, [path.stem])
                auto.write_image(row, image, auto.pixel_id(image))
                rows.append(dict(row, split=split, group=path.stem))
        (root / "manifest.json").write_text(json.dumps(rows))

    def fetch(spec, cache):
        repo, path = spec[0], cache / f"{spec[4]}.parquet"
        if repo == v3.MAGIC:
            data = [dict(img_id=str(next(seeds)), turn_index=turn, source_img=dict(bytes=encoded("JPEG", (500, 400)), path=None),
                         target_img=dict(bytes=encoded(size=(600, 600)), path=None)) for turn in (1, 2)]
        elif repo == v3.SWAP:
            data = [dict(filename="hq_swap_1.jpg", image=encoded("JPEG", (178, 218))) for _ in range(2)]
        elif repo.startswith("ThaneJoss/") or repo == auto.FACES:
            data = [dict(image=dict(bytes=encoded(), path=None), label=y) for y in (0, 1)]
        else:
            data = [dict(image=dict(bytes=encoded("JPEG"), path=None)) for _ in range(2)]
        pq.write_table(pa.Table.from_pylist(data), path)
        return path

    monkeypatch.setattr(auto, "prepare_auto", base)
    monkeypatch.setattr(auto, "fetch", fetch)
    root = tmp_path / "data"
    v3.prepare(root)
    rows = json.loads((root / "manifest.json").read_text())
    kinds = {(r["source"], r["subtype"]) for r in rows if r["split"] == "test"}
    assert {(v3.SWAP, "face_swap"), (v3.FLUX, "ai_generated"), (v3.NIST, "original"), (v3.NIST, "real_world_edit"),
            ("ThaneJoss/Columbia", "splicing"), ("ThaneJoss/COVERAGE", "copy_move")} <= kinds
    magic = [r for r in rows if r["source"] == v3.MAGIC]
    assert {r["label"] for r in magic} == {0, 1} and all(r["split"] != "test" for r in magic)
    assert sum(r["label"] for r in magic) == 2 * sum(1 - r["label"] for r in magic)


def test_damaged_exif_cannot_disable_the_detector_or_hide_rotation(tmp_path):
    """Pillow's exif_transpose rewrites all EXIF and raises on odd tags, which would drop the model's evidence."""
    from types import SimpleNamespace
    from PIL import Image, ImageOps
    from app.signals.onnx_detector import OnnxImageDetector, upright as serve
    from training.data import upright as train
    image = rgb(8, (90, 40))
    exif = image.getexif()
    exif[274] = 6
    exif[271] = "Camera"
    # Turn the camera-name tag (0x010F) into an image-width tag (0x0100) that holds text.
    raw = exif.tobytes().replace(b"\x01\x0f\x00\x02", b"\x01\x00\x00\x02")
    path = tmp_path / "damaged.jpg"
    image.save(path, exif=raw)
    with Image.open(path) as im, pytest.raises(Exception):
        ImageOps.exif_transpose(im)
    detector = object.__new__(OnnxImageDetector)
    detector.cfg = dict(input_size=[32, 32], real_index=0)
    detector.input_name = "image"
    detector.session = SimpleNamespace(run=lambda *_: [np.array([[.7, .3]])])
    assert detector._predict_real(str(path)) == pytest.approx(.7)
    for flag in range(1, 9):
        good = tmp_path / f"{flag}.jpg"
        oriented(good, flag)
        for rotate in (serve, train):
            with Image.open(path) as im:
                assert rotate(im).size == (40, 90)
            with Image.open(good) as a, Image.open(good) as b:
                np.testing.assert_array_equal(np.asarray(rotate(a)), np.asarray(ImageOps.exif_transpose(b)))
