# `data/` - claims, policies and contract

| Folder | Origin | Content |
|---|---|---|
| `synthetic-dataset/` | starter kit (unchanged) | The **4 official claims** (`claims.json`), their policies (`policies.json`), the 5-clause contract (`contracts/auto-policy-synthetic.md`) and the expected results (`expected-results.json`). |
| `sample-claim/` | starter kit (unchanged) | Demo claim with 3 SVG images (left side damaged, front and rear intact), a repair estimate (`repair-estimate.txt`) and an example EvidenceStore. The official claims reuse these attachments. |
| `vehide/` | starter kit (unchanged) | Download instructions for the VehiDE photo dataset. The photos are not committed. |
| `generated/` | team | Training set (420 claims), development set (86 claims) and held-out test set (140 claims) produced by `evaluation/generate_cases.py`. See [`generated/README.md`](generated/README.md). |

## Contract clauses used by the system

| Clause | Rule |
|---|---|
| C-01 | Collision damage is covered within the policy dates if the damage matches the declared event. |
| C-02 | Mechanical failure without a collision is excluded. |
| C-03 | Evidence is required; missing evidence is not fraud, it requires human review. |
| C-04 | Material contradictions require a fraud review; a signal is not proof of fraud. |
| C-05 | The deductible is subtracted from the eligible repair amount. |

All data is synthetic.
