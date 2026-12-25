"""Bounded classifier-only inference for the OpenAI-compatible surface."""
import asyncio
import hashlib
import math
import tempfile
import threading
from pathlib import Path

from app.signals.onnx_detector import load_configured_detector as get_detector

_slots = threading.BoundedSemaphore(2)
_workers = set()


class ModelUnavailable(RuntimeError):
    pass


class ModelBusy(RuntimeError):
    pass


def validated_detector():
    try:
        detector = get_detector()
        if detector is None:
            return None
        cfg = detector.cfg
        expected = cfg.get("model_sha256")
        policy = cfg.get("decision_policy", {})
        approve, reject = float(policy["approve"]), float(policy["reject"])
        if (cfg.get("release_status") != "validated" or cfg.get("calibrated") is not True
                or cfg.get("scope_complete") is not True or cfg.get("quality_gate_passed") is not True
                or cfg.get("output_kind") != "probabilities" or cfg.get("real_index") != 0
                or expected != detector.model_hash or not math.isfinite(approve) or not math.isfinite(reject)
                or not -0.01 <= reject < approve <= 1.01):
            return None
        return detector
    except Exception:
        return None


def _predict(detector, content):
    try:
        # The worker owns the temporary file even if its HTTP caller disconnects.
        with tempfile.TemporaryDirectory(prefix="authentitrace-inference-") as directory:
            path = Path(directory) / "image"
            path.write_bytes(content)
            p_real = detector._predict_real(str(path))
        if not math.isfinite(p_real) or not 0 <= p_real <= 1:
            raise ModelUnavailable("Invalid detector output")
        policy = detector.cfg["decision_policy"]
        decision = "APPROVE" if p_real >= policy["approve"] else "FLAG" if p_real <= policy["reject"] else "MANUAL_REVIEW"
        limitation = "Single-image forensic estimate; it does not prove the absence of every past edit."
        unproven = detector.cfg.get("unproven_categories")
        if unproven:
            limitation += f" Not independently tested on: {', '.join(unproven)}."
        return {"p_original": round(p_real, 6), "p_altered_or_generated": round(1 - p_real, 6),
                "decision": decision, "model_version": detector.version,
                "file_sha256": hashlib.sha256(content).hexdigest(),
                "limitation": limitation}
    except Exception as exc:
        raise ModelUnavailable("Detector inference failed") from exc
    finally:
        _slots.release()


async def classify(content):
    detector = validated_detector()
    if detector is None:
        raise ModelUnavailable("No validated image detector is configured")
    if not _slots.acquire(blocking=False):
        raise ModelBusy("Inference capacity is busy")
    worker = asyncio.create_task(asyncio.to_thread(_predict, detector, content))
    _workers.add(worker)

    def completed(task):
        _workers.discard(task)
        if not task.cancelled():
            task.exception()  # Consume failures even when the HTTP caller has disconnected.

    worker.add_done_callback(completed)
    return await asyncio.shield(worker)
