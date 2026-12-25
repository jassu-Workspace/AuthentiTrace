"""Development-only calibration, locked final reporting, and honest release gating."""
import argparse
import copy
from concurrent.futures import ThreadPoolExecutor
import json
import platform
from pathlib import Path

import numpy as np

from training.data import SUBTYPES, atomic_json, digest_file, manifest_digest, require_coverage
from training.evaluation import choose_thresholds, fit_platt, fit_temperature, probabilities, summarize

GATES = {"max_error": 0.05, "max_ece": 0.05, "max_review_rate": 0.6,
         "minimum_test_per_subtype": 100, "minimum_fake_recall": 0.8}


def quality_gate(report, policy, gates, scope=SUBTYPES):
    failures = []
    for mode, metrics in report.get("stress_tests", {}).items():
        upper = metrics["overall"]["false_alarm_upper95"]
        if upper is None or upper > gates["max_error"]:
            failures.append(f"Real-image false-alarm confidence bound exceeds limit under stress: {mode}")
    overall = report["overall"]
    if not policy["automatic_decisions_enabled"]:
        failures.append("Automatic decision thresholds lack sufficient development evidence")
    if overall["ece"] > gates["max_ece"]:
        failures.append("Calibration ECE exceeds limit")
    if overall["manual_review_rate"] > gates["max_review_rate"]:
        failures.append("Manual review rate exceeds limit")
    if overall.get("false_alarm_upper95") is None or overall["false_alarm_upper95"] > gates["max_error"]:
        failures.append("Real-image false-alarm confidence bound exceeds limit")
    for subtype in dict.fromkeys((*scope, *report["by_subtype"])):
        metrics = report["by_subtype"].get(subtype)
        if metrics is None or metrics["independent_groups"] < gates["minimum_test_per_subtype"]:
            failures.append(f"Insufficient test evidence: {subtype}")
            continue
        if subtype != "original":
            if metrics["false_approval_upper95"] is None or metrics["false_approval_upper95"] > gates["max_error"]:
                failures.append(f"False approval confidence bound exceeds limit: {subtype}")
            if metrics["recall_fake"] is None or metrics["recall_fake"] < gates["minimum_fake_recall"]:
                failures.append(f"Classifier recall below limit: {subtype}")
    return failures


def claim_final_test(output, checkpoint_digest, dataset_digest):
    path = Path(output) / "final-test-lock.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    identity = {"checkpoint_sha256": checkpoint_digest, "dataset_digest": dataset_digest}
    # An interrupted export may repeat the same evaluation. Another model or a finished export may not.
    if path.exists() and not (path.parent / "detector.json").exists() and json.loads(path.read_text()) == identity:
        return
    try:
        with path.open("x", encoding="utf-8") as f:
            json.dump(identity, f, sort_keys=True)
    except FileExistsError:
        raise ValueError("Final test already claimed in this experiment. Do not retune against its results.") from None


def attach_probabilities(rows, logits, temperature, bias=0.0):
    return [{**r, "p_real": float(p)} for r, p in zip(rows, probabilities(logits, temperature, bias)[:, 0])]


