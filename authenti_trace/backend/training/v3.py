"""V3 policy, external sources and selection."""
import io
import hashlib,shutil
from collections import defaultdict
import math
import random
import tempfile
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from pathlib import Path

import numpy as np
from PIL import Image, ImageEnhance, ImageFilter, ImageOps

from training import automatic as auto
from training.data import _record, atomic_json, lock_manifest
from training.evaluation import probabilities, _auc

EXTRA = [
  [
    "ThaneJoss/CASIAv1",
    "ddfcc18475ee83b29bd984d51281b061591305a6",
    "casiav1/parquet/test-00000-of-00006.parquet",
    0,
    "96bf71230a87825f9b63dfb2dfad01e3446ee62aa03f9916ac321145da2477fd"
  ],
  [
    "ThaneJoss/CASIAv1",
    "ddfcc18475ee83b29bd984d51281b061591305a6",
    "casiav1/parquet/test-00001-of-00006.parquet",
    0,
    "46aa060736eeed0ed76c06daccc92ab194b10c77ea01dbc7c6dff1b973d2d7e8"
  ],
  [
    "ThaneJoss/CASIAv1",
    "ddfcc18475ee83b29bd984d51281b061591305a6",
    "casiav1/parquet/test-00002-of-00006.parquet",
    0,
    "38ef183f4b6e0f58427c4f76467cf6fc36bf12d2411ec5861a72807a01d86365"
  ],
  [
    "ThaneJoss/CASIAv1",
    "ddfcc18475ee83b29bd984d51281b061591305a6",
    "casiav1/parquet/test-00003-of-00006.parquet",
    0,
    "77338d59ff5c7f3047733c0a4dbade6df631971bb93f4fbabc44e78e459b911d"
  ],
  [
    "ThaneJoss/CASIAv1",
    "ddfcc18475ee83b29bd984d51281b061591305a6",
    "casiav1/parquet/test-00004-of-00006.parquet",
    0,
    "fbe8613fa0ab07e54f5392d1cadd59e00f19c46d6dccd8b22d60f6e52826ff19"
  ],
  [
    "ThaneJoss/CASIAv1",
    "ddfcc18475ee83b29bd984d51281b061591305a6",
    "casiav1/parquet/test-00005-of-00006.parquet",
    0,
    "88bc62833cc518bebeadb08030c3fd09437ab91514c56963770930f722a8cf13"
  ],
  [
    "bitmind/MS-COCO-unique___FLUX.1-dev",
    "b9e1cd5861bae8661baec48f2016e99dc7321ee9",
    "data/train-00000-of-00023.parquet",
    0,
    "d505eba516213a6fd697254b10ee19a0af64f6f31494613bd81a52f7a1fe3769"
  ],
  [
    "ThaneJoss/Columbia",
    "49e42cc569e145f03ee9bea4e785f78a3b0c19c2",
    "columbia/parquet/full-00000-of-00001.parquet",
    0,
    "cecc15b563ec370eb1db86c97de061314c2b35230dfd0594ff1bb7ed41bd9182"
  ],
  [
    "ThaneJoss/COVERAGE",
    "3fb5349b49ed04aee88a89800111e39fd7723812",
    "coverage/parquet/full-00000-of-00001.parquet",
    0,
    "8079bd790c028c20e733028c70d74ec12bee58718770118454ae6c2672bf0cdd"
  ],
  [
    "bitmind/realvis-xl",
    "df8b1d5a3c1f1ca20809662fb80c0fe9bfb6e10b",
    "data/train-00000-of-00002.parquet",
    0,
    "1362e9bf4ad539da6359255b3280576cfa3795f3e4cb1f2810fa37e6a7b55c0e"
  ]
]
FLUX="bitmind/MS-COCO-unique___FLUX.1-dev"
NIST="ThaneJoss/NIST16"
SWAP="bitmind/face-swap"
HOLDOUT={"ThaneJoss/Columbia","ThaneJoss/COVERAGE",NIST,SWAP,FLUX}
# Each source documents one edit type. NIST16 does not label its methods, so it stays "real_world_edit".
EXTERNAL_KIND={"ThaneJoss/Columbia":"splicing","ThaneJoss/COVERAGE":"copy_move",SWAP:"face_swap",FLUX:"ai_generated"}
# Release claims cover only categories with independent test images.
SCOPE=("original","real_world_edit",*sorted(EXTERNAL_KIND.values()))
MAGIC="osunlp/MagicBrush"
EXTRA+= [['osunlp/MagicBrush', '6c254560879df7851233ea0fd2ae2a62764d0ef2', 'data/train-00000-of-00051-9fd9f23e2b1cb397.parquet', 0, 'ed417a2c264d464e07fb7c25f707cb2fdfab71391499628df81d5a613c1b21cf'], ['osunlp/MagicBrush', '6c254560879df7851233ea0fd2ae2a62764d0ef2', 'data/train-00001-of-00051-7fc041c6c75c7a1b.parquet', 0, '73031cc623a6c342dc5120b455729f3d48071a0062daac77a6d9f967b1f0f8ab'], ['osunlp/MagicBrush', '6c254560879df7851233ea0fd2ae2a62764d0ef2', 'data/train-00002-of-00051-4683be833ed06f1c.parquet', 0, 'c6e08d3e628fbd4641612033721a2e3535e02c5ff7833ff255e9a03b26b5f667'], ['osunlp/MagicBrush', '6c254560879df7851233ea0fd2ae2a62764d0ef2', 'data/train-00004-of-00051-d373bd832c322236.parquet', 0, '42009099a2dc139be790299828cd5bbe5e427e1d6e9534a6fe10c18fd014fda5'], ['osunlp/MagicBrush', '6c254560879df7851233ea0fd2ae2a62764d0ef2', 'data/train-00005-of-00051-261c379dee1873a0.parquet', 0, 'ebbcf15ffdcccd7f77fcf2b59232cad3e9f50ce28f69131625893cf9dad649d3'], ['bitmind/MS-COCO-unique', '21aa022d20f360544a30e0c5a303b4c2bdbec8b5', 'data/train-00003-of-00038.parquet', 0, '23bd94c660922c0cf9cfa250f49c26f3aaeaf06528d2570a78f2493da7afd313'], ['bitmind/MS-COCO-unique', '21aa022d20f360544a30e0c5a303b4c2bdbec8b5', 'data/train-00004-of-00038.parquet', 0, '2bd9bed3d590b8b37361c6a6fd17d3090f7dd254e9542e7a6ebd309aa04692b4'], ['bitmind/MS-COCO-unique', '21aa022d20f360544a30e0c5a303b4c2bdbec8b5', 'data/train-00005-of-00038.parquet', 0, 'ffdec6b3d73de8535b7aa1bef4919e504eef3f232a6c3f567df8b39a3685d9f1'], ['bitmind/MS-COCO-unique', '21aa022d20f360544a30e0c5a303b4c2bdbec8b5', 'data/train-00006-of-00038.parquet', 0, '3fe163dda9aefcbbb21150107e055f5be697b3ed9685125650910eb05dc762fe'], ['bitmind/MS-COCO-unique', '21aa022d20f360544a30e0c5a303b4c2bdbec8b5', 'data/train-00007-of-00038.parquet', 0, 'fd68a17cb98671a942b5f3c43d6338c9e1c534b90050e430e84e2d3b73eae237'], ['bitmind/MS-COCO-unique', '21aa022d20f360544a30e0c5a303b4c2bdbec8b5', 'data/train-00008-of-00038.parquet', 0, '223d8f0fdf05c28ab5020b3882ca4eba7409da84107ad57466f1d3641359e976']]
EXTRA+=[[NIST,"37c9a1351728c4f94b4b14501e9af87997bbe3d3",f"nist16/parquet/full-0000{i}-of-00005.parquet",0,h] for i,h in enumerate((
    "e888594021a8e2b51063562ce8813a2d7f26df06feec9800e8472d7a05b87b03",
    "1e4e6edbd16f6364411d99cd9638c8503951832d2911880c994a02997bfa180e",
    "c718065499590f31668d2ded51eef7c775cdaf915eaa34c15c775208e4650b0c",
    "48652062994099cacb6780351206f6e950f98639dfdee23293c586dbad41ae7f",
    "e428743e3164fca6162fc2469489347ad39a4b316b94174916aa6dd712b838b0",
))]
EXTRA.append([SWAP,"bef3ff0a292a73d3b6fdfe9d0f3acad2c454a8bd","data/face_train.parquet",0,"df4b253bf5b02e699e6f225d8eae180cc896831f66ddb271c68c8dbaba464c8b"])
# The final three face shards contain many samples outside the V1 quotas.
EXTRA.extend([s for s in auto.SHARDS if s[0]==auto.FACES and s[2] in (4,2,3)])

