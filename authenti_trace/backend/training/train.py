"""CUDA DDP joint training. Invoke through torchrun; never train inside notebook workers."""
import argparse
import contextlib
from collections import Counter
import json
import math
import os
import random
import time
from datetime import timedelta
from pathlib import Path

import numpy as np
import torch
import torch.distributed as dist
from torch.nn.parallel import DistributedDataParallel
from torch.utils.data import DataLoader

from training.data import atomic_json, digest_file, manifest_digest, require_coverage
from training.model import Images, JointSampler, build_model

DEFAULTS = {"base_digest": "", "v3": False, "v2": False, "cover_all": False, "architecture": "convnext_tiny", "seed": 1337, "input_size": 384, "epochs": 15, "batch_per_gpu": 8,
            "accumulation": 2, "learning_rate": 0.0001, "weight_decay": 0.05,
            "num_workers": 2, "minimum_per_subtype_split": 20,
            "pretrained": True, "require_two_gpus": True}


def stop_for_budget(deadline, now, epoch_seconds):
    # Allow 20% variation in the next epoch. The caller reserves export time separately.
    return bool(deadline and now + 1.2 * epoch_seconds >= deadline)


def validate_config(supplied):
    unknown = set(supplied) - set(DEFAULTS)
    if unknown:
        raise ValueError(f"Unknown training configuration fields: {sorted(unknown)}")
    config = {**DEFAULTS, **supplied}
    bounds = {"seed": (0, 2**31 - 1), "input_size": (32, 1024), "epochs": (1, 1000),
              "batch_per_gpu": (1, 256), "accumulation": (1, 128), "num_workers": (0, 16),
              "minimum_per_subtype_split": (1, 1000000)}
    for key, (low, high) in bounds.items():
        if type(config[key]) is not int or not low <= config[key] <= high:
            raise ValueError(f"Invalid {key}: expected integer between {low} and {high}")
    if config["architecture"] not in ("convnext_tiny", "vit_l32_23"):
        raise ValueError("Unknown architecture")
    if config["architecture"] == "vit_l32_23" and config["input_size"] != 512:
        raise ValueError("Expected input_size 512 for ViT")
    if config["input_size"] % 32:
        raise ValueError("input_size must be divisible by 32")
    for key in ("learning_rate", "weight_decay"):
        if not isinstance(config[key], (int, float)) or not math.isfinite(config[key]) or not 0 < config[key] <= 1:
            raise ValueError(f"Invalid {key}")
    for key in ("pretrained", "require_two_gpus", "cover_all", "v2", "v3"):
        if type(config[key]) is not bool:
            raise ValueError(f"Invalid {key}")
    if config["v3"] and not config["v2"]:
        raise ValueError("V3 requires checkpoint transfer")
    if config["v2"] and (config["pretrained"] or not config["cover_all"] or config["architecture"] != "vit_l32_23"):
        raise ValueError("V2 requires the full-coverage ViT configuration without ImageNet initialization")
    return config


def validate_resume(checkpoint, digest, config, world_size):
    if checkpoint.get("dataset_digest") != digest:
        raise ValueError("Resume dataset differs from checkpoint")
    if checkpoint.get("config") != config or checkpoint.get("world_size") != world_size:
        raise ValueError("Resume training configuration or world size differs from checkpoint")


def rng_state(device):
    state = np.random.get_state()
    return {"python": random.getstate(), "numpy": [state[0], state[1].tolist(), state[2], state[3], state[4]],
            "torch": torch.get_rng_state(), "cuda": torch.cuda.get_rng_state(device) if device.type == "cuda" else None}


def restore_rng(state, device):
    random.setstate(state["python"])
    n = state["numpy"]
    np.random.set_state((n[0], np.array(n[1], dtype=np.uint32), n[2], n[3], n[4]))
    torch.set_rng_state(state["torch"])
    if state["cuda"] is not None and device.type == "cuda":
        torch.cuda.set_rng_state(state["cuda"], device)


def save_checkpoint(path, checkpoint):
    path = Path(path)
    temp = path.with_name(path.name + ".tmp")
    torch.save(checkpoint, temp)
    temp.replace(path)
    path.with_suffix(path.suffix + ".sha256").write_text(digest_file(path) + "\n")


def load_checkpoint(path):
    path = Path(path)
    expected = path.with_suffix(path.suffix + ".sha256").read_text().strip()
    if digest_file(path) != expected:
        raise ValueError("Checkpoint integrity check failed")
    return torch.load(path, map_location="cpu", weights_only=True)


