# `app/` - demo application

`streamlit_app.py` is a web interface on top of the `vericlaim` package.

## Start

From the project root, with the environment activated (see the main README):

```bash
streamlit run app/streamlit_app.py
```

Open <http://localhost:8501>. Stop with `Ctrl+C`.

## Tab 1 - Process a claim

1. **Claim source**
   - *Official synthetic cases*: the 4 claims of the organizers.
   - *Generated test set*: the 140 held-out claims; the scenario and the expected result are shown.
   - *Upload a claim*: your own claim JSON and its attachments (images, PDF, TXT).
2. **Perturbation** (optional, applied on a temporary copy, originals are never changed):
   remove the repair estimate, make it unreadable, corrupt the damage image,
   move the incident date 30 days later, inflate the declared amount x4, remove the incident date.
3. **Process claim** shows:
   - decision, route, fraud score and eligible amount, with the explanation and any error state;
   - the arbiter's reasoning, step by step, with the citations of each step;
   - the citations table: each id, whether it exists, its source, statement and confidence;
   - the fraud signals with their weight and evidence;
   - the probability of the learned fraud model and its 3 strongest factors (advisory);
   - expandable: full EvidenceStore (downloadable), trace and timings, draft letter.

Suggested demo: `CLM-SYN-001` (covered, 1550 EUR), `CLM-SYN-003` (fraud review),
then `CLM-SYN-001` with *Remove the repair estimate* (human review, clause C-03).

## Tab 2 - Human review queue

- **Load queue** runs the official claims and the first 60 test claims and lists those that were not
  decided automatically.
- For each claim: explanation, citations, optional note, and **Approve / Decline / Request documents**.
- **Reviewer decisions** (top of the tab): counters, a filterable table, download as JSON, clear.
  Saved locally in `reviews/review-decisions.json` (not committed).
- Claims refused automatically (`not_covered`) are not in the queue; see them in tab 1.

## Tab 3 - Evaluation dashboard

Choose `eval-test` (held-out), `eval-official` or `eval-dev` to see accuracy, review rates, citation
validity, fraud precision / recall / F1, the rules vs learned model comparison, latency, cost, the routing confusion matrix, the fraud score
distribution, accuracy per scenario and the list of errors. The numbers are read from `results/`.
