# Generated claim sets

Labelled synthetic claims produced by `evaluation/generate_cases.py` (20 scenarios: clean collisions,
missing or unreadable documents, blurry photos, claims outside the policy period, exclusions,
backdated estimates, inflated amounts, zone mismatches, weak signals, staged frauds, invalid input...).
Wording (French/English), estimate layout, number and date formats, file format (TXT/PDF) and
values are randomised.

| Folder | Seed | Claims | Use |
|---|---:|---:|---|
| `train/` | 11 | 420 | Training set of the learned fraud model. |
| `dev/` | 7 | 86 | Development: used while building the rules, and to validate the model. |
| `test/` | 2026 | 140 | Held-out test set: generated after the rules were frozen, evaluated once, never used for tuning. |

Each folder contains `claims.json`, `policies.json`, `labels.json` (expected decision, route, fraud
label, required clauses, eligible amount) and `files/` (images, photos and estimates of each claim).

Regenerate: `python evaluation/generate_cases.py --seed 2026 --out data/generated/test`.
All data is synthetic.
