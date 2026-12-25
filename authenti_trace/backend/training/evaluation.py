"""Calibration and conservative operating points; no dependency on training hardware."""
import math
from collections import defaultdict

import numpy as np


def probabilities(logits, temperature=1.0, bias=0.0):
    a = np.asarray(logits, dtype=np.float64)
    if a.ndim != 2 or a.shape[1] != 2 or not np.isfinite(a).all() or not 0.05 <= temperature <= 20:
        raise ValueError("Expected finite two-class logits and a bounded positive temperature")
    a = a / temperature
    if not math.isfinite(bias) or abs(bias) > 12:
        raise ValueError("Invalid calibration offset")
    a[:, 0] += bias
    a -= a.max(axis=1, keepdims=True)
    e = np.exp(a)
    return e / e.sum(axis=1, keepdims=True)


def fit_temperature(logits, labels, *, split):
    if split != "calibration":
        raise ValueError("Temperature fitting requires the calibration split")
    y = np.asarray(labels, dtype=int)
    if set(y.tolist()) != {0, 1}:
        raise ValueError("Calibration needs both classes")
    grid = np.exp(np.linspace(np.log(0.05), np.log(20.0), 400))
    losses = [-np.log(np.clip(probabilities(logits, float(t))[np.arange(len(y)), y], 1e-12, 1)).mean()
              for t in grid]
    return float(grid[int(np.argmin(losses))])


def wilson_upper(errors, total, z=1.96):
    if total <= 0:
        return 1.0
    p, z2 = errors / total, z * z
    return float((p + z2 / (2 * total) + z * math.sqrt(p * (1 - p) / total + z2 / (4 * total**2))) / (1 + z2 / total))


def group_errors(rows, predicate):
    """A related source group is one evidence unit; any failing derivative fails its group."""
    grouped = {}
    for index, row in enumerate(rows):
        key = row.get("group", f"ungrouped:{index}")
        grouped[key] = grouped.get(key, False) or bool(predicate(row))
    return sum(grouped.values()), len(grouped)


def choose_thresholds(rows, max_error=0.05, minimum_per_class=100):
    """Select on a decision-development partition, bounded by subtype-specific error intervals."""
    if not 0 < max_error < 0.5 or minimum_per_class < 1:
        raise ValueError("Invalid decision policy limits")
    reals = [r for r in rows if r["label"] == 0]
    fakes = [r for r in rows if r["label"] == 1]
    groups = defaultdict(list)
    for r in fakes:
        groups[r["subtype"]].append(r)
    approve, reject = 1.01, -0.01
    if (group_errors(reals, lambda r: False)[1] >= minimum_per_class and groups
            and all(group_errors(g, lambda r: False)[1] >= minimum_per_class for g in groups.values())):
        for t in np.linspace(0.5, 1.0, 501):
            if all(wilson_upper(*group_errors(g, lambda r: r["p_real"] >= t)) <= max_error for g in groups.values()):
                approve = float(t)
                break
        for t in np.linspace(0.5, 0.0, 501):
            if wilson_upper(*group_errors(reals, lambda r: r["p_real"] <= t)) <= max_error:
                reject = float(t)
                break
    return {"approve": approve, "reject": reject, "max_error": max_error,
            "minimum_per_class": minimum_per_class, "interval": "Wilson 95%, independent source groups",
            "automatic_decisions_enabled": approve <= 1 and reject >= 0}


def action(p_real, policy):
    if not math.isfinite(p_real) or not 0 <= p_real <= 1:
        raise ValueError("Probability must be finite and within [0, 1]")
    if p_real >= policy["approve"]:
        return "APPROVE"
    if p_real <= policy["reject"]:
        return "FLAG"
    return "MANUAL_REVIEW"


def _auc(y, scores):
    positive, negative = int(y.sum()), int((1 - y).sum())
    if not positive or not negative:
        return None
    order = np.argsort(scores, kind="stable")
    ranked = np.empty(len(scores), dtype=float)
    i = 0
    while i < len(order):
        j = i + 1
        while j < len(order) and scores[order[j]] == scores[order[i]]:
            j += 1
        ranked[order[i:j]] = (i + 1 + j) / 2
        i = j
    return float((ranked[y == 1].sum() - positive * (positive + 1) / 2) / (positive * negative))


