"""Learned fraud model (logistic regression), advisory only.

The model reads the same EvidenceStore as the arbiter (never the raw files), turns it
into 13 numeric features and returns a fraud probability with the factors that weigh
most. Evidence completeness is deliberately not a feature: in the training data, files
with missing pieces are all honest, and the model learned "complete file = fraud", a
spurious shortcut. Missing evidence is handled by the rules (human review). It does NOT
change the decision: routing stays with the deterministic rules,
so every decision remains reproducible and traceable. The probability is reported
next to the rule-based score so both can be compared.

Training: `python evaluation/train_fraud_model.py` (scikit-learn), weights saved in
`vericlaim/models/fraud_logreg.json`. Inference below needs only the standard library.
"""
from __future__ import annotations

import json
import math
from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Any, Optional

from .consistency import collect
from .schemas import Evidence

MODEL_PATH = Path(__file__).resolve().parent / "models" / "fraud_logreg.json"

SIGNALS = ["estimate_before_incident", "amount_gap_major", "amount_gap_minor", "zone_mismatch",
           "severity_mismatch", "new_policy", "late_declaration", "high_amount"]

FEATURES = [f"signal_{s}" for s in SIGNALS] + [
    "amount_ratio_log", "estimate_lead_days", "policy_age_years", "declaration_delay_months",
    "declared_amount_log10"]

LABELS = {
    "signal_estimate_before_incident": "estimate dated before the incident",
    "signal_amount_gap_major": "declared amount far above the estimate",
    "signal_amount_gap_minor": "moderate gap between declared amount and estimate",
    "signal_zone_mismatch": "damaged area differs between pieces",
    "signal_severity_mismatch": "declared severity higher than observed",
    "signal_new_policy": "recent policy",
    "signal_late_declaration": "late declaration",
    "signal_high_amount": "high declared amount",
    "amount_ratio_log": "size of the amount gap",
    "estimate_lead_days": "days between estimate and incident",
    "policy_age_years": "age of the policy",
    "declaration_delay_months": "delay before declaration",
    "declared_amount_log10": "declared amount",
}


def _d(s: Optional[str]) -> Optional[date]:
    """Parse an ISO date string, or return None."""
    return date.fromisoformat(s) if s else None


def extract_features(evidences: list[Evidence], signal_keys: list[str]) -> dict[str, float]:
    """Build the 13 model features from the evidence and the triggered rule signals."""
    g = collect(evidences)
    f = {f"signal_{s}": float(s in signal_keys) for s in SIGNALS}
    inc = g["incident_date"]
    declared = g["declared_amount"] or 0.0
    est = g["relevant_estimates"][0] if g["relevant_estimates"] else None
    amount = est["amount"].attributes["amount_eur"] if est else None
    f["amount_ratio_log"] = abs(math.log(max(declared, 1) / max(amount, 1))) if amount else 0.0
    est_date = _d(est["date"].attributes["document_date"]) if est and est["date"] else None
    f["estimate_lead_days"] = max(0, (inc - est_date).days) / 30 if inc and est_date else 0.0
    period = g["policy_period"].attributes if g["policy_period"] else {}
    start = _d(period.get("effective_from"))
    f["policy_age_years"] = (inc - start).days / 365 if inc and start else 1.0
    decl = _d(g["declared_at"].attributes["declared_at"]) if g["declared_at"] else None
    f["declaration_delay_months"] = max(0, (decl - inc).days) / 30 if decl and inc else 0.0
    f["declared_amount_log10"] = math.log10(max(declared, 1))
    return f


@lru_cache(maxsize=1)
def load_model(path: str = str(MODEL_PATH)) -> Optional[dict[str, Any]]:
    """Load the trained weights, or None if the model has not been trained."""
    p = Path(path)
    return json.loads(p.read_text(encoding="utf-8")) if p.is_file() else None


def predict(features: dict[str, float], model: Optional[dict[str, Any]] = None) -> Optional[dict[str, Any]]:
    """Fraud probability and the 3 factors that push it most (standardised feature x weight)."""
    model = model or load_model()
    if model is None:
        return None
    contrib = {}
    z = model["intercept"]
    for name, w, mu, sd in zip(model["features"], model["coef"], model["mean"], model["std"]):
        c = w * (features[name] - mu) / (sd or 1.0)
        contrib[name] = c
        z += c
    prob = 1 / (1 + math.exp(-z))
    top = sorted(contrib.items(), key=lambda kv: -abs(kv[1]))[:3]
    return {
        "probability": round(prob, 3),
        "top_factors": [{"factor": LABELS[n], "effect": "raises" if c > 0 else "lowers",
                         "weight": round(c, 2)} for n, c in top],
        "model": model["name"],
        "role": "advisory: the decision is taken by the deterministic rules",
    }
