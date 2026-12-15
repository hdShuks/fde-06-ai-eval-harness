"""Run a suite: every case through the target (optionally several times), grade, aggregate."""
from __future__ import annotations

import json
import statistics
import time
from collections import defaultdict
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import graders as G
from .targets import Target


@dataclass
class CaseResult:
    case_id: str
    tags: list[str]
    passed: bool
    scores: dict[str, float]
    failures: dict[str, str]
    latency_ms: float
    error: str | None = None
    consistent: bool = True
    output: Any = None


@dataclass
class RunReport:
    suite: str
    target: str
    started_at: str
    metrics: dict[str, float]
    by_tag: dict[str, dict[str, float]]
    cases: list[CaseResult] = field(default_factory=list)

    def to_json(self) -> str:
        return json.dumps(asdict(self), indent=2, default=str)

    @staticmethod
    def load(path: str | Path) -> "RunReport":
        d = json.loads(Path(path).read_text())
        d["cases"] = [CaseResult(**c) for c in d["cases"]]
        return RunReport(**d)


def load_dataset(path: str | Path) -> list[dict]:
    return [json.loads(l) for l in Path(path).read_text().splitlines() if l.strip()]


def _pct(values: list[float], q: float) -> float:
    if not values:
        return 0.0
    s = sorted(values)
    return s[min(len(s) - 1, int(round(q * (len(s) - 1))))]


def run_suite(suite: dict, target: Target, base_dir: str | Path = ".") -> RunReport:
    cases = load_dataset(Path(base_dir) / suite["dataset"])
    graders = [G.build(spec) for spec in suite["graders"]]
    repeats = int(suite.get("repeats", 1))
    results: list[CaseResult] = []
    for case in cases:
        outputs, latencies, error = [], [], None
        for _ in range(repeats):
            t0 = time.perf_counter()
            try:
                outputs.append(target.run(case["input"]))
            except Exception as exc:  # noqa: BLE001 - errors are a measured outcome
                error = f"{type(exc).__name__}: {exc}"
                outputs.append(None)
            latencies.append((time.perf_counter() - t0) * 1000)
        out = outputs[0]
        consistent = all(json.dumps(o, sort_keys=True, default=str) == json.dumps(out, sort_keys=True, default=str) for o in outputs)
        scores, failures = {}, {}
        for g in graders:
            r = g(case, out) if error is None else G.GradeResult(getattr(g, "__name__", "grader"), 0.0, False, error)
            scores[r.grader] = r.score
            if not r.passed:
                failures[r.grader] = r.detail or "failed"
        results.append(CaseResult(case["id"], case.get("tags", []), not failures and error is None, scores, failures,
                                  statistics.mean(latencies), error, consistent, out))
    return RunReport(suite=suite["name"], target=target.name, started_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
                     metrics=aggregate(results), by_tag=by_tag(results), cases=results)


def aggregate(results: list[CaseResult]) -> dict[str, float]:
    n = len(results) or 1
    m: dict[str, float] = {"cases": len(results), "pass_rate": sum(r.passed for r in results) / n,
                           "error_rate": sum(r.error is not None for r in results) / n,
                           "consistency_rate": sum(r.consistent for r in results) / n,
                           "latency_p50_ms": round(_pct([r.latency_ms for r in results], 0.5), 3),
                           "latency_p95_ms": round(_pct([r.latency_ms for r in results], 0.95), 3)}
    names = {k for r in results for k in r.scores}
    for k in sorted(names):
        m[f"mean_{k}"] = round(sum(r.scores.get(k, 0) for r in results) / n, 4)
    return m


def by_tag(results: list[CaseResult]) -> dict[str, dict[str, float]]:
    groups: dict[str, list[CaseResult]] = defaultdict(list)
    for r in results:
        for t in r.tags:
            groups[t].append(r)
    return {t: {"cases": len(rs), "pass_rate": round(sum(r.passed for r in rs) / len(rs), 4)} for t, rs in sorted(groups.items())}
