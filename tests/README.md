# `tests/` - automated tests

`test_pipeline.py` contains 28 tests (pytest). Run them from the project root:

```bash
python -m pytest -q
```

The saved output of the last run is in [`results/pytest-output.txt`](../results/pytest-output.txt).

## Official cases

| Test | Checks |
|---|---|
| `test_official_case` (x4) | decision, route, required clauses and fraud risk of each official claim |
| `test_case_001_amount_after_deductible` | 1850 - 300 = 1550 EUR, no human review |
| `test_case_003_no_accusation` | the fraud review says the signals are not proof of fraud |

## Traceability

| Test | Checks |
|---|---|
| `test_all_citations_exist` (x4) | every citation exists in the EvidenceStore |
| `test_evidence_store_matches_official_schema` (x4) | every EvidenceStore passes `contracts/evidence-store.schema.json` |
| `test_invented_citation_is_rejected` | an arbiter citing `ev-invented-proof` and `C-99` is rejected, recorded and routed to a human |
| `test_arbiter_is_blind_to_raw_files` | raw files deleted, arbiter rerun: same decision |
| `test_arbiter_source_has_no_file_access` | the arbiter code contains no file-reading call |
| `test_decision_record_type` | the arbiter returns a typed decision |

## Robustness (perturbations)

| Test | Perturbation | Expected |
|---|---|---|
| `test_missing_attachment_file` | estimate file deleted | human review, `extraction_failed`, C-03 |
| `test_unreadable_document` | estimate replaced by binary garbage | human review, `low_quality` |
| `test_corrupted_image` | broken SVG | human review, `low_quality` |
| `test_changed_date_before_estimate_goes_to_fraud_review` | incident date moved after the estimate date | fraud review, C-04 |
| `test_date_outside_policy_not_covered` | incident before the policy start | not covered, C-01 |
| `test_invalid_input_is_explicit` | incident date removed | `invalid_input`, human review |
| `test_unknown_policy_goes_to_human` | unknown policy id | human review |
| `test_unsupported_file_type` | `.exe` attachment | `invalid_input`, human review |
| `test_pdf_estimate_is_read` | estimate supplied as a real PDF | covered, 1550 EUR |
| `test_sample_demo_claim_runs` | organizers' sample claim | runs, valid EvidenceStore |
