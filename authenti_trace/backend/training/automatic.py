"""Bounded public research sample. Donor IDs identify files, never inferred people."""
import hashlib
import io
import random
import os
import re
import shutil
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image, ImageEnhance, ImageFilter, ImageDraw

from training.data import (_record, assign_splits, atomic_json, digest_file, lock_manifest,
                           require_coverage, upright)

FACES = "TheKernel01/140k-Real-and-Fake-Faces"
COCO = "bitmind/MS-COCO-unique"
SDXL = "bitmind/stable-diffusion-xl"
IMD = "ThaneJoss/IMD2020"
TARGETS = dict(faces=28000, coco=5000, stylegan=20000, sdxl=4000, imd_real=200, tampered=1800)
WORKERS = min(4, max(1, (os.cpu_count() or 2) - 1))


def expected_size(counts):
    return sum(counts.values()) + counts["faces"] // 2 * 9 + counts["coco"] // 2 * 6


# Repository, commit, train shard number/count, SHA-256 from the public LFS pointer.
SHARDS = [
    (COCO, "21aa022d20f360544a30e0c5a303b4c2bdbec8b5", 0, 38, "bd6afd68e8af4b0e66c83c417f297125d7f12b69a0f876d07f435f0e1044c47a"),
    (COCO, "21aa022d20f360544a30e0c5a303b4c2bdbec8b5", 1, 38, "d56b45dfe0104c43c11ef77de3e3394c57ceae3669f64186d4f042d58dbea141"),
    (COCO, "21aa022d20f360544a30e0c5a303b4c2bdbec8b5", 2, 38, "9a6c94cae0fe1354131093c61549cdc8f583a30aa086cf8bee969a2465f374b9"),
    (SDXL, "0ae2da23bede4f0af2bf1849ca4bddd60f0d0f2b", 0, 1, "8fbe618d6e3d63bc469a37f618224007c6ffae83f00bb0b8075f2f39d97a3b50"),
    *[(IMD, "81d163c10464ec9c1b72a93189967422e505627e", i, 8, h) for i, h in enumerate([
        "0a8d55c2f274eb5bff8ca067b9205598509141440aae37774531cae8a1f0ecd8",
        "168f509e468e17c261bc560a9bc6004614c2414d482ddb57eabe784430e7955e",
        "3e3a63d03c68d8b8e90a350e29a0c0900acc979ec469c6d1d47e239e2f224c39",
        "4a5759ac7c4c8fa5faf2caf4282c072f24ee9d363b6e28ae1fd17ae55c89ae87",
        "2e30625de86fcf12888ad2d952367d4d0e1a8e5396d0492671b5d16b4c7e456e",
        "13a148243054c0e6664c042c87f4735667fe8832a026626cb89c8a35d3a2944c",
        "42f8976f77e4ff9f54f56888d9c42b3f1cf457a610284c07945137417b7d0722",
        "25ccf7d1a6ca17d20863357e565c1f541ca69644fcdc7839c7b0aa97e8aad4fc"])],
    *[(FACES, "2abaf3c034ac29accfb36a6062a54a14823ee893", i, 6, h) for i, h in [
        (0, "5f5e6f733482bfb10f5335e8c9f797367ed597451eea6edb1491ae17bf299f88"),
        (5, "d095946b114d1d96bc48862ac857fc50b52f6378a641e7c6a4b19fbb909484ba"),
        (1, "788c4908d580d027cc13a17ee48c84d7851c5c5e84ff90728e39fb407b78e2d6"),
        (4, "0cc090b7e720b5e5d94af270c72069d4cf2029aebe9d5585b239e7f8d8dda25e"),
        (2, "b5c0e665ce4d87d3554dcd33d76f916a25be46b15ae56199d1e1ffd1f10bc175"),
        (3, "f435a921b46b549abfd81b83ddeff759b2eacfbdb11c1a8bf8ccf60ebfcd761d")]]
]


def verified(path, checksum):
    return path.is_file() and digest_file(path) == checksum


def shard_url(spec):
    repo, revision, index, count, _ = spec
    if isinstance(index, str):
        return f"https://huggingface.co/datasets/{repo}/resolve/{revision}/{index}"
    prefix = "imd2020/parquet/full" if repo == IMD else "data/train"
    return f"https://huggingface.co/datasets/{repo}/resolve/{revision}/{prefix}-{index:05}-of-{count:05}.parquet"


def fetch(spec, root):
    import requests
    repo, _, index, _, checksum = spec
    url = shard_url(spec)
    path = root / f"{checksum}.parquet"
    if verified(path, checksum):
        return path
    temp = path.with_suffix(".part")
    for attempt in range(3):
        try:
            with requests.get(url, stream=True, timeout=(15, 90)) as response:
                response.raise_for_status()
                with temp.open("wb") as out:
                    for chunk in response.iter_content(1 << 20):
                        if out.tell() + len(chunk) > 510_000_000:
                            raise ValueError("Oversized dataset shard")
                        out.write(chunk)
            if not verified(temp, checksum):
                raise IOError("Dataset integrity check failed")
            temp.replace(path)
            return path
        except (requests.RequestException, IOError):
            if attempt == 2:
                raise RuntimeError(f"Cannot verify {repo} shard {index}. Check Internet and retry.") from None
            time.sleep(2 ** attempt)
        finally:
            temp.unlink(missing_ok=True)


