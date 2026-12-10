# Results

| Path | Content |
|---|---|
| `synthetic/` | Full output (decision, EvidenceStore, letter, trace, timings) for each of the 4 official claims, and `console-output.txt` (readable summary). Produced by `python -m vericlaim synthetic`. |
| `example-decision.json` | The example decision required by `RESULTS_EXPECTATIONS.md` (CLM-SYN-001). |
| `example-evidence-store.json` | The EvidenceStore behind that decision. |
| `eval-official/` | Metrics on the 4 official claims. |
| `eval-dev/` | Metrics on the development set (86 generated claims, seed 7). |
| `eval-test/` | Metrics, per-claim predictions and error list on the held-out test set (140 generated claims, seed 2026, never used for tuning). |
| `pytest-output.txt` | Output of the 32 automated tests. |

Each `eval-*` folder contains `metrics.json` (all metrics), `predictions.json` (expected vs predicted for every claim) and `errors.md` (the misclassified claims).

## Headline numbers

| Set | Claims | Decision + route accuracy | Valid citations | Fraud precision / recall / F1 | Human review rate |
|---|---:|---:|---:|---:|---:|
| Official | 4 | 100 % | 100 % | 100 / 100 / 100 % | 25 % |
| Development | 86 | 93.0 % | 100 % | 100 / 82.4 / 90.3 % | 40.7 % |
| Held-out test | 140 | 92.1 % | 100 % | 100 / 77.8 / 87.5 % | 40.7 % |

## Learned fraud model vs rules

| Set | Rules AUC | Logistic regression AUC | Precision / recall at 0.5 |
|---|---:|---:|---|
| Development (validation) | 0.896 | 0.956 | 100 / 82.4 % (both) |
| Held-out test | 0.869 | 0.922 | 100 / 77.8 % (both) |

Stored in `metrics.json` under `fraud_rules_vs_ml`. The model is advisory: decisions above are those of the rules.

Reproduce: `python evaluation/run_eval.py --set data/generated/test --out results/eval-test`.
