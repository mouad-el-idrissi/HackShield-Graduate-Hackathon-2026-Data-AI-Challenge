# VeriClaim - Team M&Ms

HackShield Graduate Hackathon E2 - Data & AI Challenge.
Branch: `BRANCH_M&Ms`.

VeriClaim takes an automobile insurance claim (form + damage images + repair estimate),
builds a typed **EvidenceStore**, retrieves the applicable **contract clauses**, computes an
**explainable fraud-risk score**, and lets a **blind arbiter** decide: `covered`,
`not_covered`, or a route to **human review** / **fraud review**. Every statement of the
decision cites an evidence id, and any decision citing a non-existent id is rejected.
## Results at a glance

| Set | Claims | Decision + route accuracy | Valid citations | Fraud precision / recall / F1 | Human review rate | Latency p95 |
|---|---:|---:|---:|---:|---:|---:|
| Official synthetic cases | 4 | **100 %** (4/4) | 100 % | 100 / 100 / 100 % | 25 % | < 10 ms |
| Held-out generated test set (seed 2026, never used for tuning) | 140 | **92.1 %** | 100 % | 100 / 77.8 / 87.5 % | 40.7 % | 6.7 ms |

Estimated cost: **0 EUR per claim** (no paid model; runs offline on a laptop CPU).
Details: [`results/eval-test/metrics.json`](results/eval-test/metrics.json), errors:
[`results/eval-test/errors.md`](results/eval-test/errors.md), report: `docs/VeriClaim_Report_MandMs.pdf`.

| Official case | Expected | Our output |
|---|---|---|
| `CLM-SYN-001` | covered, automatic, low risk, C-01 + C-05 | covered, automatic, fraud 0.00, **1550 EUR** (1850 - 300), cites C-01, C-05 |
| `CLM-SYN-002` | human review, C-03 | human review (missing estimate, image shows no damage), cites C-03 |
| `CLM-SYN-003` | fraud review, high risk, C-01 + C-04 | fraud review, fraud 1.00, 4 signals, cites C-04, C-01, no accusation |
| `CLM-SYN-004` | not covered, C-02, low risk | not covered (exclusion), fraud 0.00, cites C-02 |

## Install

Python 3.10 or newer.

```bash
git clone https://github.com/mouad-el-idrissi/HackShield-Graduate-Hackathon-2026-Data-AI-Challenge.git
cd HackShield-Graduate-Hackathon-2026-Data-AI-Challenge
git checkout "BRANCH_M&Ms"
python -m venv .venv
# Windows: .venv\Scripts\activate    Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
```

## Run

```bash
# 1. The 4 official synthetic cases (writes results/synthetic/*.json)
python -m vericlaim synthetic

# 2. One claim, with the full trace and the draft letter
python -m vericlaim run data/synthetic-dataset/claims.json --id CLM-SYN-003 -v
python -m vericlaim run data/sample-claim/claim.json -v

# 3. Automated tests (28 tests: official cases, perturbations, traceability, blind arbiter)
python -m pytest -q

# 4. Evaluation bench
python evaluation/generate_cases.py --seed 2026 --out data/generated/test   # held-out set (already committed)
python evaluation/run_eval.py --set data/generated/test --out results/eval-test
python evaluation/run_eval.py --official --out results/eval-official

# 5. Demo (claim processing + live perturbations + review queue + evaluation dashboard)
streamlit run app/streamlit_app.py
```

## Architecture

```text
Claim file -> Intake (schema validation, policy lookup, file types, type routing)
                 |
                 v   deterministic orchestrator (code), specialists in parallel, 1 retry each
      +----------+-------------+----------------+
      v          v             v                v
  Form agent  Policy agent  Image agent     Document agent
  (JSON)      (policy terms) (SVG semantics, (TXT/PDF: amount, date,
                              photo quality)  damaged area, category)
      +----------+-------------+----------------+
                 v
          EvidenceStore  (validated against contracts/evidence-store.schema.json)
                 |
     +-----------+------------+
     v                        v
 Contract reasoner       Consistency auditor + fraud aggregator
 (clause chunks, BM25,   (named, weighted signals; each cites evidence ids)
  written back as ev-contract-c-XX)
     +-----------+------------+
                 v
   Blind arbiter (reads ONLY a JSON copy of the EvidenceStore)
                 v
   Citation validator -> reject + regenerate if a cited id does not exist
                 v
   Decision JSON + draft letter (template; optional LLM rewrite)
```