def _metrics(rows, policy):
    y = np.array([r["label"] for r in rows], dtype=int)
    p = np.array([r["p_real"] for r in rows], dtype=float)
    if not len(rows) or not np.isfinite(p).all() or (p < 0).any() or (p > 1).any() or not set(y) <= {0, 1}:
        raise ValueError("Expected nonempty rows with finite probabilities and binary labels")
    actions = [action(float(v), policy) for v in p]
    fake, real = y == 1, y == 0
    false_approvals = sum(a == "APPROVE" and r["label"] == 1 for a, r in zip(actions, rows))
    false_alarms = sum(a == "FLAG" and r["label"] == 0 for a, r in zip(actions, rows))
    fake_group_errors, fake_groups = group_errors([r for r in rows if r["label"] == 1],
                                                 lambda r: action(r["p_real"], policy) == "APPROVE")
    real_group_errors, real_groups = group_errors([r for r in rows if r["label"] == 0],
                                                 lambda r: action(r["p_real"], policy) == "FLAG")
    predicted = p < 0.5
    tp, fp, fn = int((predicted & fake).sum()), int((predicted & real).sum()), int((~predicted & fake).sum())
    ece, bins = 0.0, []
    for i in range(10):
        mask = (p >= i / 10) & (p <= 1 if i == 9 else p < (i + 1) / 10)
        if mask.any():
            expected, observed = float(p[mask].mean()), float((y[mask] == 0).mean())
            gap = abs(expected - observed)
            ece += gap * int(mask.sum()) / len(y)
            bins.append({"bin": i, "n": int(mask.sum()), "expected_real": expected, "observed_real": observed})
    return {"n": len(y), "real_n": int(real.sum()), "fake_n": int(fake.sum()),
            "independent_groups": group_errors(rows, lambda r: False)[1],
            "accuracy_at_half": float((predicted == fake).mean()),
            "precision_fake": tp / (tp + fp) if tp + fp else None,
            "recall_fake": tp / (tp + fn) if tp + fn else None,
            "roc_auc_fake": _auc(y, 1 - p), "brier_real": float(((p - (1 - y))**2).mean()),
            "ece": ece, "calibration_bins": bins,
            "false_approval_rate": false_approvals / int(fake.sum()) if fake.any() else None,
            "false_approval_upper95": wilson_upper(fake_group_errors, fake_groups) if fake.any() else None,
            "false_alarm_rate": false_alarms / int(real.sum()) if real.any() else None,
            "false_alarm_upper95": wilson_upper(real_group_errors, real_groups) if real.any() else None,
            "manual_review_rate": actions.count("MANUAL_REVIEW") / len(y)}


def summarize(rows, policy):
    result = {"overall": _metrics(rows, policy)}
    for key in ("subtype", "source", "generator", "transform"):
        groups = defaultdict(list)
        for r in rows:
            groups[str(r.get(key) or "unknown")].append(r)
        result["by_" + key] = {name: _metrics(group, policy) for name, group in sorted(groups.items())}
    return result

def fit_platt(logits, labels, *, split):
    """Fit a positive slope and original-class offset using calibration NLL only."""
    if split != "calibration":
        raise ValueError("Platt fitting requires the calibration split")
    a = np.asarray(logits, dtype=np.float64)
    probabilities(a)
    labels = np.asarray(labels)
    if labels.shape != (len(a),) or set(labels.tolist()) != {0, 1}:
        raise ValueError("Expected two calibration classes and aligned labels")
    y = (labels == 0).astype(float)
    x = np.column_stack((a[:, 0] - a[:, 1], np.ones(len(a))))
    coef = np.array([1., 0.])

    def loss(c):
        z = x @ c
        return np.logaddexp(0., z).sum() - y @ z

    for _ in range(40):
        prob = 1 / (1 + np.exp(-np.clip(x @ coef, -50, 50)))
        hessian = (x.T * (prob * (1 - prob))) @ x + np.eye(2) * 1e-6
        step = np.linalg.solve(hessian, x.T @ (prob - y))
        current = loss(coef)
        for i in range(16):
            candidate = np.clip(coef - step * 0.5**i, [.05, -12], [20, 12])
            if loss(candidate) < current - 1e-8:
                coef = candidate
                break
        else:
            break
    return float(1 / coef[0]), float(coef[1])
