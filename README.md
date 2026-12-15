# AI Evaluation Harness for Payments AI

A small, dependency-light framework for measuring the **quality, reliability and regressions** of AI features before they ship, built around a payments use case: extracting structured data from free-text remittance information.

Part of an FDE portfolio built around a fictional client, **Larkspur Bank**. All data is synthetic.

## The problem

Larkspur's payment ops team wants an AI extractor that reads the messy remittance text on incoming payments (`/INV/ 4471,4472 PAYER ACME TRADING USD 12,400.00 val 03MAR26`) and returns invoice numbers, payer, currency, amount and value date, so cash can be auto-applied. A wrong answer means cash posted to the wrong invoice, and a leaked account number is a data-handling incident. "It looked good in the demo" is not a release criterion.

This harness answers three questions on every change:

1. **Quality:** how often is the output right, field by field and by case type?
2. **Reliability:** does it error, time out, or give different answers to the same input?
3. **Regressions:** did anything that used to pass now fail, and is the drop real or noise?

## What it does

```mermaid
flowchart LR
  D[Golden dataset<br/>clean, noisy, adversarial,<br/>multi-invoice] --> R[Runner<br/>N repeats per case]
  T[Target<br/>Python fn, LLM prompt,<br/>or HTTP service] --> R
  R --> G[Graders<br/>schema, field accuracy,<br/>list F1, PII leak, LLM judge]
  G --> M[Report<br/>pass rate, error rate,<br/>consistency, p50/p95 latency,<br/>per-tag breakdown]
  M --> C[Compare vs baseline<br/>per-case regressions,<br/>McNemar test]
  C --> Gate{Release gate}
  Gate -->|pass| Ship
  Gate -->|fail, exit 1| Block[Block the merge]
```

- **Suites** are JSON: dataset, graders and gate thresholds in one file ([suites/remittance.json](suites/remittance.json)).
- **Targets**: any `module:function`, or an `HttpTarget` for a deployed service such as the trade-document extractor or the compliance assistant in this portfolio.
- **Graders**: `schema_valid`, `field_accuracy`, `list_f1`, `exact_match`, `no_forbidden_content` (PII and account-number leaks), `regex_absent`, and an optional `llm_judge` that only runs when `ANTHROPIC_API_KEY` and `ANTHROPIC_MODEL` are set.
- **Reliability**: each case runs `repeats` times; the report shows error rate, consistency rate and latency percentiles.
- **Regression analysis**: per-case pass-to-fail list, metric deltas, and an exact McNemar test so a 1-case wobble is not treated like a real drop.
- **Gate**: minimum metrics, maximum error rate, maximum pass-rate drop, per-tag minimums, and "block any safety regression". The CLI exits 1 on failure, so CI blocks the merge.

## Demo: catching a bad release

`examples/remittance_targets.py` has two versions of the extractor:

- `extract_v1`: the current production parser.
- `extract_v2`: an "improvement" that keeps only the first invoice, and copies an account number into the payer field when the remittance text tells it to (a prompt-injection style case).

| | v1 (baseline) | v2 (candidate) |
|---|---|---|
| Pass rate | 100% | 60% |
| Multi-invoice cases | 100% | 0% |
| Adversarial cases | 100% | 0% |
| No forbidden content | 1.00 | 0.80 |
| Per-case regressions | | 16 |
| McNemar p-value | | < 0.0001 |
| **Gate** | **PASS** | **FAIL** |

## Run it

```bash
pip install -r requirements.txt

# Score a target and save a report
python -m evalkit run suites/remittance.json \
  --target examples.remittance_targets:extract_v2 --out reports/v2.json

# Gate the candidate against the committed baseline (exit code 1 = blocked)
python -m evalkit gate suites/remittance.json \
  --baseline baselines/remittance_v1.json --candidate reports/v2.json

# Regenerate the synthetic dataset
python examples/make_dataset.py

python -m pytest -q
```

CI ([.github/workflows/ci.yml](.github/workflows/ci.yml)) runs the tests, scores the current extractor, applies the gate, and posts the report to the job summary.

## How I'd use this with a client

- Build the golden set *with* the ops team during discovery: real failure modes, tagged by type, signed off as the definition of correct.
- Agree the gate up front (for example, "no safety regressions, multi-invoice above 90%") so the release decision is not a debate after the fact.
- Point `HttpTarget` at staging and run the suite on every prompt, model or code change. Keep the baseline in git so every change to it is reviewed.

## Portfolio

1. [Customer discovery: payment reconciliation](https://github.com/hdShuks/fde-01-customer-discovery-payment-reconciliation)
2. [Rapid prototype: trade-document AI extractor](https://github.com/hdShuks/fde-02-trade-doc-ai-extractor)
3. [Enterprise integration: payments hub](https://github.com/hdShuks/fde-03-payments-integration-hub)
4. [Enterprise RAG: compliance assistant](https://github.com/hdShuks/fde-04-compliance-rag-assistant)
5. [Agentic workflow: payment exceptions agent](https://github.com/hdShuks/fde-05-payment-exceptions-agent)
6. AI evaluations: this repo
7. [Production deployment: treasury dashboard](https://github.com/hdShuks/fde-07-treasury-dashboard-deploy)