| Module | Role |
|---|---|
| `vericlaim/intake.py` | Validates the claim (Pydantic), resolves attachments, unknown policy / file type -> `invalid_input`, infers a missing incident type from the description |
| `vericlaim/agents/form_agent.py` | Form fields -> evidence (date, type, description with zone and severity, amount) |
| `vericlaim/agents/policy_agent.py` | Policy period, coverage and deductible -> evidence (so the arbiter never opens the policy file) |
| `vericlaim/agents/image_agent.py` | SVG: title/description semantics + check that a red damage region is drawn. Photos: decodability, resolution, blur, exposure -> `low_quality` |
| `vericlaim/agents/document_agent.py` | TXT/PDF estimate: total amount (FR/EN number formats), date (ISO / dd/mm/yyyy), damaged area, repair category; unreadable -> `low_quality`, missing field -> `extraction_failed` |
| `vericlaim/evidence_store.py` | Typed store, unique ids, validation against the official JSON schema |
| `vericlaim/contract_rag.py` | Section-aware clause chunking, BM25 retrieval per topic (coverage, exclusion, evidence, fraud, deductible) |
| `vericlaim/consistency.py` | Cross-modal checks and fraud signals |
| `vericlaim/arbiter.py` | Blind, rule-based arbiter + `validate_citations` |
| `vericlaim/pipeline.py` | Orchestrator: parallel specialists, retries, error states, timings, trace |
| `vericlaim/letter.py` | Draft letter (template, optional LiteLLM rewrite with fallback) |
| `evaluation/` | Perturbation generator (20 scenarios) and metrics bench |
| `app/streamlit_app.py` | Demo, human review queue, evaluation dashboard |

### Fraud score

The score is the capped sum of triggered signal weights (`vericlaim/config.py`).
Following clause C-04, each **material contradiction** reaches the fraud-review threshold on its own:

| Signal | Weight | Type |
|---|---:|---|
| Repair estimate dated before the incident | 0.50 | material |
| Declared amount vs estimate differ by a factor >= 3 | 0.50 | material |
| Damaged area differs between declaration, estimate and images | 0.50 | material |
| Declared amount vs estimate differ by a factor 1.5 - 3 | 0.15 | minor |
| "Major damage" declared, estimate/images show moderate damage | 0.15 | minor |
| Policy started less than 30 days before the incident | 0.10 | context |
| Declaration more than 30 days after the incident | 0.10 | context |
| Declared amount above 8000 EUR | 0.05 | context |

Routing: score >= 0.50 -> fraud review; 0.25 - 0.50 or unresolved inconsistency -> human review.
Missing evidence never raises the fraud score (clause C-03): it routes to a human.
A high score is **never** presented as proof of fraud.

### Error states

`invalid_input` (schema, unknown policy, unsupported file), `low_quality` (unreadable document,
corrupted / blurry / dark image), `extraction_failed` (missing file, field not found),
`citation_invalid` (arbiter cited an unknown id: output rejected, kept in `rejected_outputs`,
regenerated), `needs_human_review`. The pipeline always runs to the end.

### Deterministic vs probabilistic

Everything in the decision path is deterministic and reproducible (same input -> same output).
Confidence values come from extraction reliability. An LLM is only optional, for rewording the
letter, and cannot change the decision, amounts or citations.

## Changes to the starter project

Added: `vericlaim/`, `evaluation/`, `tests/`, `app/`, `results/`, `data/generated/`,
`requirements.txt`, `pytest.ini`, this README, `docs/`. The starter files (brief, contract,
schema, synthetic data) are unchanged; `.gitignore` was extended; the original starter README
is kept in `docs/STARTER_README.md`.

## Limitations

- Real photos: only a quality gate is implemented; damage localisation on real photos (e.g. a
  YOLO / segmentation model trained on VehiDE) is not trained yet. SVG images are read through
  their embedded description.
- Zone matching does not know implicit positions of parts (a trunk is at the rear): one fraud
  case of the held-out set was missed for this reason.
- Fraud that leaves no inconsistency in the documents (staged but coherent claims) is not
  detected: no claim history or external data is available.
- Weak context signals (new policy + late declaration + high amount) send some honest claims to
  human review (5 false positives on the test set).
- The generated test set comes from our own scenario generator: wording, formats and values are
  randomised and it was never used for tuning, but it shares the authors' view of the problem.
- No audio modality, no persistence (Supabase) or tracing service (Langfuse).

## Team M&Ms

| Name | GitHub | Email |
|---|---|---|
| Mouad El Idrissi | mouad-el-idrissi | mouadelidrissi425@gmail.com |
| Moncef Alami | moncefalami | moncefalami72@gmail.com |