def finish(checkpoint_path, manifest_path, output, *, gates=None):
    import torch
    import torchvision
    from training.export import export_onnx
    from training.model import build_model, preprocess
    from training.train import load_checkpoint, predict
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    gates = {**GATES, **(gates or {})}
    if set(gates) != set(GATES):
        raise ValueError("Unknown quality gate setting")
    rows = json.loads(Path(manifest_path).read_text())
    state = load_checkpoint(checkpoint_path)
    if manifest_digest(rows) != state["dataset_digest"]:
        raise ValueError("Export manifest differs from training dataset")
    v3 = state["config"].get("v3",False)
    if v3:
        from training.v3 import ROUTINE, SCOPE, check
        check(rows)
    else:
        require_coverage(rows, state["config"]["minimum_per_subtype_split"])
    # The locked manifest binds content; do not export against files changed after preparation.
    for r in rows:
        if digest_file(r["path"]) != r["sha256"]:
            raise ValueError("A dataset file changed after training preparation")
    arch = state["config"].get("architecture", "convnext_tiny")
    state.pop("optimizer", None)
    model = build_model(pretrained=False, architecture=arch)
    model.load_state_dict(state.pop("model"))
    device = torch.device("cuda:0" if torch.cuda.is_available() else "cpu")
    if device.type == "cpu":
        torch.set_num_threads(2)
    else:
        torch.cuda.set_per_process_memory_fraction(0.8, device)
    size = state["config"]["input_size"]
    subsets = {split: [r for r in rows if r["split"] == split] for split in ("val", "calibration", "test")}
    parallel = device.type == "cuda" and torch.cuda.device_count() >= 2
    if parallel:
        torch.cuda.set_per_process_memory_fraction(0.8, 1)
    # One persistent replica per GPU avoids copying the full model for every batch.
    replica = copy.deepcopy(model).to("cuda:1") if parallel else None
    model.to(device)

    def score(split):
        data = subsets[split]
        if replica is None or len(data) < 2:
            return predict(model, data, size, device)
        mid = len(data) // 2
        with ThreadPoolExecutor(max_workers=2) as pool:
            left = pool.submit(predict, model, data[:mid], size, device)
            right = pool.submit(predict, replica, data[mid:], size, torch.device("cuda:1"))
            return np.concatenate([left.result(), right.result()])

    calibration_logits = score("calibration")
    labels = np.array([r["label"] for r in subsets["calibration"]])
    is_v2 = state["config"].get("v2", False)
    if is_v2:
        temperature, bias = fit_platt(calibration_logits, labels, split="calibration")
    else:
        temperature, bias = fit_temperature(calibration_logits, labels, split="calibration"), 0.0
    val_logits = score("val")
    val_rows = attach_probabilities(subsets["val"], val_logits, temperature, bias)
    policy = choose_thresholds(val_rows, max_error=gates["max_error"], minimum_per_class=gates["minimum_test_per_subtype"])
    atomic_json(output / "development-policy.json", {"temperature": temperature, "original_logit_offset": bias, "decision_policy": policy, "gates": gates})
    claim_final_test(output, digest_file(checkpoint_path), state["dataset_digest"])
    test_logits = score("test")
    test_rows = attach_probabilities(subsets["test"], test_logits, temperature, bias)
    report = summarize(test_rows, policy)
    if v3:
        report.update(parent=state["parent"], selected_weights="V3", epoch=state["epoch"]+1,
                      evaluation_context="External source holdout. Routine edits count as real.")
        report["stress_tests"]={}
        for mode in ("low_light","blur","reshare"):
            subsets[mode]=[dict(r,challenge=mode) for r in subsets["test"]]
            metrics=summarize(attach_probabilities(subsets[mode],score(mode),temperature,bias),policy)
            report["stress_tests"][mode]={"overall":metrics["overall"],"by_source":metrics["by_source"]}
        atomic_json(output / "development-metrics.json", summarize(val_rows,policy))
    elif is_v2:
        report.update(parent=state["parent"], selected_weights="V1" if state["epoch"] < 0 else "V2",
                      selected_v2_epoch=state["epoch"] + 1 if state["epoch"] >= 0 else None,
                      evaluation_context="Reused V1 test split. Development comparison only.")
        print(json.dumps({"selected_weights": report["selected_weights"], "epoch": report["selected_v2_epoch"],
                          "temperature": temperature, "original_logit_offset": bias}), flush=True)
    failures = quality_gate(report, policy, gates, SCOPE if v3 else SUBTYPES)
    if is_v2 and not v3:
        failures.append("V1 test results guided V2 development. Independent validation required")
    # check() guarantees that every V3 test image comes from an external source.
    if not v3 and any(r["source"].startswith("synthetic:") for r in rows):
        failures.append("Controlled synthetic proxies require independent real-world validation")
    if any(row.get("partial_epoch") for row in state["history"]):
        failures.append("Time budget interrupted an epoch")
    if state.get("cpu_smoke"):
        failures.append("CPU smoke-test checkpoint is not a trained research detector")
    # Neither subtype labels nor source identities are inferred by the deployed binary classifier.
    atomic_json(output / "test-predictions.json", test_rows)
    atomic_json(output / "test-report.json", {**report, "gate_failures": failures, "gates": gates,
                                               "checkpoint_sha256": digest_file(checkpoint_path),
                                               "dataset_digest": state["dataset_digest"]})
    examples = np.stack([preprocess(r["path"], size).numpy() for r in subsets["test"][:8]])
    metadata = {"version": ("authentitrace-v3-" if v3 else "authentitrace-v2-" if is_v2 else "authentitrace-") + arch.replace("_", "-") + "-" + digest_file(checkpoint_path)[:12],
                "architecture": arch, "trainable_parameters": state["trainable_parameters"],
                "calibrated": True, "scope_complete": not v3 or not any(f.startswith("Insufficient test evidence") for f in failures), "quality_gate_passed": not failures,
                "release_status": "validated" if not failures else "experimental",
                "decision_policy": policy, "supported_categories": sorted(report["by_subtype"]),
                "confidence": 0.0,  # Legacy fusion weight requires its own full-pipeline validation.
                "dataset_digest": state["dataset_digest"], "checkpoint_sha256": digest_file(checkpoint_path),
                "test_report_sha256": digest_file(output / "test-report.json"),
                "python_version": platform.python_version(), "torch_version": str(torch.__version__),
                "torchvision_version": str(torchvision.__version__), "research_only": True,
                "external_validation_complete": False}
    if v3:
        metadata["thumbnail"] = 512  # preparation capped training images at this size
        metadata["unproven_categories"] = sorted({*SUBTYPES} - ROUTINE - {*SCOPE})
    sidecar = export_onnx(model, output / "detector.onnx", examples, temperature=temperature, metadata=metadata, bias=bias)
    print(json.dumps({"export": str(output / "detector.onnx"), "release_status": sidecar["release_status"],
                      "gate_failures": failures, "parameters": state["trainable_parameters"]}, indent=2))
    return sidecar


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--checkpoint", type=Path, required=True)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--gates", type=Path)
    args = parser.parse_args()
    finish(args.checkpoint, args.manifest, args.output, gates=json.loads(args.gates.read_text()) if args.gates else None)


if __name__ == "__main__":
    main()
