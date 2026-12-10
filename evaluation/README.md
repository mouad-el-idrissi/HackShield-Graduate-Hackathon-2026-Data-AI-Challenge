# `evaluation/` - test-case generator and metrics bench

| File | Role |
|---|---|
| `generate_cases.py` | Creates labelled synthetic claims, each with its own policy, images, photos and estimate. |
| `train_fraud_model.py` | Trains the advisory fraud model (logistic regression, scikit-learn) on the training set and validates it on the development set. |
| `run_eval.py` | Runs the system on a labelled set and computes all the metrics. |

## Generate a set

```bash
python evaluation/generate_cases.py --seed 2026 --out data/generated/test     # held-out test set (140 claims)
python evaluation/generate_cases.py --seed 7 --n-scale 0.6 --out data/generated/dev   # development set (86 claims)
python evaluation/generate_cases.py --seed 11 --n-scale 3 --out data/generated/train  # training set of the fraud model (420 claims)
```

The same seed always produces the same set. Labels (expected decision, route, fraud label, required
clauses, eligible amount) come from the scenario and the contract clauses, never from the system.

What varies at random: French or English wording, 3 estimate layouts, number formats
(`1850`, `1,850.00`, `1 850,00`), date formats, TXT or real PDF, amounts, dates, damaged areas,
extra undamaged views.

| Scenario | Claims | Expected |
|---|---:|---|
| clean collision | 30 | covered, automatic |
| missing estimate / missing image / no attachments | 8 / 6 / 4 | human review (C-03) |
| unreadable estimate / blurry or dark photo / referenced file missing | 6 / 6 / 5 | human review (C-03) |
| incident outside the policy period | 8 | not covered (C-01) |
| mechanical failure | 8 | not covered (C-02) |
| theft not covered by the policy | 5 | not covered |
| backdated estimate / inflated amount / zone mismatch | 8 / 8 / 6 | fraud review (C-04) |
| moderate amount gap / severity mismatch | 5 / 5 | human review |
| new policy, clean claim | 5 | covered |
| honest claim with several weak signals (hard case) | 5 | covered |
| staged fraud with consistent documents (hard case) | 5 | fraud review |
| invalid input / unknown policy | 4 / 3 | human review |

## Train the fraud model

```bash
python evaluation/train_fraud_model.py
```

Runs the pipeline on the training set, computes the 13 features from each EvidenceStore, fits a
logistic regression (balanced classes, standardised features), validates it on the development set
and saves the weights to `vericlaim/models/fraud_logreg.json`. The held-out test set is never used.
Validation: AUC 0.956, precision 100 %, recall 82.4 %.

## Evaluate

```bash
python evaluation/run_eval.py --set data/generated/test --out results/eval-test
python evaluation/run_eval.py --official --out results/eval-official
```

Outputs: `metrics.json`, `predictions.json` (expected vs predicted for every claim), `errors.md`.

| Metric | Meaning |
|---|---|
| decision and route accuracy | both the decision and the route match the label |
| routing precision / recall | per route: correct among claims sent there / found among claims that belong there |
| automatic, human review, fraud review rates | share of claims per route |
| citation existence rate | decisions whose citations all exist (target 100 %) |
| decisions without a valid citation | covered / not covered decisions with a missing or invalid citation (target 0 %) |
| required clause recall | claims citing every clause expected by the label |
| fraud precision / recall / F1, confusion matrix | fraud predicted = routed to fraud review |
| fraud score histogram | distribution of the scores |
| rules vs ML | AUC, precision, recall and F1 of the rule score and of the model probability (threshold 0.5) |
| eligible amount exact, estimate amount extraction exact | amount computation and extraction accuracy |
| latency mean / p50 / p95 / max | time per claim in ms |
| agent error counts, error state counts, schema errors | failures per agent and per state |
| accuracy per scenario | correct / total for each scenario |