def imd_label(item):
    label = item["label"]
    if label not in (0, 1) or item["manipulation"] != ("real", "tampered")[label]:
        raise ValueError("Conflicting IMD annotations")
    base = re.sub(r"_(orig|fake)(_[0-9]+)?$", "", item["filename_source_id"])
    if not base:
        raise ValueError("Missing IMD source identity")
    return ("tampered" if label else "imd_real"), "imd:" + base


def pixel_id(rgb):
    return hashlib.sha256(str(rgb.size).encode() + rgb.tobytes()).hexdigest()


def write_image(row, rgb, uid):
    # Hash the encoded bytes before writing. Training rechecks disk contents on both ranks.
    buf = io.BytesIO()
    rgb.save(buf, "PNG", compress_level=1)
    encoded = buf.getbuffer()
    Path(row["path"]).write_bytes(encoded)
    row.update(pixel_sha256=uid, sha256=hashlib.sha256(encoded).hexdigest())


def decode(item, rotate=False):
    # V1 checksums depend on unrotated pixels. Only sources added after V1 set rotate.
    data = (item["image"] or {}).get("bytes")
    if not data or len(data) > 16_000_000:
        return None
    with Image.open(io.BytesIO(data)) as im:
        if min(im.size) < 96 or im.width * im.height > 12_000_000:
            return None
        rgb = (upright(im) if rotate else im).convert("RGB")
        rgb.thumbnail((512, 512))
    return rgb, pixel_id(rgb)


def sources(root, pairs=None):
    import pyarrow.parquet as pq
    needed = TARGETS if pairs is None else dict(faces=pairs*2, stylegan=pairs, coco=pairs, sdxl=pairs)
    pools = {key: [] for key in needed}
    seen = {}
    with (tempfile.TemporaryDirectory(dir=root, prefix="shards-") as cache,
          ThreadPoolExecutor(max_workers=4) as network, ThreadPoolExecutor(max_workers=WORKERS) as cpu):
        specs = [s for s in SHARDS if s[0] != IMD or "tampered" in needed]
        pending = {s: network.submit(fetch, s, Path(cache)) for s in specs}
        for spec in specs:
            repo = spec[0]
            keys = {IMD: ("imd_real", "tampered"), FACES: ("faces", "stylegan"),
                    COCO: ("coco",), SDXL: ("sdxl",)}[repo]
            if all(len(pools[k]) >= needed[k] for k in keys):
                pending[spec].cancel()
                continue
            print("Reading", repo, spec[2], flush=True)
            path = pending[spec].result()
            cols = ["image"]
            if repo == FACES:
                cols += ["label", "generator"]
            if repo == IMD:
                cols += ["label", "manipulation", "filename_source_id"]
            with pq.ParquetFile(path) as parquet:
                for batch in parquet.iter_batches(batch_size=64, columns=cols, use_threads=False):
                    selected = []
                    for item in batch.to_pylist():
                        key, family = keys[0], None
                        if repo == IMD:
                            key, family = imd_label(item)
                        if repo == FACES:
                            if item["label"] not in (0, 1) or item["generator"] != item["label"]:
                                raise ValueError("Unexpected face annotations")
                            key = keys[item["label"]]
                        if len(pools[key]) < needed[key]:
                            selected.append((item, key, family))
                    writes = []
                    for (_, key, family), result in zip(selected, cpu.map(decode, [x[0] for x in selected])):
                        if result is None or len(pools[key]) >= needed[key]:
                            continue
                        rgb, uid = result
                        fake = key in ("stylegan", "sdxl")
                        subtype = "real_world_edit" if key == "tampered" else "ai_generated" if fake else "original"
                        if uid in seen:
                            old = seen[uid]
                            if old["subtype"] != subtype:
                                raise ValueError("Conflicting labels for identical pixels")
                            if family and family not in old["lineage"]:
                                old["lineage"].append(family)
                            continue
                        ids = [uid, family] if family else [uid]
                        row = _record(root / (uid + ".png"), subtype, repo, ids, key if fake else "")
                        seen[uid] = row
                        pools[key].append(row)
                        writes.append(cpu.submit(write_image, row, rgb, uid))
                    for task in writes:
                        task.result()
                    if all(len(pools[k]) >= needed[k] for k in keys):
                        break
    if any(len(pools[k]) != n for k, n in needed.items()):
        raise ValueError(f"Public source shortage: {[(k,len(pools[k]),n) for k,n in needed.items()]}")
    return pools


