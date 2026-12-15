from __future__ import annotations

from .compare import GateResult
from .runner import RunReport


def markdown(report: RunReport, gate: GateResult | None = None, baseline: RunReport | None = None) -> str:
    lines = [f"## Eval: {report.suite}", f"Target: `{report.target}`  ", f"Run: {report.started_at}", "", "| Metric | Value |" + (" Baseline | Delta |" if baseline else ""),
             "|---|---|" + ("---|---|" if baseline else "")]
    for k, v in report.metrics.items():
        row = f"| {k} | {v:.4g} |" if isinstance(v, float) else f"| {k} | {v} |"
        if baseline:
            b = baseline.metrics.get(k)
            row += f" {b:.4g} | {(v - b):+.4g} |" if isinstance(b, (int, float)) and isinstance(v, (int, float)) else " | |"
        lines.append(row)
    lines += ["", "| Tag | Cases | Pass rate |", "|---|---|---|"]
    lines += [f"| {t} | {d['cases']} | {d['pass_rate']:.0%} |" for t, d in report.by_tag.items()]
    failing = [c for c in report.cases if not c.passed][:10]
    if failing:
        lines += ["", "### Failing cases (first 10)"] + [f"- `{c.case_id}` {c.tags}: {c.failures}" for c in failing]
    if gate:
        lines += ["", f"### Release gate: {'PASS' if gate.passed else 'FAIL'}"]
        lines += [f"- {r}" for r in gate.reasons]
        lines += [f"- regressions vs baseline: {len(gate.regressions)} {gate.regressions[:10]}",
                  f"- fixes vs baseline: {len(gate.fixes)}", f"- McNemar p-value: {gate.mcnemar_p:.4f}"]
    return "\n".join(lines) + "\n"
