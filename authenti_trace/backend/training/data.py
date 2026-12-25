"""Strict source adapters, controlled edits, and donor/identity-safe split locking."""
import csv
import hashlib
import json
import random
import re
from collections import Counter
from pathlib import Path

from PIL import Image, ImageEnhance

SUBTYPES = ("original", "brightness", "resize", "recompression", "splicing", "copy_move",
            "inpainting", "face_morph", "face_swap", "retouching", "ai_generated")
SPLITS = ("train", "val", "calibration", "test")
EXTENSIONS = {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".webp", ".bmp"}
MAX_PIXELS = 25_000_000


def digest_file(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def atomic_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + ".tmp")
    temp.write_text(json.dumps(data, indent=2, sort_keys=True, allow_nan=False), encoding="utf-8")
    temp.replace(path)


ROTATE = {2: Image.Transpose.FLIP_LEFT_RIGHT, 3: Image.Transpose.ROTATE_180, 4: Image.Transpose.FLIP_TOP_BOTTOM,
          5: Image.Transpose.TRANSPOSE, 6: Image.Transpose.ROTATE_270, 7: Image.Transpose.TRANSVERSE,
          8: Image.Transpose.ROTATE_90}


def upright(image):
    """Apply the EXIF rotation tag only. ImageOps.exif_transpose raises on damaged tags. Keep in step with app/signals/onnx_detector.py."""
    try:
        method = ROTATE.get(image.getexif().get(274))
    except Exception:  # unreadable EXIF carries no rotation
        method = None
    return image if method is None else image.transpose(method)


def _record(path, subtype, source, lineage, generator=""):
    return {"path": str(path.resolve()), "label": int(subtype != "original"), "subtype": subtype,
            "source": source, "lineage": sorted(set(lineage)), "generator": generator,
            "transform": "identity"}


def image_files(root):
    root = Path(root).resolve(strict=True)
    for path in sorted(root.rglob("*")):
        if path.is_file() and path.suffix.lower() in EXTENSIONS:
            resolved = path.resolve(strict=True)
            if not resolved.is_relative_to(root):
                raise ValueError(f"Image path outside dataset root: {path}")
            yield resolved


