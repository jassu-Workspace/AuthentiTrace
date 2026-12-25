import pytest


def test_release_rejects_incomplete_scope_and_review_everything():
    from training.finish import quality_gate
    report = {"overall": {"ece": 0.01, "manual_review_rate": 1.0, "false_alarm_upper95": 0.01}, "by_subtype": {}}
    failures = quality_gate(report, {"automatic_decisions_enabled": False}, {"max_error": 0.05,
                               "max_ece": 0.05, "max_review_rate": 0.6, "minimum_test_per_subtype": 100,
                               "minimum_fake_recall": 0.8})
    assert any("face_morph" in f for f in failures)
    assert any("review" in f.lower() for f in failures)
    assert any("automatic" in f.lower() for f in failures)


def test_final_test_lock_does_not_allow_a_second_checkpoint(tmp_path):
    from training.finish import claim_final_test
    claim_final_test(tmp_path, "checkpoint-a", "dataset-a")
    with pytest.raises(ValueError, match="already"):
        claim_final_test(tmp_path, "checkpoint-b", "dataset-a")
