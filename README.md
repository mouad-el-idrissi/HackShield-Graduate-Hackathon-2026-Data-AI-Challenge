# VeriClaim - Explainable automobile claim triage

**Team M&Ms** - HackShield Graduate Hackathon E2, Data & AI Challenge - branch `BRANCH_M&Ms`

> **Project report (PDF): [VeriClaim_Report_MandMs.pdf](VeriClaim_Report_MandMs.pdf)**
> (also in [`docs/`](docs/VeriClaim_Report_MandMs.pdf); LaTeX source in [`docs/report/`](docs/report/report.tex))
>
> **Presentation: [PowerPoint](docs/presentation/VeriClaim_Presentation_MandMs.pptx) · [PDF](docs/presentation/VeriClaim_Presentation_MandMs.pdf)**

VeriClaim receives an automobile insurance claim (declaration form, damage images, repair estimate),
turns every finding into a cited piece of evidence, retrieves the applicable contract clauses,
computes an explainable fraud-risk score, and lets a **blind arbiter** decide:
**covered**, **not covered**, **human review** or **fraud review**.
Every statement of a decision cites an evidence id, and a decision citing an id that does not exist
is rejected.

| | |
|---|---|
| Official cases | **4 / 4 correct** |
| Held-out test set (140 claims) | **92.1 %** correct decision and route |
| Citations pointing to existing evidence | **100 %** |
| Fraud detection | precision **100 %**, recall **77.8 %** |
| Learned fraud model (logistic regression) | ranks frauds better than the rules: AUC **0.922** vs 0.869 (advisory) |
| Speed and cost | about **7 ms** per claim, **0 EUR**, runs offline on a laptop |

---

## Contents

