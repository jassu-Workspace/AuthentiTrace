"""Trained image detector, run with ONNX Runtime.

Loads IMAGE_MODEL_PATH, or backend/models/detector.onnx when that file exists. An empty IMAGE_MODEL_PATH turns it off.

Model file: any ONNX classifier taking one image and returning two logits or probabilities.
Sidecar `<model>.json` describes how to feed it:
  {"version": "my-model-2026-01", "input_size": [224, 224], "mean": [0.485, 0.456, 0.406],
   "std": [0.229, 0.224, 0.225], "real_index": 0, "confidence": 0.7}
`confidence` is how much weight the signal gets. Measure it on the validation split (backend/eval) and set it
there; until then keep it modest. Install onnxruntime (requirements-ml.txt).
"""
import hashlib
import json
import os
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, Optional

import numpy as np
from PIL import Image

from app.schemas.verification import SignalResult
from app.signals.base import ISignalPlugin

DEFAULT_MODEL_PATH = Path(__file__).resolve().parents[2] / "models" / "detector.onnx"


ROTATE = {2: Image.Transpose.FLIP_LEFT_RIGHT, 3: Image.Transpose.ROTATE_180, 4: Image.Transpose.FLIP_TOP_BOTTOM,
          5: Image.Transpose.TRANSPOSE, 6: Image.Transpose.ROTATE_270, 7: Image.Transpose.TRANSVERSE,
          8: Image.Transpose.ROTATE_90}


def upright(image):
    """Apply the EXIF rotation tag only. ImageOps.exif_transpose raises on damaged tags. Keep in step with training/data.py."""
    try:
        method = ROTATE.get(image.getexif().get(274))
    except Exception:  # unreadable EXIF carries no rotation
        method = None
    return image if method is None else image.transpose(method)


def _softmax(x: np.ndarray) -> np.ndarray:
    e = np.exp(x - np.max(x))
    return e / e.sum()


class OnnxImageDetector(ISignalPlugin):
    def __init__(self, model_path: str, sidecar_path: Optional[str] = None):
        import onnxruntime as ort  # imported here so installs without ML packages still run

        self.model_path = model_path
        with open(sidecar_path or os.path.splitext(model_path)[0] + ".json", encoding="utf-8") as f:
            self.cfg: Dict[str, Any] = json.load(f)
        with open(model_path, "rb") as f:
            self.model_hash = hashlib.file_digest(f, "sha256").hexdigest()
        if self.cfg.get("model_sha256", self.model_hash) != self.model_hash:
            raise ValueError("The model file does not match its sidecar JSON. Replace both files together.")
        self.session = ort.InferenceSession(model_path, providers=["CPUExecutionProvider"])
        self.input_name = self.session.get_inputs()[0].name

    @property
    def name(self) -> str:
        return "ModelSignal"

    @property
    def version(self) -> str:
        return f"{self.cfg.get('version', 'unversioned')}@{self.model_hash[:12]}"

    def _predict_real(self, media_path: str) -> float:
        width, height = self.cfg.get("input_size", [224, 224])
        with Image.open(media_path) as img:
            rgb = upright(img).convert("RGB")
            if self.cfg.get("thumbnail"):  # repeat the downscale used to prepare the training images
                rgb.thumbnail((self.cfg["thumbnail"], self.cfg["thumbnail"]))
            arr = np.asarray(rgb.resize((width, height), Image.Resampling.BILINEAR), dtype=np.float32) / 255.0
        arr = (arr - np.array(self.cfg.get("mean", [0, 0, 0]), dtype=np.float32)) / np.array(
            self.cfg.get("std", [1, 1, 1]), dtype=np.float32
        )
        batch = np.transpose(arr, (2, 0, 1))[None].astype(np.float32)  # NCHW
        out = np.asarray(self.session.run(None, {self.input_name: batch})[0]).reshape(-1)
        probs = out if (out.min() >= 0 and abs(out.sum() - 1.0) < 1e-3) else _softmax(out)
        return float(probs[int(self.cfg.get("real_index", 0))])

    async def analyze(self, media_path: str, file_hash: str) -> SignalResult:
        try:
            p_real = self._predict_real(media_path)
        except Exception as exc:  # not an image, corrupt file, or a model/input mismatch
            return SignalResult(
                plugin_name=self.name, score=50.0, confidence=0.0,
                reasoning="The trained detector could not read this file, so it carries no evidence.",
                metadata={"error": type(exc).__name__, "model_version": self.version},
            )
        confidence = float(self.cfg.get("confidence", 0.6))
        reasoning = f"Trained detector estimates {p_real:.0%} probability the image is real."
        if confidence <= 0:
            reasoning += " This model is experimental, so its estimate does not count toward the verdict."
        return SignalResult(
            plugin_name=self.name,
            score=round(p_real * 100.0, 2),
            confidence=confidence,
            reasoning=reasoning,
            metadata={"p_real": round(p_real, 4), "model_version": self.version},
        )


@lru_cache(maxsize=1)  # reports and the OpenAI-compatible API share one copy in memory
def load_configured_detector() -> Optional[OnnxImageDetector]:
    path = os.getenv("IMAGE_MODEL_PATH", str(DEFAULT_MODEL_PATH) if DEFAULT_MODEL_PATH.exists() else "")
    return OnnxImageDetector(path) if path else None
