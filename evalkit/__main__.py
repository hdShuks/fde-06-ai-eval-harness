"""CLI.

python -m evalkit run suites/remittance.json --target examples.remittance_targets:extract_v1 --out reports/v1.json
python -m evalkit gate suites/remittance.json --baseline baselines/remittance_v1.json --candidate reports/v2.json
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .compare import compare
from .report import markdown
from .runner import RunReport, run_suite
from .targets import load


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="evalkit")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("suite")
    r.add_argument("--target", required=True)
    r.add_argument("--out")
    r.add_argument("--markdown")
    g = sub.add_parser("gate")
    g.add_argument("suite")
    g.add_argument("--baseline", required=True)
    g.add_argument("--candidate", required=True)
    g.add_argument("--markdown")
    a = ap.parse_args(argv)
    suite = json.loads(Path(a.suite).read_text())
    base_dir = Path(a.suite).resolve().parent.parent

    if a.cmd == "run":
        report = run_suite(suite, load(a.target), base_dir)
        if a.out:
            Path(a.out).parent.mkdir(parents=True, exist_ok=True)
            Path(a.out).write_text(report.to_json())
        md = markdown(report)
        if a.markdown:
            Path(a.markdown).write_text(md)
        print(md)
        return 0

    baseline, candidate = RunReport.load(a.baseline), RunReport.load(a.candidate)
    result = compare(baseline, candidate, suite.get("gate", {}))
    md = markdown(candidate, result, baseline)
    if a.markdown:
        Path(a.markdown).write_text(md)
    print(md)
    return 0 if result.passed else 1


if __name__ == "__main__":
    sys.exit(main())