def fingerprint(path):
    with Image.open(path) as im:
        a=np.asarray(im.convert("L").resize((9,8),Image.Resampling.LANCZOS))
    return int.from_bytes(np.packbits(a[:,1:]>a[:,:-1]).tobytes(),"big")

class Near:
    def __init__(self):
        self.index=defaultdict(list)
    def keys(self,h):
        return [(i,(h>>(13*i))&8191) for i in range(5)]
    def add(self,h,split,group=None):
        for k in self.keys(h):
            self.index[k].append((h,split,group))
    def matches(self,h):
        return ((side,group) for k in self.keys(h) for other,side,group in self.index.get(k,()) if (h^other).bit_count()<=4)
    def conflicts(self,h,split):
        return any(side!=split for side,_ in self.matches(h))
    def group(self,h,split):
        return next((group for side,group in self.matches(h) if side==split and group),None)


def magic_items(item):
    """Return each edit, plus the untouched photograph. Later turns start from an earlier edit."""
    rows=[dict(item,image=item["target_img"],label=1)]
    if item["turn_index"]==1:
        rows.append(dict(item,image=item["source_img"],label=0))
    return rows


def magic_split(image_id):
    bucket=int(hashlib.sha256(image_id.encode()).hexdigest()[:8],16)%20
    return "val" if bucket<3 else "calibration" if bucket<6 else "train"

