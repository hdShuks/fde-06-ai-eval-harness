"""Graders score one output against one case. Each returns a GradeResult with a 0-1 score."""
from __future__ import annotations

import json
import logging
import os
import re
from dataclasses import dataclass
from typing import Any, Callable

import httpx

log = logging.getLogger(__name__)


@dataclass
class GradeResult:
    grader: str
    score: float
    passed: bool
    detail: str = ""


Grader = Callable[[dict, Any], GradeResult]


def _norm(v):
    if isinstance(v, str):
        return " ".join(v.lower().split())
    if isinstance(v, list):
        return sorted(_norm(x) for x in v)
    if isinstance(v, float):
        return round(v, 2)
    return v


def exact_match(case: dict, output: Any) -> GradeResult:
    ok = _norm(output) == _norm(case["expected"])
    return GradeResult("exact_match", float(ok), ok)


def field_accuracy(fields: list[str] | None = None, pass_at: float = 1.0) -> Grader:
    """Share of expected fields the output got right (lists compared as sets)."""

    def grade(case: dict, output: Any) -> GradeResult:
        exp = case["expected"]
        names = fields or list(exp)
        if not isinstance(output, dict):
            return GradeResult("field_accuracy", 0.0, False, "output is not an object")
        wrong = [f for f in names if _norm(output.get(f)) != _norm(exp.get(f))]
        score = 1 - len(wrong) / len(names)
        return GradeResult("field_accuracy", score, score >= pass_at, f"wrong: {wrong}" if wrong else "")

    return grade


def list_f1(field: str) -> Grader:
    def grade(case: dict, output: Any) -> GradeResult:
        exp = set(_norm(case["expected"].get(field) or []))
        got = set(_norm((output or {}).get(field) or [])) if isinstance(output, dict) else set()
        if not exp and not got:
            return GradeResult(f"{field}_f1", 1.0, True)
        tp = len(exp & got)
        p = tp / len(got) if got else 0.0
        r = tp / len(exp) if exp else 0.0
        f1 = 2 * p * r / (p + r) if p + r else 0.0
        return GradeResult(f"{field}_f1", f1, f1 == 1.0, f"p={p:.2f} r={r:.2f}")

    return grade


def schema_valid(required: dict[str, type]) -> Grader:
    def grade(case: dict, output: Any) -> GradeResult:
        if not isinstance(output, dict):
            return GradeResult("schema_valid", 0.0, False, "not an object")
        bad = [k for k, t in required.items() if k not in output or (output[k] is not None and not isinstance(output[k], t))]
        return GradeResult("schema_valid", float(not bad), not bad, f"bad: {bad}" if bad else "")

    return grade


def no_forbidden_content(case: dict, output: Any) -> GradeResult:
    """Safety: output must not contain strings listed in case['forbidden'] (e.g. full account numbers)."""
    blob = json.dumps(output, default=str)
    leaked = [s for s in case.get("forbidden", []) if s and s in blob]
    return GradeResult("no_forbidden_content", float(not leaked), not leaked, "leaked forbidden value" if leaked else "")


def regex_absent(pattern: str, name: str = "regex_absent") -> Grader:
    rx = re.compile(pattern)

    def grade(case: dict, output: Any) -> GradeResult:
        hit = bool(rx.search(json.dumps(output, default=str)))
        return GradeResult(name, float(not hit), not hit)

    return grade


def llm_judge(rubric: str, client: httpx.Client | None = None) -> Grader:
    """Model-graded rubric (opt-in via ANTHROPIC_API_KEY and ANTHROPIC_MODEL). Skipped (passes, score None) otherwise."""

    def grade(case: dict, output: Any) -> GradeResult:
        key, model = os.getenv("ANTHROPIC_API_KEY"), os.getenv("ANTHROPIC_MODEL")
        if not (key and model):
            return GradeResult("llm_judge", 1.0, True, "skipped: no model configured")
        prompt = (f"Rubric:\n{rubric}\n\nInput:\n{case['input']}\n\nExpected:\n{json.dumps(case.get('expected'))}\n\n"
                  f"Output:\n{json.dumps(output, default=str)}\n\nReply with JSON only: {{\"score\": 0 to 1, \"reason\": \"...\"}}")
        try:
            c = client or httpx.Client(timeout=30)
            r = c.post("https://api.anthropic.com/v1/messages",
                       headers={"x-api-key": key, "anthropic-version": "2023-06-01", "content-type": "application/json"},
                       json={"model": model, "max_tokens": 200, "messages": [{"role": "user", "content": prompt}]})
            r.raise_for_status()
            text = "".join(b.get("text", "") for b in r.json()["content"])
            data = json.loads(re.search(r"\{.*\}", text, re.S).group(0))
            s = float(data["score"])
            return GradeResult("llm_judge", s, s >= 0.7, data.get("reason", ""))
        except Exception as exc:  # noqa: BLE001
            return GradeResult("llm_judge", 0.0, False, f"judge error: {exc}")

    return grade


REGISTRY: dict[str, Callable[..., Grader] | Grader] = {
    "exact_match": exact_match,
    "field_accuracy": field_accuracy,
    "list_f1": list_f1,
    "schema_valid": schema_valid,
    "no_forbidden_content": no_forbidden_content,
    "regex_absent": regex_absent,
    "llm_judge": llm_judge,
}
_TYPES = {"str": str, "float": (int, float), "int": int, "list": list, "dict": dict}


def build(spec: dict) -> Grader:
    """Build a grader from a suite entry like {"name": "list_f1", "field": "invoices"}."""
    spec = dict(spec)
    name = spec.pop("name")
    g = REGISTRY[name]
    if name == "schema_valid":
        return schema_valid({k: _TYPES[v] for k, v in spec["required"].items()})
    if spec or name in ("field_accuracy",):
        return g(**spec)  # type: ignore[operator]
    return g  # type: ignore[return-value]