def import_manifest(manifest, root):
    """CSV paths are relative to root; lineage is a JSON array of all donor/identity IDs."""
    root = Path(root).resolve(strict=True)
    result = []
    with Path(manifest).open(newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        required = {"path", "label", "subtype", "source", "lineage"}
        if not required.issubset(reader.fieldnames or []):
            raise ValueError(f"Manifest requires columns: {sorted(required)}")
        for item in reader:
            path = (root / item["path"]).resolve(strict=True)
            if not path.is_relative_to(root):
                raise ValueError(f"Manifest path outside dataset root: {item['path']}")
            lineage = json.loads(item["lineage"])
            if not isinstance(lineage, list) or not lineage or not all(isinstance(x, str) and x.strip() for x in lineage):
                raise ValueError("Every image needs explicit nonempty lineage IDs")
            r = _record(path, item["subtype"], item["source"], lineage, item.get("generator", ""))
            label = {"real": 0, "fake": 1, "0": 0, "1": 1}.get(item["label"])
            if label != r["label"]:
                raise ValueError(f"Label conflicts with subtype for {path.name}")
            if r["subtype"] in {"face_morph", "face_swap"} and len(r["lineage"]) < 2:
                raise ValueError("Face morph/swap lineage must include both source identities")
            result.append(r)
    return result


def import_casia(root):
    """CASIA2 Au IDs and Tp donor IDs; unknown names fail instead of guessing provenance."""
    result = []
    for path in image_files(root):
        name = path.stem.lower()
        if name.startswith("au_"):
            result.append(_record(path, "original", "casia2", ["casia:" + name[3:]]))
        elif name.startswith("tp_") and not name.endswith("_gt"):
            ids = re.findall(r"(?:ani|arc|art|cha|ind|nat|pla|sec|tex)\d{5}", name)
            if len(ids) < 2 or name[3:4] not in {"s", "d"}:
                raise ValueError(f"Unrecognized CASIA donor naming: {path.name}")
            subtype = "copy_move" if ids[-2] == ids[-1] else "splicing"
            result.append(_record(path, subtype, "casia2", ["casia:" + x for x in ids[-2:]]))
    if not result:
        raise ValueError("No CASIA2 Au_/Tp_ images found; attach extracted original dataset")
    return result


def import_tgif(root):
    """Official TGIF/TGIF2 orig and *-sp/*-fr names, grouped by original COCO image."""
    result = []
    for path in image_files(root):
        rel = path.relative_to(Path(root).resolve())
        match = re.match(r"(\d+)_", path.name)
        if not match:
            continue
        folders = [part.lower() for part in rel.parts[:-1]]
        if "_orig" in path.stem:
            subtype, generator = "original", ""
        else:
            generators = [p for p in folders if p.endswith(("-sp", "-fr"))]
            if not generators:
                continue  # Masks never become training photos.
            subtype, generator = "inpainting", generators[-1]
        result.append(_record(path, subtype, "tgif", ["coco:" + str(int(match[1]))], generator))
    if not result:
        raise ValueError("No official TGIF original/*-sp/*-fr image layout found")
    return result


def import_genimage(root, generator):
    """One extracted generator root with train/val/{ai,nature}; never infer labels from extensions."""
    if not generator:
        raise ValueError("Declare the GenImage generator name")
    result = []
    for path in image_files(root):
        parts = [p.lower() for p in path.relative_to(Path(root).resolve()).parts[:-1]]
        if "nature" in parts:
            result.append(_record(path, "original", "genimage", ["imagenet:" + path.stem]))
        elif "ai" in parts:
            result.append(_record(path, "ai_generated", "genimage",
                                  [f"genimage:{generator}:{path.stem}"], generator))
    if not result:
        raise ValueError("No GenImage ai/nature directories found")
    return result


def validate_rows(rows):
    result, pixels, paths = [], {}, {}
    for supplied in rows:
        r = dict(supplied)
        path = Path(r["path"]).resolve(strict=True)
        subtype = r.get("subtype")
        if subtype not in (*SUBTYPES, "real_world_edit") or r.get("label") != int(subtype != "original"):
            raise ValueError(f"Invalid subtype or label for {path.name}")
        if not r.get("source") or not r.get("lineage") or not all(isinstance(x, str) and x for x in r["lineage"]):
            raise ValueError("source and lineage are required")
        with Image.open(path) as image:
            if image.width * image.height > MAX_PIXELS or image.width < 8 or image.height < 8:
                raise ValueError(f"Unsupported image dimensions: {path.name}")
            if getattr(image, "n_frames", 1) != 1:
                raise ValueError(f"Animated images are unsupported: {path.name}")
            rgb = image.convert("RGB")
            h = hashlib.sha256(str(rgb.size).encode() + rgb.tobytes()).hexdigest()
        if h in pixels and pixels[h] != r["label"]:
            raise ValueError(f"Identical pixels have conflicting labels: {path.name}")
        pixels[h] = r["label"]
        if str(path) in paths:
            old = result[paths[str(path)]]
            if old["label"] != r["label"] or old["subtype"] != subtype:
                raise ValueError(f"Duplicate path has conflicting annotations: {path.name}")
            old["lineage"] = sorted(set(old["lineage"]) | set(r["lineage"]))
            continue
        r.update(path=str(path), sha256=digest_file(path), pixel_sha256=h, lineage=sorted(set(r["lineage"])))
        paths[str(path)] = len(result)
        result.append(r)
    if not result:
        raise ValueError("Dataset is empty")
    return result


def controlled_edits(rows, output, seed=1337):
    output = Path(output).resolve()
    output.mkdir(parents=True, exist_ok=True)
    result = []
    for r in rows:
        if r["subtype"] != "original":
            continue
        rng = random.Random(f"{seed}:{r['sha256']}")
        with Image.open(r["path"]) as img:
            original = img.convert("RGB")
            variants = {
                "brightness": ImageEnhance.Brightness(original).enhance(rng.choice([0.75, 0.9, 1.1, 1.25])),
                "resize": original.resize((max(8, int(original.width * 0.7)), max(8, int(original.height * 0.7))),
                                           Image.Resampling.BILINEAR),
                "recompression": original,
            }
            for subtype, image in variants.items():
                path = output / f"{r['sha256']}_{subtype}.jpg"
                image.save(path, "JPEG", quality=rng.choice([60, 75, 90]) if subtype == "recompression" else 95)
                result.append({**_record(path, subtype, r["source"], r["lineage"]), "transform": subtype})
    # Quantization can erase a tiny edit; such contradictory examples cannot be trained honestly.
    return validate_rows(result) if result else []


def assign_splits(rows, seed=1337, holdout_generators=None):
    parent = list(range(len(rows)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    def union(a, b):
        a, b = find(a), find(b)
        if a != b:
            parent[max(a, b)] = min(a, b)

    owners = {}
    for i, r in enumerate(rows):
        for token in ["pixel:" + r["pixel_sha256"], *["lineage:" + x for x in r["lineage"]]]:
            if token in owners:
                union(i, owners[token])
            else:
                owners[token] = i
    components = {}
    for i, r in enumerate(rows):
        components.setdefault(find(i), []).append(r)
    output = []
    holdouts = set(holdout_generators or [])
    for members in components.values():
        tokens = sorted({x for r in members for x in r["lineage"]})
        group = hashlib.sha256(json.dumps(tokens).encode()).hexdigest()
        bucket = int(hashlib.sha256(f"{seed}:{group}".encode()).hexdigest()[:8], 16) / 2**32
        split = "train" if bucket < 0.7 else "val" if bucket < 0.8 else "calibration" if bucket < 0.9 else "test"
        if any(r.get("generator") in holdouts for r in members):
            split = "test"
        output.extend({**r, "group": group, "split": split} for r in members)
    return sorted(output, key=lambda r: r["path"])


def require_coverage(rows, minimum=20):
    counts = Counter((r["split"], r["subtype"]) for r in rows)
    types = (*SUBTYPES, "real_world_edit") if any(t == "real_world_edit" for _, t in counts) else SUBTYPES
    missing = [f"{split}/{subtype}: {counts[split, subtype]} < {minimum}"
               for split in SPLITS for subtype in types if counts[split, subtype] < minimum]
    if missing:
        raise ValueError("Incomplete scope; supply real annotated data for every category:\n" + "\n".join(missing))
    return {s: {t: counts[s, t] for t in types} for s in SPLITS}


def manifest_digest(rows):
    stable = [{k: r.get(k) for k in ("sha256", "pixel_sha256", "label", "subtype", "source", "lineage", "generator", "transform", "split", "group")}
              for r in rows]
    return hashlib.sha256(json.dumps(sorted(stable, key=lambda r: json.dumps(r, sort_keys=True)),
                                     sort_keys=True).encode()).hexdigest()


def lock_manifest(rows, path):
    current = {"digest": manifest_digest(rows), "rows": len(rows)}
    path = Path(path)
    if path.exists() and json.loads(path.read_text()) != current:
        raise ValueError("Dataset is locked; changed data/labels/splits require a new experiment directory")
    atomic_json(path, current)
    return current


def prepare(config, output):
    output = Path(output)
    sources = config["sources"]
    rows = []
    for source in sources:
        kind, root = source["kind"], source["root"]
        if kind == "casia":
            rows.extend(import_casia(root))
        elif kind == "genimage":
            rows.extend(import_genimage(root, source["generator"]))
        elif kind == "tgif":
            rows.extend(import_tgif(root))
        elif kind == "manifest":
            rows.extend(import_manifest(source["manifest"], root))
        else:
            raise ValueError(f"Unknown source adapter: {kind}")
    rows = validate_rows(rows)
    missing_holdouts = set(config.get("holdout_generators", [])) - {r.get("generator") for r in rows}
    if missing_holdouts:
        raise ValueError(f"Declared holdout generators have no data: {sorted(missing_holdouts)}")
    rows = validate_rows(rows + controlled_edits(rows, output / "controlled-edits", config.get("seed", 1337)))
    rows = assign_splits(rows, config.get("seed", 1337), config.get("holdout_generators", []))
    coverage = require_coverage(rows, config.get("minimum_per_subtype_split", 20))
    lock_manifest(rows, output / "dataset-lock.json")
    atomic_json(output / "manifest.json", rows)
    atomic_json(output / "coverage.json", coverage)
    return rows, coverage