def stress(im,mode):
    """Fixed final-test corruptions. Training must never call this function."""
    if mode=="low_light":
        im=ImageEnhance.Brightness(im).enhance(.55)
        rng=np.random.default_rng(7301)
        return Image.fromarray(np.clip(np.asarray(im)+rng.normal(0,6,(im.height,im.width,3)),0,255).astype("uint8"))
    if mode=="blur":
        return im.filter(ImageFilter.GaussianBlur(1.4))
    if mode!="reshare": raise ValueError("Unknown stress condition")
    im=im.resize(tuple(max(8,int(n*.45)) for n in im.size))
    for q in (65,42):
        buf=io.BytesIO()
        im.save(buf,"JPEG",quality=q)
        with Image.open(buf) as jpeg: im=jpeg.convert("RGB")
    return im

ROUTINE = {"brightness", "resize", "recompression"}


def revise(row):
    if row["split"] == "test":
        return None
    if row["subtype"] in ROUTINE:
        return dict(row, label=0)
    if row.get("source","").startswith("synthetic:") and int(row["pixel_sha256"][:8],16) % 4:
        return None
    return dict(row)


def check(rows):
    seen = {}
    for r in rows:
        if (r["split"] == "test") != (r["source"] in HOLDOUT):
            raise ValueError("External benchmark leakage")
        if r["label"] != int(r["subtype"] not in ROUTINE | {"original"}):
            raise ValueError("Wrong V3 label")
        for key in [r["pixel_sha256"], *r["lineage"]]:
            if seen.setdefault(key, r["split"]) != r["split"]:
                raise ValueError("Overlapping lineage")
    if not HOLDOUT <= {r["source"] for r in rows}:
        raise ValueError("Missing external benchmark")
    for split in ("train","val","calibration","test"):
        if {r["label"] for r in rows if r["split"]==split} != {0,1}:
            raise ValueError("Missing class")


