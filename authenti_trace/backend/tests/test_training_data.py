"""Dataset failures here must stop a supposedly complete training run."""
import csv
from collections import Counter

import numpy as np
import pytest
from PIL import Image


def picture(path, seed=0):
    Image.fromarray(np.random.default_rng(seed).integers(0, 256, (32, 40, 3), dtype=np.uint8)).save(path)
    return path


def row(path, subtype="original", **extra):
    return {"path": str(path), "label": int(subtype != "original"), "subtype": subtype,
            "source": "fixture", "lineage": [path.stem], "generator": "", "transform": "identity", **extra}


def test_manifest_rejects_paths_outside_dataset_root(tmp_path):
    from training.data import import_manifest
    root = tmp_path / "data"
    root.mkdir()
    picture(tmp_path / "outside.png")
    manifest = root / "manifest.csv"
    manifest.write_text('path,label,subtype,source,lineage\n../outside.png,0,original,camera,"[""one""]"\n')
    with pytest.raises(ValueError, match="outside"):
        import_manifest(manifest, root)


def test_splits_link_both_donors_and_identical_pixels(tmp_path):
    from training.data import assign_splits, validate_rows
    a = picture(tmp_path / "a.png", 1)
    b = picture(tmp_path / "b.png", 2)
    c = picture(tmp_path / "c.png", 3)
    d = tmp_path / "duplicate.png"
    d.write_bytes(a.read_bytes())
    rows = validate_rows([row(a, lineage=["person:a"]), row(b, lineage=["person:b"]),
                          row(c, "face_morph", lineage=["person:a", "person:b"]),
                          row(d, lineage=["unrelated"] )])
    split = assign_splits(rows, 1337)
    assert len({r["split"] for r in split}) == 1
    assert len({r["group"] for r in split}) == 1


def test_holdout_generator_moves_entire_related_group_to_test(tmp_path):
    from training.data import assign_splits, validate_rows
    rows = validate_rows([row(picture(tmp_path / "a.png"), lineage=["origin"]),
                          row(picture(tmp_path / "b.png", 1), "ai_generated",
                              lineage=["origin"], generator="unseen")])
    assert {r["split"] for r in assign_splits(rows, 5, {"unseen"})} == {"test"}


def test_opposite_labels_for_identical_pixels_are_rejected(tmp_path):
    from training.data import validate_rows
    a = picture(tmp_path / "a.png")
    b = tmp_path / "b.png"
    b.write_bytes(a.read_bytes())
    with pytest.raises(ValueError, match="conflicting labels"):
        validate_rows([row(a), row(b, "brightness")])


def test_controlled_edits_change_pixels_and_preserve_lineage(tmp_path):
    from training.data import controlled_edits, validate_rows
    a = row(picture(tmp_path / "original.png", 9), lineage=["camera:1"])
    result = controlled_edits(validate_rows([a]), tmp_path / "edits", seed=7)
    assert Counter(r["subtype"] for r in result) == {
        "brightness": 1, "resize": 1, "recompression": 1}
    assert all(r["label"] == 1 and r["lineage"] == ["camera:1"] for r in result)
    assert all(r["pixel_sha256"] != validate_rows([a])[0]["pixel_sha256"] for r in result)


def test_coverage_requires_every_subtype_in_every_split(tmp_path):
    from training.data import require_coverage
    with pytest.raises(ValueError, match="face_morph"):
        require_coverage([row(tmp_path / "x.png", split="train")], minimum=1)


def test_split_lock_refuses_changed_labels_and_unseen_new_data(tmp_path):
    from training.data import lock_manifest
    rows = [row(tmp_path / "a.png", split="test", sha256="a", pixel_sha256="b", group="c")]
    lock_manifest(rows, tmp_path / "lock.json")
    lock_manifest(rows, tmp_path / "lock.json")
    with pytest.raises(ValueError, match="locked"):
        lock_manifest([{**rows[0], "label": 1}], tmp_path / "lock.json")


def test_casia_adapter_links_splice_donors(tmp_path):
    from training.data import import_casia
    picture(tmp_path / "Au_nat00001.jpg")
    picture(tmp_path / "Au_nat00002.jpg", 1)
    picture(tmp_path / "Tp_D_CNN_M_N_nat00001_nat00002_00001.jpg", 2)
    rows = import_casia(tmp_path)
    splice = next(r for r in rows if r["subtype"] == "splicing")
    assert set(splice["lineage"]) == {"casia:nat00001", "casia:nat00002"}


def test_tgif_ignores_masks_and_links_every_crop(tmp_path):
    from training.data import import_tgif
    for folder, name in [("original", "42_orig_512.png"), ("SD2-sp", "42_mask_bbox.png_ps_mask.png_sd2_0.png"),
                         ("masks", "42_mask_bbox.png"), ("SDXL-fr", "42_mask_bbox.png_sdxl-1024_0.png")]:
        (tmp_path / folder).mkdir()
        picture(tmp_path / folder / name)
    rows = import_tgif(tmp_path)
    assert Counter(r["subtype"] for r in rows) == {"original": 1, "inpainting": 2}
    assert all(r["lineage"] == ["coco:42"] for r in rows)


def test_manifest_requires_explicit_identity_and_provenance(tmp_path):
    from training.data import import_manifest
    picture(tmp_path / "x.png")
    p = tmp_path / "manifest.csv"
    with p.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["path", "label", "subtype", "source", "lineage"])
        w.writeheader()
        w.writerow({"path": "x.png", "label": 1, "subtype": "face_morph", "source": "morphs", "lineage": "[]"})
    with pytest.raises(ValueError, match="lineage"):
        import_manifest(p, tmp_path)