@torch.no_grad()
def predict(model, rows, size, device, batch_size=16, workers=0):
    model.eval()
    logits = []
    loader = DataLoader(Images(rows, size), batch_size=batch_size, num_workers=workers,
                        pin_memory=device.type == "cuda", generator=torch.Generator().manual_seed(0))
    for images, _ in loader:
        with torch.autocast(device_type=device.type, dtype=torch.float16, enabled=device.type == "cuda"):
            output = model(images.to(device, non_blocking=True))
        if not torch.isfinite(output).all():
            raise ValueError("Nonfinite validation logits")
        logits.append(output.float().cpu().numpy())
    if not logits:
        raise ValueError("Evaluation split is empty")
    return np.concatenate(logits)


def parallel_validation(model, rows, size, device, batch_size, workers):
    """Contiguous slices preserve order. Gather only two logits per image."""
    world = dist.get_world_size() if dist.is_initialized() else 1
    rank = dist.get_rank() if world > 1 else 0
    if world == 1:
        return predict(model, rows, size, device, batch_size, workers)
    width = math.ceil(len(rows) / world)
    local = rows[rank * width:(rank + 1) * width]
    padded = torch.zeros((width, 2), device=device)
    if local:
        padded[:len(local)] = torch.from_numpy(predict(model, local, size, device, batch_size, workers)).to(device)
    gathered = [torch.empty_like(padded) for _ in range(world)]
    dist.all_gather(gathered, padded)
    return torch.cat(gathered)[:len(rows)].cpu().numpy()


def validation_loss(logits, rows):
    """Equal weight to original class and mean alteration-subtype loss."""
    from training.evaluation import probabilities
    probs = probabilities(logits)
    losses = -np.log(np.clip(probs[np.arange(len(rows)), [r["label"] for r in rows]], 1e-12, 1))
    types = sorted({r["subtype"] for r in rows if r["label"] == 1})
    real = [i for i, r in enumerate(rows) if r["label"] == 0]
    if not real or not types:
        raise ValueError("Validation needs both classes")
    fake = [float(losses[[i for i, r in enumerate(rows) if r["subtype"] == subtype]].mean()) for subtype in types]
    return (float(losses[real].mean()) + float(np.mean(fake))) / 2