def prepare(root):
    import json
    import pyarrow.parquet as pq
    root = Path(root)
    base = root / "base"
    auto.prepare_auto(base)
    original = json.loads((base/"manifest.json").read_text())
    seen = {r["pixel_sha256"] for r in original}
    rows=[]
    near=Near()
    # Preserve V1 partitions. Prefer train over validation/calibration in near-match conflicts.
    order={"train":0,"val":1,"calibration":2,"test":3}
    original.sort(key=lambda r: order[r["split"]])
    with ThreadPoolExecutor(4) as cpu:
        for start in range(0,len(original),512):
            batch=original[start:start+512]
            for r,h in zip(batch,cpu.map(fingerprint,[r["path"] for r in batch])):
                kept=revise(r)
                if kept and (r["split"]=="train" or not near.conflicts(h,r["split"])):
                    rows.append(kept)
                else:
                    path=Path(r["path"])
                    if path.parent==base.resolve(): path.unlink()
                near.add(h,r["split"])
    del original
    initial=len(rows)
    # Reserve the source holdout before admitting any new development images.
    specs=sorted(EXTRA,key=lambda s:s[0] not in HOLDOUT)
    additions=Counter()
    working=Path("/kaggle/working")
    with tempfile.TemporaryDirectory(dir=root) as cache, ThreadPoolExecutor(4) as pool:
        for start in range(0,len(specs),4):
            block=specs[start:start+4]
            tasks=[pool.submit(auto.fetch,s,Path(cache)) for s in block]
            for spec,future in zip(block,tasks):
                repo=spec[0]
                held=repo in HOLDOUT
                split="test" if held else "train"
                limit=1200 if held else 3000 if repo=="bitmind/realvis-xl" else 20000
                cols=["target_img","source_img","turn_index","img_id"] if repo==MAGIC else ["image","label"] if repo.startswith("ThaneJoss/") or repo==auto.FACES else ["image"]
                count=0
                file=future.result()
                with pq.ParquetFile(file) as parquet:
                    for batch in parquet.iter_batches(batch_size=32,columns=cols):
                        items=batch.to_pylist()
                        if repo==MAGIC:
                            items=[row for item in items for row in magic_items(item)]
                        if repo==SWAP:
                            items=[{"image":{"bytes":item["image"]}} for item in items]
                        for item,result in zip(items,pool.map(partial(auto.decode,rotate=True),items)):
                            if result is None: continue
                            rgb,uid=result
                            if uid in seen: continue
                            seen.add(uid)
                            tiny=np.asarray(rgb.convert("L").resize((9,8),Image.Resampling.LANCZOS))
                            h=int.from_bytes(np.packbits(tiny[:,1:]>tiny[:,:-1]).tobytes(),"big")
                            if repo==MAGIC: split=magic_split(str(item["img_id"]))
                            if near.conflicts(h,split): continue
                            label=item.get("label",int(repo!=auto.COCO))
                            if label not in (0,1): raise ValueError("Invalid source label")
                            gen=label==1 and repo!=SWAP and repo.startswith(("bitmind/","TheKernel01/"))
                            kind="original" if not label else "ai_generated" if gen else EXTERNAL_KIND.get(repo,"real_world_edit")
                            ids=[uid]+(["magic:"+str(item["img_id"])] if repo==MAGIC else [])
                            data=item["image"]["bytes"]
                            # Keep native encodings when the decoded pixels match the checked view.
                            with Image.open(io.BytesIO(data)) as native:
                                direct=native.size==rgb.size and native.format in ("JPEG","PNG")
                                ext=".jpg" if direct and native.format=="JPEG" else ".png"
                            row=_record(root/(uid+ext),kind,repo,ids,repo if gen else "")
                            if direct:
                                Path(row["path"]).write_bytes(data)
                                row.update(pixel_sha256=uid,sha256=hashlib.sha256(data).hexdigest())
                            else: auto.write_image(row,rgb,uid)
                            # Several NIST16 edits share one photograph. Count them as one unit of evidence.
                            group=(near.group(h,split) if held else None) or ids[-1]
                            near.add(h,split,group)
                            rows.append(dict(row,group=group,split=split))
                            additions[repo]+=1
                            count+=1
                            if count>=limit: break
                        if count>=limit: break
                        reserve=15 if working.exists() and root.stat().st_dev==working.stat().st_dev else 2
                        if shutil.disk_usage(root).free<reserve*2**30: raise RuntimeError("Insufficient disk for checkpoint and export")
                file.unlink()
                print(repo,count,flush=True)
    if set(s[0] for s in specs)-additions.keys(): raise ValueError("Missing source after filtering")
    print("Retained V1:",initial,"Additional images:",dict(additions),"Total:",len(rows),flush=True)
    check(rows)
    atomic_json(root/"donors.json", [{"file": Path(r["path"]).name, "source_ids": r["lineage"], "split": r["split"]} for r in rows if len(r["lineage"]) > 1])
    lock_manifest(rows, root/"dataset-lock.json")
    atomic_json(root/"manifest.json",rows)
    atomic_json(root/"coverage.json",{s:dict(Counter(r["subtype"] for r in rows if r["split"]==s))
                                     for s in ("train","val","calibration","test")})