class UnchangedEdit(ValueError):
    pass


def derivatives(items, root, seed, faces):
    # Flat patches can survive a copy or inpaint unchanged. Retry another patch or recipient.
    for attempt in range(8):
        try:
            return render(items if attempt < 4 else items[::-1], root, seed + attempt, faces)
        except UnchangedEdit:
            continue
    raise ValueError("No distinct edit found for source pair")


def render(items, root, seed, faces):
    import cv2
    first, second = items
    rng = random.Random(f"{seed}:{first['lineage'][0]}")
    with Image.open(first["path"]) as im, Image.open(second["path"]) as donor:
        a = im.convert("RGB")
        b = donor.convert("RGB").resize(a.size)
    w, h = a.size
    rows = []

    def add(kind, image, paired=False):
        path = root / f"{first['lineage'][0]}-{kind}.png"
        uid = pixel_id(image)
        if uid in {r.get("pixel_sha256") for r in items}:
            raise UnchangedEdit(kind)
        ids = first["lineage"] + (second["lineage"] if paired else [])
        row = _record(path, kind, "synthetic:" + first["source"], ids)
        if any(r["pixel_sha256"] == uid for r in rows):
            raise UnchangedEdit(kind)
        write_image(row, image, uid)
        rows.append({**row, "transform": "controlled-" + kind})

    add("brightness", ImageEnhance.Brightness(a).enhance(rng.choice([0.8, 0.92, 1.08, 1.2])))
    factor = rng.uniform(0.55, 0.9)
    add("resize", a.resize((int(w * factor), int(h * factor))))
    buf = io.BytesIO()
    a.save(buf, "JPEG", quality=rng.randint(55, 91))
    with Image.open(buf) as jpeg:
        add("recompression", jpeg.convert("RGB"))
    x, y = rng.randrange(w//2), rng.randrange(h//2)
    box = (x, y, x+w//4, y+h//4)
    patch = a.copy()
    patch.paste(a.crop(box), (x+w//4, y+h//4))
    add("copy_move", patch)
    mask = Image.new("L", a.size)
    ImageDraw.Draw(mask).ellipse(box, fill=255)
    add("splicing", Image.composite(b, a, mask.filter(ImageFilter.GaussianBlur(2))), True)
    add("inpainting", Image.fromarray(cv2.inpaint(np.asarray(a), np.asarray(mask), 3, cv2.INPAINT_TELEA)))
    if faces:
        mask = Image.new("L", a.size)
        ImageDraw.Draw(mask).ellipse((w*.24, h*.22, w*.76, h*.85), fill=255)
        mask = mask.filter(ImageFilter.GaussianBlur(w*rng.uniform(.015, .05)))
        add("face_morph", Image.blend(a, b, rng.uniform(.35, .65)), True)
        add("face_swap", Image.composite(b, a, mask), True)
        add("retouching", Image.composite(a.filter(ImageFilter.GaussianBlur(rng.uniform(1, 3))), a, mask))
    return rows


def prepare_auto(root, seed=1337):
    import cv2
    cv2.setNumThreads(1)
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    pools = sources(root)
    # Leave space for model weights, checkpoint replacement, ONNX and the ZIP on a shared volume.
    working = Path("/kaggle/working")
    reserve = 15 if working.exists() and root.stat().st_dev == working.stat().st_dev else 2
    rows = [r for group in pools.values() for r in group]
    jobs = []
    for key in ("faces", "coco"):
        group = pools[key]
        random.Random(seed).shuffle(group)
        jobs.extend((group[i:i+2], key == "faces") for i in range(0, len(group)-1, 2))
    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        for offset in range(0, len(jobs), 256):
            if shutil.disk_usage(root).free < reserve * 2**30:
                raise RuntimeError("Insufficient scratch space for image preparation")
            for edits in pool.map(lambda job: derivatives(job[0], root, seed, job[1]), jobs[offset:offset+256]):
                rows.extend(edits)
            print("Prepared", len(rows), "of 200000", flush=True)
    if len(rows) != 200_000 or len({r["pixel_sha256"] for r in rows}) != 200_000:
        raise ValueError("Expected exactly 200,000 distinct examples")
    rows = assign_splits(rows, seed)
    coverage = require_coverage(rows, minimum=20)
    lock_manifest(rows, root / "dataset-lock.json")
    atomic_json(root / "manifest.json", rows)
    atomic_json(root / "coverage.json", coverage)
    atomic_json(root / "donors.json", [{"file": Path(r["path"]).name, "subtype": r["subtype"],
                                        "donor_files": [uid + ".png" for uid in r["lineage"]], "split": r["split"]}
                                       for r in rows if r["source"].startswith("synthetic:") and len(r["lineage"]) > 1])
    return coverage


if __name__ == "__main__":
    import sys
    prepare_auto(sys.argv[1])