def run(config, rows, output, *, resume=None, cpu_smoke=False, init_from=None):
    config = validate_config(config)
    if config["v2"] != bool(init_from) or (init_from and resume):
        raise ValueError("V2 requires --init-from best.pt and a fresh optimizer, without --resume")
    rank, local_rank, world = int(os.getenv("RANK", "0")), int(os.getenv("LOCAL_RANK", "0")), int(os.getenv("WORLD_SIZE", "1"))
    cuda = torch.cuda.is_available() and not cpu_smoke
    if config["require_two_gpus"] and (not cuda or world != 2 or torch.cuda.device_count() < 2):
        raise RuntimeError("Full training requires torchrun --nproc_per_node=2 and two visible CUDA GPUs")
    if not cuda and not cpu_smoke:
        raise RuntimeError("CUDA unavailable. CPU execution is allowed only for an explicit smoke test")
    if cpu_smoke and config["pretrained"]:
        raise ValueError("CPU smoke tests must set pretrained=false and must not be presented as trained detectors")
    device = torch.device(f"cuda:{local_rank}" if cuda else "cpu")
    if cuda:
        torch.cuda.set_device(device)
        torch.cuda.set_per_process_memory_fraction(0.80, device)
    else:
        torch.set_num_threads(2)
    if world > 1:
        dist.init_process_group("nccl" if cuda else "gloo", timeout=timedelta(minutes=45))
    try:
        v3 = config["v3"]
        if v3:
            from training.v3 import check
            check(rows)
        else:
            require_coverage(rows, config["minimum_per_subtype_split"])
        digest = manifest_digest(rows)
        for row in rows[rank::world]:
            if digest_file(row["path"]) != row["sha256"]:
                raise ValueError("Dataset content changed after preparation")
        train_rows, val_rows = [r for r in rows if r["split"] == "train"], [r for r in rows if r["split"] == "val"]
        output = Path(output)
        if rank == 0:
            if (output / "last.pt").exists() and not resume:
                raise ValueError("Checkpoint output already exists; resume it or use a new experiment directory")
            output.mkdir(parents=True, exist_ok=True)
            atomic_json(output / "run-config.json", config)
        if world > 1:
            dist.barrier()
        seed = config["seed"]
        random.seed(seed)
        np.random.seed(seed)
        torch.manual_seed(seed)
        torch.backends.cudnn.benchmark = False
        raw_model = build_model(config["pretrained"] and rank == 0 and not resume, config["architecture"])
        parent = None
        if init_from:
            from training.v2 import focus, focus_weights, initialize, validation_summary
            if v3:
                from training.v3 import focus_weights, validation_summary
                if rank == 0:
                    parent = initialize(raw_model, init_from, config["base_digest"])
            else:
                if rank == 0:
                    parent = initialize(raw_model, init_from, digest)
                train_rows = focus(train_rows)
        raw_model.to(device)
        deadline = float(os.getenv("AUTHENTITRACE_TRAIN_UNTIL", "0"))
        model = DistributedDataParallel(raw_model, device_ids=[local_rank] if cuda else None, gradient_as_bucket_view=True) if world > 1 else raw_model
        params = model.parameters()
        if v3:
            params = [{"params": [p for n,p in raw_model.named_parameters() if not n.startswith("heads.")]},
                      {"params": raw_model.heads.parameters(), "lr": 2e-5}]
        optimizer = torch.optim.AdamW(params, lr=config["learning_rate"], weight_decay=config["weight_decay"], foreach=False, fused=cuda)
        scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, T_max=config["epochs"])
        scaler = torch.amp.GradScaler("cuda", enabled=cuda)
        start_epoch, best_loss, history = 0, float("inf"), []
        random.seed(seed + rank)
        np.random.seed(seed + rank)
        torch.manual_seed(seed + rank)
        if resume:
            state = load_checkpoint(resume)
            validate_resume(state, digest, config, world)
            raw_model.load_state_dict(state["model"])
            optimizer.load_state_dict(state["optimizer"])
            scheduler.load_state_dict(state["scheduler"])
            scaler.load_state_dict(state["scaler"])
            start_epoch, best_loss, history = state["epoch"] + 1, state["best_loss"], state["history"]
            restore_rng(state["rng"][rank], device)
            del state
        sampler = JointSampler(train_rows, rank, world, config["batch_per_gpu"], config["accumulation"], seed, config["cover_all"])
        weights = None
        if init_from:
            weights = focus_weights(train_rows)
            initial = parallel_validation(raw_model, val_rows, config["input_size"], device, 16, 1 if cuda else 0)
            baseline = validation_summary(initial, val_rows)
            best_loss = float("inf") if v3 else baseline["selection_loss"]
            if rank == 0:
                parent["validation"] = baseline
                print(json.dumps({"v1_baseline": parent}), flush=True)
                if not v3:
                    save_checkpoint(output / "best.pt", {
                    "model": raw_model.state_dict(), "config": config, "epoch": -1, "history": [],
                    "parent": parent, "dataset_digest": digest, "cpu_smoke": cpu_smoke,
                    "best_loss": best_loss, "trainable_parameters": sum(p.numel() for p in raw_model.parameters())})
        elif config["cover_all"]:
            # Equal mass for originals and edits, then equal weight for each edit category.
            counts = Counter(r["subtype"] for r in train_rows)
            weights = torch.tensor([len(train_rows) / (2 * counts[r["subtype"]] * (len(counts)-1 if r["label"] else 1))
                                    for r in train_rows], dtype=torch.float32)
        loader = DataLoader(Images(train_rows, config["input_size"], weights, augment=v3), batch_size=config["batch_per_gpu"], sampler=sampler,
                            num_workers=config["num_workers"], pin_memory=cuda, drop_last=True,
                            persistent_workers=config["num_workers"] > 0)
        if rank == 0:
            print(json.dumps({"trainable_parameters": sum(p.numel() for p in raw_model.parameters()),
                              "training_samples": len(train_rows), "sampled_per_epoch": sampler.total,
                              "effective_batch": config["batch_per_gpu"] * world * config["accumulation"],
                              "cpu_smoke": cpu_smoke}), flush=True)
        if v3:
            from training.v3 import lr_factor
            total_steps = len(loader) // config["accumulation"] * config["epochs"]
            scheduler = torch.optim.lr_scheduler.LambdaLR(optimizer, lambda step: lr_factor(step,total_steps))
        for epoch in range(start_epoch, config["epochs"]):
            sampler.set_epoch(epoch)
            model.train()
            optimizer.zero_grad(set_to_none=True)
            if cuda:
                torch.cuda.synchronize(device)
            started = time.perf_counter()
            total_loss = torch.zeros((), device=device)
            processed = 0
            for step, (images, labels, *mass) in enumerate(loader):
                processed += len(labels) * world
                sync = (step + 1) % config["accumulation"] == 0
                manager = model.no_sync() if world > 1 and not sync else contextlib.nullcontext()
                with manager:
                    with torch.autocast(device_type=device.type, dtype=torch.float16, enabled=cuda):
                        logits = model(images.to(device, non_blocking=True))
                        losses = torch.nn.functional.cross_entropy(logits, labels.to(device, non_blocking=True), reduction="none", label_smoothing=.05 if v3 else 0.)
                        loss = (losses * mass[0].to(device, non_blocking=True)).mean() if mass else losses.mean()
                    finite = torch.isfinite(loss).to(torch.int32)
                    if world > 1:
                        dist.all_reduce(finite, op=dist.ReduceOp.MIN)
                    if not finite.item():
                        raise ValueError("Nonfinite training loss on at least one rank")
                    scaler.scale(loss / config["accumulation"]).backward()
                total_loss += loss.detach()
                if sync:
                    scaler.unscale_(optimizer)
                    torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
                    scale = scaler.get_scale()
                    scaler.step(optimizer)
                    scaler.update()
                    if v3 and scaler.get_scale() >= scale:
                        scheduler.step()
                    optimizer.zero_grad(set_to_none=True)
                    if init_from and rank == 0 and (step + 1) % (config["accumulation"] * 250) == 0:
                        print(json.dumps({"epoch": epoch, "processed": processed, "planned": sampler.total,
                                          "images_per_second": processed / (time.perf_counter() - started)}), flush=True)
                    if deadline and (step + 1) % (config["accumulation"] * 10) == 0:
                        halt = torch.tensor(int(time.time() >= deadline), device=device)
                        if world > 1:
                            dist.all_reduce(halt, op=dist.ReduceOp.MAX)
                        if halt.item():
                            break
            if cuda:
                torch.cuda.synchronize(device)
            elapsed = time.perf_counter() - started
            if world > 1:
                dist.all_reduce(total_loss)
            if not v3:
                scheduler.step()
            states = [None] * world if rank == 0 else None
            if world > 1:
                dist.gather_object(rng_state(device), states, dst=0)
            else:
                states = [rng_state(device)]
            logits = parallel_validation(raw_model, val_rows, config["input_size"], device,
                                         max(16, config["batch_per_gpu"]) if cuda else config["batch_per_gpu"],
                                         1 if cuda else 0)
            if rank == 0:
                focus_stats = validation_summary(logits, val_rows) if init_from else None
                val_loss = focus_stats["selection_loss"] if init_from else validation_loss(logits, val_rows)
                improved = val_loss < best_loss
                best_loss = min(best_loss, val_loss)
                record = {"epoch": epoch, "train_loss": total_loss.item() / ((step + 1) * world),
                          "validation_macro_nll": focus_stats["macro_nll"] if init_from else val_loss, "training_seconds": elapsed,
                          "images_per_second": processed / elapsed, "processed": processed,
                          "partial_epoch": processed < sampler.total,
                          "peak_reserved_gib": torch.cuda.max_memory_reserved(device) / 2**30 if cuda else 0,
                          "remaining_training_hours_estimate": elapsed * (config["epochs"] - epoch - 1) / 3600}
                if init_from:
                    record.update(focus_stats, selected=improved)
                history.append(record)
                checkpoint = {"parent": parent, "model": raw_model.state_dict(), "optimizer": optimizer.state_dict(),
                              "scheduler": scheduler.state_dict(), "scaler": scaler.state_dict(), "rng": states,
                              "epoch": epoch, "best_loss": best_loss, "history": history,
                              "config": config, "world_size": world, "dataset_digest": digest,
                              "cpu_smoke": cpu_smoke, "trainable_parameters": sum(p.numel() for p in raw_model.parameters()),
                              "torch_version": str(torch.__version__)}
                save_checkpoint(output / "last.pt", checkpoint)
                if improved:
                    # last.pt is replaced atomically each epoch, so this link preserves the best inode.
                    link = output / "best.pt.next"
                    link.unlink(missing_ok=True)
                    try:
                        os.link(output / "last.pt", link)
                        link.replace(output / "best.pt")
                        (output / "best.pt.sha256").write_bytes((output / "last.pt.sha256").read_bytes())
                    except OSError:
                        link.unlink(missing_ok=True)
                        save_checkpoint(output / "best.pt", checkpoint)
                atomic_json(output / "history.json", history)
                print(json.dumps(record), flush=True)
            if world > 1:
                dist.barrier()
            if deadline:
                halt = torch.tensor(int(stop_for_budget(deadline, time.time(), time.perf_counter() - started)), device=device)
                if world > 1:
                    dist.all_reduce(halt, op=dist.ReduceOp.MAX)
                if halt.item():
                    if rank == 0:
                        print("Time budget reached. Exporting the best available checkpoint.", flush=True)
                    break
    finally:
        if dist.is_initialized():
            dist.destroy_process_group()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--resume", type=Path)
    parser.add_argument("--init-from", type=Path)
    parser.add_argument("--cpu-smoke", action="store_true")
    args = parser.parse_args()
    run(json.loads(args.config.read_text()), json.loads(args.manifest.read_text()), args.output,
        resume=args.resume, cpu_smoke=args.cpu_smoke, init_from=args.init_from)


if __name__ == "__main__":
    main()