1. [Quick start: run the app](#1-quick-start-run-the-app)
2. [What the app shows](#2-what-the-app-shows)
3. [Results](#3-results)
4. [How it works](#4-how-it-works)
5. [Repository map](#5-repository-map)
6. [All commands](#6-all-commands)
7. [Decision rules and fraud score](#7-decision-rules-and-fraud-score)
8. [Traceability guarantees and error states](#8-traceability-guarantees-and-error-states)
9. [Data and confidentiality](#9-data-and-confidentiality)
10. [Changes to the starter project](#10-changes-to-the-starter-project)
11. [Limitations and next steps](#11-limitations-and-next-steps)
12. [Team](#12-team)

---

## 1. Quick start: run the app

Requirements: Python 3.10 or newer, Git. No API key, no database, no GPU.

**Windows (cmd)**

```bat
git clone https://github.com/mouad-el-idrissi/HackShield-Graduate-Hackathon-2026-Data-AI-Challenge.git
cd HackShield-Graduate-Hackathon-2026-Data-AI-Challenge
git checkout "BRANCH_M&Ms"
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
streamlit run app/streamlit_app.py
```

**Linux / macOS**

```bash
git clone https://github.com/mouad-el-idrissi/HackShield-Graduate-Hackathon-2026-Data-AI-Challenge.git
cd HackShield-Graduate-Hackathon-2026-Data-AI-Challenge
git checkout "BRANCH_M&Ms"
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
streamlit run app/streamlit_app.py
```

The app opens at <http://localhost:8501>. Stop it with `Ctrl+C`.
Next time, only activate the environment and run the last line.

Without the app, the 4 official claims run in one command:

```bash
python -m vericlaim synthetic
```

---

## 2. What the app shows

| Tab | What you can do |
|---|---|
| **Process a claim** | Pick an official claim, a claim of the test set (its expected result is shown) or upload your own. Optionally apply a **perturbation** (remove the estimate, make it unreadable, corrupt the image, move the date, inflate the amount, remove the date). Then see the decision, the arbiter's reasoning step by step, every citation with the evidence behind it, the fraud signals, the probability of the learned fraud model with its top 3 factors, the full EvidenceStore, the trace with timings and the draft letter. |
| **Human review queue** | The claims the system did not decide alone. For each one: reasons, citations, a note, and **Approve / Decline / Request documents**. Decisions are counted and listed at the top of the tab and saved in `reviews/review-decisions.json`. |
| **Evaluation dashboard** | Metrics of the official, development and held-out test sets: accuracy, review rates, citation validity, fraud precision and recall, rules vs learned model comparison, latency, routing confusion matrix, fraud score distribution, accuracy per scenario and the list of errors. |

Details: [`app/README.md`](app/README.md).

---

## 3. Results

| Set | Claims | Decision + route accuracy | Valid citations | Fraud precision / recall / F1 | Human review rate | Latency p95 |
|---|---:|---:|---:|---:|---:|---:|
| Official synthetic cases | 4 | **100 %** | 100 % | 100 / 100 / 100 % | 25 % | < 10 ms |
| Development set (seed 7) | 86 | 93.0 % | 100 % | 100 / 82.4 / 90.3 % | 40.7 % | 8.7 ms |
| **Held-out test set** (seed 2026, never used for tuning) | 140 | **92.1 %** | **100 %** | **100 / 77.8 / 87.5 %** | 40.7 % | 6.8 ms |

**Learned fraud model vs rules** (claims with evidence, threshold 0.5)

| Set | Rules AUC | Logistic regression AUC | Precision / recall at 0.5 (both) |
|---|---:|---:|---|
| Validation (dev, 84 claims) | 0.896 | **0.956** | 100 % / 82.4 % |
| **Held-out test (136 claims)** | 0.869 | **0.922** | 100 % / 77.8 % |

The model separates frauds from honest claims more finely (higher AUC) and catches the same
frauds at 0.5. The 6 frauds both miss leave no trace in the documents. See
[section 7](#7-decision-rules-and-fraud-score).

| Official case | Expected | Obtained |
|---|---|---|
| `CLM-SYN-001` | covered, automatic, low risk, C-01 + C-05 | covered, fraud 0.00, **1550 EUR** (1850 - 300 deductible), cites C-01 and C-05 |
| `CLM-SYN-002` | human review, C-03 | human review: estimate missing and the image shows no damage; cites C-03 |
| `CLM-SYN-003` | fraud review, high risk, C-01 + C-04 | fraud review, score 1.00, 4 signals (estimate dated before the incident, amount 5.3 times higher...), cites C-04 and C-01, no accusation |
| `CLM-SYN-004` | not covered, low risk, C-02 | not covered (mechanical failure excluded), fraud 0.00, cites C-02 |

The 11 errors of the test set are listed and explained in
[`results/eval-test/errors.md`](results/eval-test/errors.md) and in the report.
All result files: [`results/README.md`](results/README.md).
Full report: [`docs/VeriClaim_Report_MandMs.pdf`](docs/VeriClaim_Report_MandMs.pdf).

---

## 4. How it works

```text
Claim file
   |
   v
1. Intake ............ validates the claim, finds the policy, checks every attachment
   |
   v
2. Specialists ....... run in parallel, each writes evidence with an id and a confidence
   |   form agent      declaration form (JSON)
   |   policy agent    policy dates, coverage, deductible
   |   image agent     damage in SVG images, quality of photos
   |   document agent  repair estimate (TXT / PDF): amount, date, damaged area
   v
3. EvidenceStore ..... all evidence, validated against contracts/evidence-store.schema.json
   |
   +--> 4. Contract reasoner ...... BM25 retrieval of clauses C-01..C-05, written back as evidence
   +--> 5. Consistency + fraud .... cross-checks between inputs, named and weighted signals
   +--> 5b. Learned fraud model ... logistic regression on the evidence: probability + top factors (advisory)
   |
   v
6. Blind arbiter ..... decides from a JSON copy of the EvidenceStore only, cites every step
   |
   v
7. Citation validator  a citation that does not exist -> output rejected, regenerated, human review
   |
   v
8. Decision JSON + draft letter
```

The orchestrator is plain code: the order of steps, the retries and the error states are fixed.
The whole decision path is deterministic, so the same claim always gives the same decision.
Module by module: [`vericlaim/README.md`](vericlaim/README.md).

---

## 5. Repository map

Folders and files marked **(starter)** come from the organizers' starter kit and are unchanged.
Everything else was written by the team.

```text
.
├── README.md                 this guide
├── VeriClaim_Report_MandMs.pdf   project report (PDF)
├── requirements.txt          Python libraries
├── pytest.ini                test configuration
├── .gitignore
│
├── vericlaim/                THE SYSTEM (Python package)
│   ├── config.py             thresholds and fraud weights
│   ├── schemas.py            data models
│   ├── intake.py             claim validation
│   ├── text_utils.py         zone and severity vocabulary
│   ├── agents/               form, policy, image and document agents
│   ├── evidence_store.py     EvidenceStore and schema validation
│   ├── contract_rag.py       clause retrieval (BM25)
│   ├── consistency.py        cross-checks and fraud signals
│   ├── ml_fraud.py           learned fraud model (logistic regression, advisory)
│   ├── models/               trained weights of the fraud model (JSON)
│   ├── arbiter.py            blind arbiter and citation validator
│   ├── pipeline.py           orchestrator
│   ├── letter.py             draft letter
│   └── __main__.py           command line
│
├── app/                      Streamlit demo (3 tabs)
├── tests/                    32 automated tests
├── evaluation/               test-case generator, model training and metrics bench
│
├── data/
│   ├── synthetic-dataset/    (starter) the 4 official claims, policies, contract, expected results
│   ├── sample-claim/         (starter) demo claim with 3 images and an estimate
│   ├── vehide/               (starter) download instructions for the VehiDE photos
│   └── generated/            training set (420), development set (86) and held-out test set (140)
│
├── results/                  outputs of the official claims, metrics and errors
├── docs/                     PDF report, presentation (PPTX and PDF), LaTeX source, starter README
│
├── contracts/                (starter) official EvidenceStore JSON schema
├── BRIEF.md                  (starter) the subject
├── ARCHITECTURE.md           (starter) reference architecture
├── DATASETS.md               (starter) allowed datasets
├── EVALUATION.md             (starter) grading grid
├── EVALUATOR_GUIDE.md        (starter) how the jury tests the teams
├── RESULTS_EXPECTATIONS.md   (starter) expected output format
├── SUBMISSION.md             (starter) submission checklist
├── COLLABORATION.md          (starter) old branch instructions, replaced by the organizers' email
├── .env.example              (starter) optional API keys; not needed by our system
└── Sinistres_Fraude_VeriClaim_Fiche_Projet_Hackathon 1 1.docx   (starter) project sheet
```

Each team folder has its own README:
[`vericlaim/`](vericlaim/README.md) ·
[`app/`](app/README.md) ·
[`tests/`](tests/README.md) ·
[`evaluation/`](evaluation/README.md) ·
[`data/`](data/README.md) ·
[`results/`](results/README.md) ·
[`docs/`](docs/README.md)

---

## 6. All commands

| Goal | Command |
|---|---|
| Run the demo app | `streamlit run app/streamlit_app.py` |
| Run the 4 official claims (writes `results/synthetic/`) | `python -m vericlaim synthetic` |
| Same, with the trace and the letter | `python -m vericlaim synthetic -v` |
| Run one claim of a list | `python -m vericlaim run data/synthetic-dataset/claims.json --id CLM-SYN-003 -v` |
| Run the organizers' demo claim | `python -m vericlaim run data/sample-claim/claim.json -v` |
| Save a result to a file | `python -m vericlaim run <claim.json> --out result.json` |
| Run the 32 tests | `python -m pytest -q` |
| Retrain the fraud model (needs scikit-learn) | `python evaluation/train_fraud_model.py` |
| Regenerate the held-out test set | `python evaluation/generate_cases.py --seed 2026 --out data/generated/test` |
| Evaluate the test set | `python evaluation/run_eval.py --set data/generated/test --out results/eval-test` |
| Evaluate the official claims | `python evaluation/run_eval.py --official --out results/eval-official` |

---

## 7. Decision rules and fraud score

**Arbiter rules, in this order**

1. Invalid claim or unknown policy: human review.
2. Incident outside the policy dates: **not covered** (C-01).
3. Mechanical failure: **not covered** (C-02). Guarantee missing from the policy: **not covered**.
4. Fraud score of 0.50 or more: **fraud review** (C-04). A signal is never presented as proof of fraud.
5. Missing or unusable evidence (no estimate for the declared event, no image showing damage,
   unreadable file): **human review** (C-03). Missing evidence never raises the fraud score.
6. Fraud score of 0.25 or more, or an unresolved inconsistency: **human review**.
7. Otherwise **covered**: eligible amount = estimate - deductible (C-01, C-05); if the evidence
   confidence is below 0.70, human review.

**Fraud signals** (score = capped sum of the triggered weights, settings in `vericlaim/config.py`)

| Signal | Weight | Type |
|---|---:|---|
| Repair estimate dated before the incident | 0.50 | material |
| Declared amount and estimate differ by a factor of 3 or more | 0.50 | material |
| Damaged area differs between declaration, estimate and images | 0.50 | material |
| Declared amount and estimate differ by a factor between 1.5 and 3 | 0.15 | minor |
| Major damage declared, moderate damage in the estimate or images | 0.15 | minor |
| Policy started less than 30 days before the incident | 0.10 | context |
| Declaration more than 30 days after the incident | 0.10 | context |
| Declared amount above 8000 EUR | 0.05 | context |

**Learned fraud model (advisory).** A logistic regression (`vericlaim/ml_fraud.py`) reads the same
EvidenceStore and computes 13 features: the 8 signals above plus the size of the amount gap, the
days between estimate and incident, the age of the policy, the declaration delay and the declared
amount. It was trained on a separate set (seed 11, 420 claims), validated on the development set and
scored once on the held-out test set. Its probability and its 3 strongest factors are shown with
each decision, but **the decision stays with the rules**, so it remains reproducible and fully cited.
During training the model first learned that "a complete file means fraud" (in the data, files with
missing pieces are all honest); this shortcut was removed by excluding completeness from the features.

Clause C-04 says a material contradiction requires a fraud review, so each material signal reaches
the 0.50 threshold on its own; context signals alone cannot.

---

## 8. Traceability guarantees and error states

| Guarantee | How it is enforced and tested |
|---|---|
| The arbiter never reads raw files | It receives a JSON copy of the EvidenceStore. A test deletes every raw file and reruns it: same decision. Another test checks its code has no file access. |
| Every citation exists | `validate_citations` checks the decision and every reasoning step. A test injects `ev-invented-proof` and `C-99`: the output is rejected, kept in `rejected_outputs`, regenerated and routed to a human. |
| The EvidenceStore follows the official format | Validated against `contracts/evidence-store.schema.json` on every claim. |
| The learned model never decides | A test removes the model and checks that every decision, route, citation and amount is unchanged. |
| Failures never crash the pipeline | Each failure becomes an error state and the claim goes to a human. |

| Error state | Raised when |
|---|---|
| `invalid_input` | claim does not match the schema, unknown policy, unsupported file type |
| `low_quality` | unreadable document, corrupted, blurry, dark or too small image |
| `extraction_failed` | referenced file missing, amount or date not found |
| `citation_invalid` | the arbiter cited an id that does not exist |
| `needs_human_review` | any claim not decided automatically |

---

## 9. Data and confidentiality

- All data is synthetic: the organizers' cases and our generated sets. No real customer data.
- No API key, password or token is needed or committed. `.env` files are ignored by Git.
- The VehiDE photos are not committed (`data/vehide/` keeps only the instructions).
- Reviewer decisions saved by the demo stay on the local machine (`reviews/` is ignored).

---

## 10. Changes to the starter project

- **Added:** `vericlaim/`, `app/`, `tests/`, `evaluation/`, `data/generated/`, `results/`, `docs/`,
  `requirements.txt`, `pytest.ini`, and a README in each of these folders.
- **Replaced:** this `README.md`. The original is kept in [`docs/STARTER_README.md`](docs/STARTER_README.md).
- **Extended:** `.gitignore`.
- **Unchanged:** the brief, guides, contract, schema and the organizers' data.

---

## 11. Limitations and next steps

| Limitation | Next step |
|---|---|
| Real photos only get a quality check; damage is read from the SVG drawings' descriptions | Train a damage detector and segmenter on VehiDE |
| The learned fraud model is trained on synthetic data and is advisory only | Retrain it on real labelled claims, then let it adjust the review threshold; document question-answering for unseen estimate layouts |
| The area matcher does not know that a trunk is at the rear (1 missed fraud) | Map each car part to its position |
| Frauds with fully consistent documents are not detected (5 misses) | Claim history and repairer data |
| Weak context signals send some honest claims to a human (5 cases) | Calibrate the weights on real outcomes |
| The test set comes from our own generator | Evaluate on real, anonymised claims |
| No audio, no database, no tracing service | Whisper transcription, Supabase, Langfuse |

---

## 12. Team

| Name | GitHub | Email |
|---|---|---|
| Mouad El Idrissi | [mouad-el-idrissi](https://github.com/mouad-el-idrissi) | mouadelidrissi425@gmail.com |
| Moncef Alami | [moncefalami](https://github.com/moncefalami) | moncefalami72@gmail.com |
