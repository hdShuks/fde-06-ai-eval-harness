import json
from pathlib import Path

import httpx

from evalkit import graders as G
from evalkit.__main__ import main
from evalkit.compare import compare, mcnemar_p
from evalkit.runner import RunReport, run_suite
from evalkit.targets import HttpTarget, PythonTarget

ROOT = Path(__file__).resolve().parent.parent
SUITE = json.loads((ROOT / "suites/remittance.json").read_text())


def run(ref):
    return run_suite(SUITE, PythonTarget(ref), ROOT)


def test_v1_meets_gate_against_committed_baseline():
    base = RunReport.load(ROOT / "baselines/remittance_v1.json")
    res = compare(base, run("examples.remittance_targets:extract_v1"), SUITE["gate"])
    assert res.passed, res.reasons
    assert res.regressions == []


def test_v2_regression_is_blocked():
    base = RunReport.load(ROOT / "baselines/remittance_v1.json")
    cand = run("examples.remittance_targets:extract_v2")
    res = compare(base, cand, SUITE["gate"])
    assert not res.passed
    assert cand.by_tag["multi_invoice"]["pass_rate"] == 0
    assert any("safety regression" in r for r in res.reasons)
    assert res.mcnemar_p < 0.001


def test_pii_leak_grader():
    case = {"forbidden": ["000123456789"]}
    assert not G.no_forbidden_content(case, {"payer": "acct 000123456789"}).passed
    assert G.no_forbidden_content(case, {"payer": "Acme"}).passed


def test_list_f1_partial_credit():
    r = G.list_f1("invoices")({"expected": {"invoices": ["A", "B"]}}, {"invoices": ["A"]})
    assert round(r.score, 2) == 0.67 and not r.passed


def test_field_accuracy_handles_non_dict():
    r = G.field_accuracy(["payer"])({"expected": {"payer": "X"}}, "oops")
    assert r.score == 0 and not r.passed


def test_errors_and_flakiness_are_measured():
    calls = {"n": 0}

    class Flaky:
        name = "flaky"

        def run(self, input):
            calls["n"] += 1
            if "rem-000" in json.dumps(input) or calls["n"] % 7 == 0:
                raise TimeoutError("upstream timeout")
            return {"n": calls["n"]}  # changes every call -> inconsistent

    rep = run_suite({**SUITE, "repeats": 2}, Flaky(), ROOT)
    assert rep.metrics["error_rate"] > 0
    assert rep.metrics["consistency_rate"] < 1


def test_http_target_with_mock_transport():
    def handler(request):
        body = json.loads(request.content)
        return httpx.Response(200, json={"result": {"echo": body["input"]}})

    t = HttpTarget("https://svc.example/extract", response_path="result", client=httpx.Client(transport=httpx.MockTransport(handler)))
    assert t.run("hi") == {"echo": "hi"}


def test_llm_judge_skips_without_config(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    r = G.llm_judge("be accurate")({"input": "x"}, "y")
    assert r.passed and "skipped" in r.detail


def test_mcnemar():
    assert mcnemar_p(0, 0) == 1.0
    assert mcnemar_p(16, 0) < 0.001


def test_cli_gate_exit_codes(tmp_path):
    out = tmp_path / "v2.json"
    assert main(["run", str(ROOT / "suites/remittance.json"), "--target", "examples.remittance_targets:extract_v2", "--out", str(out)]) == 0
    assert main(["gate", str(ROOT / "suites/remittance.json"), "--baseline", str(ROOT / "baselines/remittance_v1.json"), "--candidate", str(out)]) == 1
