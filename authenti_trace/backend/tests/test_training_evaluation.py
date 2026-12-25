import numpy as np
import pytest


def test_auc_handles_ties_and_rejects_nonfinite_probabilities():
    from training.evaluation import summarize
    rows = [{"label": 0, "subtype": "original", "source": "s", "p_real": 0.5},
            {"label": 1, "subtype": "face_morph", "source": "s", "p_real": 0.5}]
    result = summarize(rows, {"approve": 0.9, "reject": 0.1})
    assert result["overall"]["roc_auc_fake"] == 0.5
    assert result["overall"]["manual_review_rate"] == 1.0
    with pytest.raises(ValueError, match="finite"):
        summarize([{**rows[0], "p_real": float("nan")}], {"approve": 0.9, "reject": 0.1})


def test_temperature_fitting_never_uses_test_rows():
    from training.evaluation import fit_temperature
    with pytest.raises(ValueError, match="calibration"):
        fit_temperature(np.array([[2., -2.], [-2., 2.]]), np.array([0, 1]), split="test")
    t = fit_temperature(np.array([[4., -4.], [-4., 4.], [1., -1.], [-1., 1.]]),
                        np.array([0, 1, 1, 0]), split="calibration")
    assert 0.05 <= t <= 20.0


def test_insufficient_data_cannot_authorize_auto_approval():
    from training.evaluation import choose_thresholds
    rows = [{"label": 0, "subtype": "original", "p_real": 0.99},
            {"label": 1, "subtype": "face_morph", "p_real": 0.01}]
    policy = choose_thresholds(rows, max_error=0.05, minimum_per_class=20)
    assert policy["approve"] > 1 and policy["reject"] < 0
    assert policy["automatic_decisions_enabled"] is False


def test_metrics_distinguish_false_approval_from_review():
    from training.evaluation import summarize
    rows = [{"label": 0, "subtype": "original", "source": "camera", "p_real": 0.95},
            {"label": 0, "subtype": "original", "source": "camera", "p_real": 0.05},
            {"label": 1, "subtype": "splicing", "source": "tamper", "p_real": 0.95},
            {"label": 1, "subtype": "face_morph", "source": "morph", "p_real": 0.5}]
    r = summarize(rows, {"approve": 0.9, "reject": 0.1})
    assert r["overall"]["false_approval_rate"] == 0.5
    assert r["overall"]["false_alarm_rate"] == 0.5
    assert r["overall"]["manual_review_rate"] == 0.25
    assert r["by_subtype"]["splicing"]["false_approval_rate"] == 1.0
    assert r["by_subtype"]["face_morph"]["manual_review_rate"] == 1.0


def test_repeated_variants_do_not_inflate_independent_safety_evidence():
    from training.evaluation import choose_thresholds, summarize
    rows = [{"label": 0, "subtype": "original", "p_real": 0.99, "group": "one-original"}] * 100
    rows += [{"label": 1, "subtype": "splicing", "p_real": 0.01, "group": "one-fake"}] * 100
    policy = choose_thresholds(rows, minimum_per_class=20)
    assert policy["automatic_decisions_enabled"] is False
    metrics = summarize(rows, {"approve": 0.9, "reject": 0.1})
    assert metrics["by_subtype"]["splicing"]["independent_groups"] == 1
    assert metrics["by_subtype"]["splicing"]["false_approval_upper95"] > 0.5
