"""One two-class model and identical training/serving image preprocessing."""
import math
from collections import Counter

import numpy as np
import torch
from PIL import Image, ImageEnhance
from torch.utils.data import Dataset, Sampler
from torchvision.models import ConvNeXt_Tiny_Weights, convnext_tiny

from training.data import upright

MEAN = (0.485, 0.456, 0.406)
STD = (0.229, 0.224, 0.225)


def build_model(pretrained=True, architecture="convnext_tiny"):
    if architecture == "vit_l32_23":
        from torchvision.models import ViT_L_32_Weights, vit_l_32
        from torchvision.models.vision_transformer import interpolate_embeddings
        model = vit_l_32(weights=None, image_size=512)
        if pretrained:
            weights = ViT_L_32_Weights.IMAGENET1K_V1.get_state_dict(
                progress=True, check_hash=True, map_location="cpu", weights_only=True)
            model.load_state_dict(interpolate_embeddings(512, 32, weights))
        model.encoder.layers = model.encoder.layers[:-1]
        model.heads.head = torch.nn.Linear(1024, 2)
        return model
    if architecture != "convnext_tiny":
        raise ValueError("Unknown architecture")
    model = convnext_tiny(weights=ConvNeXt_Tiny_Weights.DEFAULT if pretrained else None)
    model.classifier[-1] = torch.nn.Linear(model.classifier[-1].in_features, 2)
    return model


def preprocess(path, size, brightness_factor=None, augment=False, challenge=None):
    with Image.open(path) as image:
        rgb = upright(image).convert("RGB")
        if challenge:
            from training.v3 import stress
            rgb=stress(rgb,challenge)
        if augment:
            from training.v3 import augment as transform
            rgb = transform(rgb)
        if brightness_factor is not None:
            rgb = ImageEnhance.Brightness(rgb).enhance(brightness_factor)
        array = np.asarray(rgb.resize((size, size), Image.Resampling.BILINEAR), dtype=np.float32) / 255.0
    array = (array - np.array(MEAN, dtype=np.float32)) / np.array(STD, dtype=np.float32)
    return torch.from_numpy(np.ascontiguousarray(array.transpose(2, 0, 1)))


class Images(Dataset):
    def __init__(self, rows, size, weights=None, augment=False):
        self.augment = augment
        self.weights = weights
        self.rows, self.size = rows, size

    def __len__(self):
        return len(self.rows)

    def __getitem__(self, index):
        row = self.rows[index]
        sample = preprocess(row["path"], self.size, row.get("brightness_factor"), self.augment, row.get("challenge")), int(row["label"])
        return sample if self.weights is None else (*sample, self.weights[index])


class JointSampler(Sampler):
    """Half originals, half alterations spread equally across subtypes; shard one global draw."""
    def __init__(self, rows, rank, world_size, batch_size, accumulation, seed=1337, cover_all=False):
        self.cover_all = cover_all
        if not rows or not 0 <= rank < world_size or min(batch_size, accumulation) < 1:
            raise ValueError("Invalid joint sampler inputs")
        counts = Counter(r["subtype"] for r in rows)
        fake_types = len(counts) - int("original" in counts)
        if "original" not in counts or fake_types == 0:
            raise ValueError("Joint sampling requires originals and alterations")
        self.weights = torch.tensor([1 / counts[r["subtype"]] / (1 if r["subtype"] == "original" else fake_types)
                                     for r in rows], dtype=torch.double)
        quantum = world_size * batch_size * accumulation
        self.total = math.ceil(len(rows) / quantum) * quantum
        self.rank, self.world_size, self.seed, self.epoch = rank, world_size, seed, 0

    def __len__(self):
        return self.total // self.world_size

    def set_epoch(self, epoch):
        self.epoch = epoch

    def __iter__(self):
        generator = torch.Generator().manual_seed(self.seed + self.epoch)
        if self.cover_all:
            order = torch.randperm(len(self.weights), generator=generator).tolist()
            indices = (order * math.ceil(self.total / len(order)))[:self.total]
        else:
            indices = torch.multinomial(self.weights, self.total, replacement=True, generator=generator).tolist()
        return iter(indices[self.rank::self.world_size])
