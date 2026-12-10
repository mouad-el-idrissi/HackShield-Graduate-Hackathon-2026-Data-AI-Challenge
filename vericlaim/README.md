# `vericlaim/` - the claim triage system

The Python package that processes a claim from the incoming file to the final decision.
Run it with `python -m vericlaim ...` or call it from Python (see the end of this page).

## Processing order

```text
intake.py  ->  agents/ (in parallel)  ->  evidence_store.py  ->  contract_rag.py
           ->  consistency.py  ->  ml_fraud.py (advisory)  ->  arbiter.py  ->  citation check  ->  letter.py
                         all steps are run by pipeline.py
```

## Files

| File | Role | Main functions |
|---|---|---|
| `config.py` | All settings: paths, supported file types, review thresholds (0.25 / 0.50), minimum automatic confidence (0.70), amount gap ratios, photo quality limits, fraud signal weights. **Change behaviour here.** | - |
| `schemas.py` | Typed data models (Pydantic). | `Claim`, `Policy`, `Evidence`, `AgentError`, `DecisionRecord` |
| `intake.py` | Validates the claim, finds its policy, checks each attachment; accepts both organizer file layouts; guesses a missing incident type from the description. | `run_intake`, `load_policies`, `infer_incident_type` |
| `text_utils.py` | French / English vocabulary for damaged areas (side, position, part) and declared severity. | `extract_zone`, `zones_compatible`, `declared_severity` |
| `agents/` | The four specialist agents, see below. | `run` in each file |
| `evidence_store.py` | Holds all evidence with unique ids, the fraud block and the consistency block; validates against the official schema. | `EvidenceStore`, `validate_store` |
| `contract_rag.py` | Splits the contract into one chunk per clause, ranks clauses with BM25 for five topics (coverage, exclusion, evidence, fraud, deductible), writes them back as `ev-contract-c-XX`. | `parse_clauses`, `ClauseIndex`, `retrieve` |
| `consistency.py` | Cross-checks dates, amounts, damaged areas and severity between inputs; produces named, weighted fraud signals that cite their evidence. | `collect`, `audit`, `fraud_score`, `risk_level` |
| `ml_fraud.py` | Learned fraud model (logistic regression), **advisory**: 13 features computed from the EvidenceStore, fraud probability and the 3 strongest factors. Never changes the decision. Trained by `evaluation/train_fraud_model.py`. | `extract_features`, `predict`, `load_model` |
| `models/fraud_logreg.json` | Trained weights: feature names, means, standard deviations, coefficients, intercept, training and validation metrics. | - |
| `arbiter.py` | Blind arbiter: decides from the EvidenceStore alone, records each reasoning step with its citations. Citation validator: lists any citation that does not exist. | `decide`, `validate_citations` |
| `pipeline.py` | Orchestrator: runs every step, specialists in parallel with one retry, schema check, arbiter on a JSON copy, rejection and regeneration of invalid citations, timings and trace. | `process_claim`, `process_claim_file` |
| `letter.py` | Draft letter per outcome (French), with the cited clauses; optional LLM rewording if configured. | `draft_letter` |
| `__main__.py` | Command line: `synthetic` and `run`. | `main` |

## `agents/`

| File | Reads | Writes (evidence ids) | Errors |
|---|---|---|---|
| `form_agent.py` | declaration form | `ev-form-incident-date`, `-incident-type`, `-description`, `-declared-amount`, `-attachments`, `-declared-at` | - |
| `policy_agent.py` | policy | `ev-policy-period`, `ev-policy-coverage`, `ev-policy-deductible` | - |
| `image_agent.py` | SVG images, PNG / JPG photos | `ev-image-<file>`: damaged area, severity, damage visible or not | `low_quality` |
| `document_agent.py` | repair estimate (TXT / PDF) | `ev-pdf-<file>-doc-type`, `-amount`, `-date`, `-zone` | `low_quality`, `extraction_failed` |

## Use from Python

```python
import json
from vericlaim import config
from vericlaim.pipeline import process_claim

claim = json.load(open(config.SYNTHETIC_DIR / "claims.json"))[0]
result = process_claim(claim, config.SYNTHETIC_DIR)

result["decision"]        # decision, route, fraud score, ML probability, citations, reasoning, explanation
result["evidence_store"]  # all evidence, fraud signals, consistency, processing errors
result["letter"]["text"]  # draft letter
result["timings_ms"]      # time of each step
```
