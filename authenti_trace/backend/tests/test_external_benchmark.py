"""The report must rank correctly, use the model's own thresholds, and keep small groups honest."""
import pytest


def row(label, p_real, action="APPROVE", source="a", transform="clean", confidence=0.0):
    return dict(label=label, generator=source, transform=transform, action=action, score=90.0, latency_s=0.5,
                signals={"ModelSignal": {"score": p_real * 100, "confidence": confidence}})


def test_report_separates_the_model_from_the_app():
    from eval.external_benchmark import report
    rows = [row("real", .99), row("real", .5), row("fake", .1), row("fake", .95)]
    result = report(rows, {"approve": .938, "reject": .172})["clean"]["all"]
    assert result["model"]["roc_auc"] == pytest.approx(.75)
    assert result["model"]["fakes_approved"] == .5 and result["model"]["real_flagged"] == 0
    assert result["model"]["sent_to_review"] == .25
    assert result["app"]["fakes_approved"] == 1 and result["app"]["real_approved"] == 1
    assert result["real_n"] == 2 and result["fake_n"] == 2


def test_single_class_source_has_no_auc():
    from eval.external_benchmark import report
    rows = [row("fake", .1, source="swap"), row("fake", .2, source="swap")]
    result = report(rows, {"approve": .9, "reject": .1})["clean"]["swap"]
    assert result["model"]["roc_auc"] is None and result["model"]["real_flagged"] is None
    assert result["model"]["fakes_caught_at_half"] == 1


def test_missing_model_is_an_error():
    from eval.external_benchmark import report
    rows = [dict(row("real", .5), signals={})]
    with pytest.raises(ValueError, match="ModelSignal"):
        report(rows, {"approve": .9, "reject": .1})
