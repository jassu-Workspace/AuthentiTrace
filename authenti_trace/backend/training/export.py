"""Calibrated two-class export, parity checks, and a sidecar compatible with AuthentiTrace."""
from pathlib import Path

import numpy as np
import torch

from training.data import atomic_json, digest_file
from training.model import MEAN, STD


class CalibratedClassifier(torch.nn.Module):
    def __init__(self, model, temperature, bias=0.0):
        super().__init__()
        if not 0.05 <= temperature <= 20:
            raise ValueError("Invalid calibration temperature")
        if not np.isfinite(bias) or abs(bias) > 12:
            raise ValueError("Invalid calibration offset")
        self.register_buffer("offset", torch.tensor([bias, 0.0], dtype=torch.float32))
        self.model, self.temperature = model, float(temperature)

    def forward(self, image):
        return torch.softmax(self.model(image) / self.temperature + self.offset, dim=1)


def export_onnx(model, path, samples, *, temperature, metadata, bias=0.0):
    import onnx
    import onnxruntime as ort
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    samples = np.asarray(samples, dtype=np.float32)
    if samples.ndim != 4 or samples.shape[1] != 3 or not np.isfinite(samples).all() or len(samples) < 2:
        raise ValueError("Export needs at least two finite NCHW image tensors")
    wrapper = CalibratedClassifier(model.cpu().float().eval(), temperature, bias).eval()
    temp = path.with_name(path.stem + ".pending.onnx")
    # Export the standard attention operations instead of a fused CPU-only kernel.
    fastpath = torch.backends.mha.get_fastpath_enabled()
    torch.backends.mha.set_fastpath_enabled(False)
    try:
        torch.onnx.export(wrapper, torch.from_numpy(samples[:1]), str(temp), input_names=["image"],
                      output_names=["probabilities"], dynamic_axes={"image": {0: "batch"}, "probabilities": {0: "batch"}},
                      opset_version=17, dynamo=False)
    finally:
        torch.backends.mha.set_fastpath_enabled(fastpath)
    onnx.checker.check_model(str(temp))
    session = ort.InferenceSession(str(temp), providers=["CPUExecutionProvider"])
    actual = session.run(None, {"image": samples})[0]
    with torch.no_grad():
        expected = wrapper(torch.from_numpy(samples)).numpy()
    error = float(np.max(np.abs(expected - actual)))
    if actual.shape != (len(samples), 2) or not np.isfinite(actual).all() or error > 1e-4:
        temp.unlink(missing_ok=True)
        raise ValueError(f"ONNX prediction parity failed: max absolute error {error}")
    temp.replace(path)
    sidecar = {**metadata, "input_size": [samples.shape[3], samples.shape[2]], "mean": list(MEAN), "std": list(STD),
               "real_index": 0, "output_kind": "probabilities", "temperature": temperature, "original_logit_offset": bias,
               "model_sha256": digest_file(path), "parity_max_abs_error": error,
               "confidence": float(metadata.get("confidence", 0.0))}
    atomic_json(path.with_suffix(".json"), sidecar)
    return sidecar
