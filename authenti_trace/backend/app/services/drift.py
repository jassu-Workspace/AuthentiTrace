"""Score-distribution drift (Population Stability Index) and a simple histogram. Stdlib only."""
import math
from typing import List, Optional, Sequence

PSI_WATCH = 0.10  # common rule of thumb: above 0.10 look at it, above 0.25 act
PSI_ALERT = 0.25
MIN_SAMPLES = 30


def histogram(scores: Sequence[float], bins: int = 10) -> List[int]:
    counts = [0] * bins
    for s in scores:
        counts[min(int(max(s, 0.0) / (100 / bins)), bins - 1)] += 1
    return counts


def psi(baseline: Sequence[float], recent: Sequence[float], bins: int = 10) -> Optional[float]:
    """PSI of the recent scores against the baseline scores. None when either side is too small to trust."""
    if len(baseline) < MIN_SAMPLES or len(recent) < MIN_SAMPLES:
        return None
    eps = 1e-4
    total = 0.0
    for b, r in zip(histogram(baseline, bins), histogram(recent, bins)):
        pb, pr = max(b / len(baseline), eps), max(r / len(recent), eps)
        total += (pr - pb) * math.log(pr / pb)
    return round(total, 4)


def drift_status(value: Optional[float]) -> str:
    if value is None:
        return "insufficient_data"
    return "alert" if value >= PSI_ALERT else "watch" if value >= PSI_WATCH else "stable"
