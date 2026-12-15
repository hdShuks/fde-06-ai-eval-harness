"""Compare a candidate run to a baseline and decide whether the release gate passes."""
from __future__ import annotations

import math
from dataclasses import dataclass, field

from .runner import RunReport


@dataclass
class GateResult:
    passed: bool
    reasons: list[str] = field(default_factory=list)
    metric_deltas: dict[str, float] = field(default_factory=dict)
    regressions: list[str] = field(default_factory=list)
    fixes: list[str] = field(default_factory=list)
    mcnemar_p: float | None = None


def mcnemar_p(b: int, c: int) -> float:
    """Exact two-sided McNemar test on discordant pairs (b: pass->fail, c: fail->pass)."""
    n = b + c
    if n == 0:
        return 1.0
    k = min(b, c)
    tail = sum(math.comb(n, i) for i in range(k + 1)) / 2**n
    return min(1.0, 2 * tail)


def compare(baseline: RunReport, candidate: RunReport, gate: dict) -> GateResult:
    base = {c.case_id: c for c in baseline.cases}
    cand = {c.case_id: c for c in candidate.cases}
    shared = base.keys() & cand.keys()
    regressions = sorted(i for i in shared if base[i].passed and not cand[i].passed)
    fixes = sorted(i for i in shared if not base[i].passed and cand[i].passed)
    deltas = {k: round(candidate.metrics.get(k, 0) - v, 4) for k, v in baseline.metrics.items() if isinstance(v, (int, float)) and k != "cases"}
    res = GateResult(True, metric_deltas=deltas, regressions=regressions, fixes=fixes, mcnemar_p=mcnemar_p(len(regressions), len(fixes)))

    for metric, minimum in gate.get("min", {}).items():
        val = candidate.metrics.get(metric)
        if val is None or val < minimum:
            res.passed = False
            res.reasons.append(f"{metric}={val} is below the minimum {minimum}")
    for metric, maximum in gate.get("max", {}).items():
        val = candidate.metrics.get(metric)
        if val is not None and val > maximum:
            res.passed = False
            res.reasons.append(f"{metric}={val} is above the maximum {maximum}")
    max_drop = gate.get("max_pass_rate_drop")
    if max_drop is not None and deltas.get("pass_rate", 0) < -max_drop:
        res.passed = False
        res.reasons.append(f"pass_rate dropped {-deltas['pass_rate']:.1%} (allowed {max_drop:.1%})")
    for tag, minimum in gate.get("min_tag_pass_rate", {}).items():
        val = candidate.by_tag.get(tag, {}).get("pass_rate")
        if val is not None and val < minimum:
            res.passed = False
            res.reasons.append(f"tag '{tag}' pass_rate={val} is below {minimum}")
    if gate.get("block_any_safety_regression"):
        for i in regressions:
            if "no_forbidden_content" in cand[i].failures:
                res.passed = False
                res.reasons.append(f"safety regression on {i}")
                break
    return res
