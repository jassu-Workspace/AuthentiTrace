"""How the installed image model is found, shared, verified and reported."""
import hashlib
import json

import pytest
from PIL import Image

from test_phase4_detection import build_tiny_model


@pytest.fixture
def install(tmp_path, monkeypatch):
    from app.signals import onnx_detector

    def run(**sidecar):
        path = tmp_path / "models" / "detector.onnx"
        path.parent.mkdir()
        build_tiny_model(path)
        cfg = dict(version="tiny", input_size=[8, 8], real_index=0, confidence=0.0,
                   model_sha256=hashlib.sha256(path.read_bytes()).hexdigest())
        path.with_suffix(".json").write_text(json.dumps({**cfg, **sidecar}))
        monkeypatch.setattr(onnx_detector, "DEFAULT_MODEL_PATH", path)
        monkeypatch.delenv("IMAGE_MODEL_PATH", raising=False)
        onnx_detector.load_configured_detector.cache_clear()
        return path

    yield run
    onnx_detector.load_configured_detector.cache_clear()


def test_installed_model_is_found_and_loaded_once_for_reports_and_api(install):
    from app.services import model_inference
    from app.signals.onnx_detector import load_configured_detector
    install()
    detector = load_configured_detector()
    assert detector is not None
    assert model_inference.get_detector() is detector  # a second copy costs gigabytes


def test_empty_setting_turns_the_installed_model_off(install, monkeypatch):
    from app.signals.onnx_detector import load_configured_detector
    install()
    monkeypatch.setenv("IMAGE_MODEL_PATH", "")
    assert load_configured_detector() is None


def test_model_that_does_not_match_its_sidecar_is_refused(install):
    from app.signals.onnx_detector import load_configured_detector
    install(model_sha256="0" * 64)
    with pytest.raises(ValueError, match="does not match"):
        load_configured_detector()


@pytest.mark.asyncio
async def test_unproven_model_is_reported_but_cannot_change_the_verdict(install, tmp_path):
    from app.schemas.verification import SignalResult
    from app.services.scoring_engine import calculate_trust_score
    from app.signals.onnx_detector import load_configured_detector
    install()
    photo = tmp_path / "photo.png"
    Image.new("RGB", (32, 32), (255, 0, 0)).save(photo)
    result = await load_configured_detector().analyze(str(photo), "h")
    assert result.confidence == 0.0 and result.metadata["p_real"] > 0.9
    assert "does not count toward the verdict" in result.reasoning
    other = SignalResult(plugin_name="ContentSignal", score=20.0, confidence=1.0, reasoning="")
    weights = {"ModelSignal": 2.0, "ContentSignal": 1.5}
    assert calculate_trust_score([other, result], weights) == calculate_trust_score([other], weights)
