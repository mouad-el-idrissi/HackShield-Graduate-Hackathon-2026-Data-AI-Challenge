"""Train the advisory fraud model (logistic regression) on the training set.

    python evaluation/train_fraud_model.py

Training set: data/generated/train (seed 11). Validation: data/generated/dev (seed 7).
The held-out test set (seed 2026) is not used here; it is only scored by run_eval.py.
Features are computed from the EvidenceStore produced by the pipeline, exactly as at
inference time. Weights are saved to vericlaim/models/fraud_logreg.json.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import f1_score, precision_score, recall_score, roc_auc_score

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from vericlaim.intake import load_policies  # noqa: E402
from vericlaim.ml_fraud import FEATURES, MODEL_PATH, extract_features  # noqa: E402
from vericlaim.pipeline import process_claim  # noqa: E402
from vericlaim.schemas import Evidence  # noqa: E402


def featurise(folder: Path) -> tuple[np.ndarray, np.ndarray]:
    """Run the pipeline on every claim of a set and return (features, fraud labels)."""
    claims = json.loads((folder / "claims.json").read_text(encoding="utf-8"))
    labels = {l["claim_id"]: l["fraud"] for l in json.loads((folder / "labels.json").read_text(encoding="utf-8"))}
    policies = load_policies(folder / "policies.json")
    X, y = [], []
    for raw in claims:
        store = process_claim(raw, folder, policies)["evidence_store"]
        if not store["evidences"]:          # invalid claims have no evidence to score
            continue
        evs = [Evidence(**e) for e in store["evidences"]]
        keys = [s["signal"] for s in store["fraud"].get("signal_details", [])]
        f = extract_features(evs, keys)
        X.append([f[n] for n in FEATURES])
        y.append(int(labels[raw["claim_id"]]))
    return np.array(X, dtype=float), np.array(y)


def scores(y, p, threshold=0.5) -> dict:
    """AUC, precision, recall and F1 at the threshold."""
    pred = (p >= threshold).astype(int)
    return {"auc": round(float(roc_auc_score(y, p)), 3),
            "precision": round(float(precision_score(y, pred, zero_division=0)), 3),
            "recall": round(float(recall_score(y, pred, zero_division=0)), 3),
            "f1": round(float(f1_score(y, pred, zero_division=0)), 3),
            "n": int(len(y)), "positives": int(y.sum())}


def main() -> None:
    """Train, validate and save the model."""
    Xtr, ytr = featurise(ROOT / "data" / "generated" / "train")
    Xva, yva = featurise(ROOT / "data" / "generated" / "dev")
    mean, std = Xtr.mean(axis=0), Xtr.std(axis=0)
    std[std == 0] = 1.0
    clf = LogisticRegression(C=1.0, class_weight="balanced", max_iter=2000)
    clf.fit((Xtr - mean) / std, ytr)
    p_tr = clf.predict_proba((Xtr - mean) / std)[:, 1]
    p_va = clf.predict_proba((Xva - mean) / std)[:, 1]
    model = {
        "name": "fraud_logreg_v1",
        "algorithm": "logistic regression (scikit-learn), class_weight=balanced, C=1.0, standardised features",
        "features": FEATURES,
        "mean": [round(float(v), 6) for v in mean],
        "std": [round(float(v), 6) for v in std],
        "coef": [round(float(v), 6) for v in clf.coef_[0]],
        "intercept": round(float(clf.intercept_[0]), 6),
        "trained_on": "data/generated/train (seed 11)",
        "validated_on": "data/generated/dev (seed 7)",
        "train_metrics": scores(ytr, p_tr),
        "validation_metrics": scores(yva, p_va),
    }
    MODEL_PATH.parent.mkdir(parents=True, exist_ok=True)
    MODEL_PATH.write_text(json.dumps(model, indent=2), encoding="utf-8")
    print(json.dumps({k: model[k] for k in ("train_metrics", "validation_metrics")}, indent=1))
    for n, c in sorted(zip(FEATURES, model["coef"]), key=lambda x: -abs(x[1])):
        print(f"  {n:32s} {c:+.3f}")


if __name__ == "__main__":
    main()