# Training range (low, high) and the harder value reserved for stress().
TRAIN_LIMITS={"exposure":(.65,.9,.55),"noise":(1,4,6),"blur":(.3,1.0,1.4),"scale":(.55,.9,.45),"quality":(50,95,42)}


def degrade(im):
    """Milder random versions of the real-life conditions measured by stress()."""
    limit=lambda name: random.uniform(*TRAIN_LIMITS[name][:2])
    mode=random.choice(("blur","reshare","low_light"))
    if mode=="blur":
        return im.filter(ImageFilter.GaussianBlur(limit("blur")))
    if mode=="low_light":
        a=np.asarray(ImageEnhance.Brightness(im).enhance(limit("exposure")))
        return Image.fromarray(np.clip(a+np.random.normal(0,limit("noise"),a.shape),0,255).astype(np.uint8))
    scale=limit("scale")
    im=im.resize(tuple(max(8,int(n*scale)) for n in im.size))
    for _ in range(random.randint(1,2)):
        im=jpeg_pass(im)
    return im


def jpeg_pass(im):
    buf=io.BytesIO()
    im.save(buf,"JPEG",quality=random.randint(*TRAIN_LIMITS["quality"][:2]))
    with Image.open(buf) as jpeg:
        return jpeg.convert("RGB")


def augment(im):
    if random.random()<.20: return degrade(im)
    if random.random()<.5:
        im = ImageOps.mirror(im)
    if random.random()<.25:
        im = ImageOps.crop(im, border=int(min(im.size)*random.uniform(.01,.04)))
    if random.random()<.35:
        im = ImageEnhance.Brightness(im).enhance(random.uniform(.85,1.15))
        im = ImageEnhance.Contrast(im).enhance(random.uniform(.9,1.1))
    if random.random()<.25:
        im = im.resize(tuple(max(8,int(x*.75)) for x in im.size))
    if random.random()<.1:
        im = im.filter(ImageFilter.GaussianBlur(.6))
    if random.random()<.1:
        a = np.asarray(im)
        im = Image.fromarray(np.clip(a + np.random.normal(0,2,a.shape),0,255).astype(np.uint8))
    if random.random()<.35:
        im = jpeg_pass(im)
    return im


def category(r):
    if r["source"]==MAGIC and r["label"]: return "generative_edit"
    if r["source"] in (auto.IMD,"ThaneJoss/CASIAv1"):
        return r["source"]+str(r["label"])
    return r["subtype"]


def focus_weights(rows):
    import torch
    names = [category(r) for r in rows]
    counts = Counter(names)
    y = np.array([r["label"] for r in rows])
    w = np.array([1/counts[n] for n in names])
    for side in (0,1):
        m = y==side
        # Balance rare categories, but let no image count more than ten times another.
        w[m] = np.minimum(w[m], 10*w[m].min())
        w[m] *= len(rows)/2/w[m].sum()
    return torch.tensor(w,dtype=torch.float32)


def validation_summary(logits,rows):
    if any(r["split"]!="val" for r in rows):
        raise ValueError("Validation only")
    y = np.array([r["label"] for r in rows])
    p = probabilities(logits)[:,1]
    losses = -np.log(np.clip(np.where(y,p,1-p),1e-10,1))
    # A handful of images is too noisy to steer selection, so small groups join their subtype.
    counts = Counter((r["label"],category(r)) for r in rows)
    sides = []
    for label in (0,1):
        groups = {}
        for r,loss in zip(rows,losses):
            if r["label"]==label:
                name = category(r)
                groups.setdefault(name if counts[label,name]>=100 else r["subtype"],[]).append(loss)
        sides.append(np.mean([np.mean(v) for v in groups.values()]))
    macro=float(np.mean(sides))
    return {"selection_loss":macro,"macro_nll":macro,"validation_auc":_auc(y,p)}


def lr_factor(step,total):
    warm=max(1,round(total*.1))
    if step<warm:
        return (step+1)/warm
    return .5*(1+math.cos(math.pi*min(1,(step-warm)/max(1,total-warm))))


if __name__=="__main__":
    import sys
    prepare(sys.argv[1])
