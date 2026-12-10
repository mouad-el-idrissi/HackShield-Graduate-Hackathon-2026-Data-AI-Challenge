"""Blind arbiter and citation validator.

The arbiter receives ONLY the serialised EvidenceStore (a plain dict). It has no
access to the claim file, the attachments, the policies file or the contract file:
everything it needs must have been written into the EvidenceStore upstream.
Every statement of its reasoning cites evidence ids; the output is then checked by
`validate_citations` and rejected if any citation does not exist.
"""
from __future__ import annotations

from datetime import date
from typing import Any

from . import config
from .consistency import collect, risk_level
from .schemas import DecisionRecord, Evidence

COVERAGE_FOR_TYPE = {"collision": "collision_damage", "theft": "theft", "glass": "glass"}
EXCLUDED_TYPES = {"mechanical_failure": "C-02"}


def _clause_ids(store: dict[str, Any]) -> set[str]:
    """Clause ids (C-0X) present in the EvidenceStore."""
    return {e["attributes"]["clause_id"] for e in store["evidences"]
            if e["source_type"] == "contract" and "clause_id" in e.get("attributes", {})}


def validate_citations(decision: dict[str, Any], store: dict[str, Any]) -> list[str]:
    """Return the citations that do not exist in the EvidenceStore (empty list = valid)."""
    ev_ids = {e["evidence_id"] for e in store["evidences"]}
    clauses = _clause_ids(store)
    cited = list(decision.get("citations", []))
    for step in decision.get("reasoning", []):
        cited += step.get("cites", [])
    return sorted({c for c in cited if c not in ev_ids and c not in clauses})


def decide(store: dict[str, Any]) -> DecisionRecord:
    """Blind arbiter: decide from the serialised EvidenceStore only.

    Applies the rules in a fixed order (invalid input, policy, dates, exclusions,
    fraud review, missing evidence, inconsistencies, covered), records every reasoning
    step with its citations and returns a DecisionRecord."""
    evs = [Evidence(**e) for e in store["evidences"]]
    errors = store.get("processing_errors", [])
    g = collect(evs)
    by_id = g["by_id"]
    clauses = _clause_ids(store)
    reasoning: list[dict[str, Any]] = []

    def step(text: str, cites: list[str]):
        """Add one reasoning statement with the evidence and clause ids it relies on."""
        reasoning.append({"statement": text, "cites": [c for c in cites if c]})

    fraud = store["fraud"]
    score = float(fraud["score"])
    ml = fraud.get("ml_model") or {}   # advisory only: reported, never used to decide
    signals = fraud.get("signal_details", [])
    signal_refs = sorted({r for s in signals for r in s.get("evidence_ids", [])})
    error_states = sorted({e["state"] for e in errors})

    def record(decision, route, citations, explanation, eligible=None, missing=False, conf=None):
        """Build the DecisionRecord; confidence is the lowest confidence among cited evidence."""
        cited_conf = [by_id[c].confidence for c in citations if c in by_id]
        confidence = conf if conf is not None else (round(min(cited_conf), 3) if cited_conf else 0.0)
        states = list(error_states)
        if route != "automatic" and "needs_human_review" not in states:
            states.append("needs_human_review")
        return DecisionRecord(
            claim_id=store["claim_id"], decision=decision, route=route,
            fraud_score=score, fraud_risk=risk_level(score, missing),
            fraud_signals=fraud["signals"], eligible_amount_eur=eligible,
            citations=list(dict.fromkeys(citations)), confidence=confidence,
            needs_human_review=route != "automatic", error_states=states,
            explanation=explanation, reasoning=reasoning,
            ml_fraud_probability=ml.get("probability"), ml_top_factors=ml.get("top_factors", []))

    # 0. invalid input: the form could not be read
    if "ev-form-incident-date" not in by_id:
        step("The claim form could not be validated; no decision can be made.", [])
        return record("undetermined", "human_review", [],
                      "Invalid claim file: " + "; ".join(e["detail"] for e in errors), conf=0.0)

    # 1. policy
    if "ev-policy-period" not in by_id:
        step("No valid policy was found for this claim.", ["ev-form-incident-type"])
        return record("undetermined", "human_review", ["ev-form-incident-type"],
                      "The policy referenced by the claim is unknown; a handler must identify it.",
                      missing=True)

    inc_date = g["incident_date"]
    period = by_id["ev-policy-period"].attributes
    if not period.get("effective_from") or not period.get("effective_to"):
        cites = ["ev-policy-period", "C-03"]
        step("The policy effective dates are not available, so clause C-01 cannot be checked.", cites)
        return record("undetermined", "human_review", cites,
                      "Human review: the policy effective dates are missing; coverage cannot be confirmed.",
                      missing=True)
    start, end = date.fromisoformat(period["effective_from"]), date.fromisoformat(period["effective_to"])
    itype = g["incident_type"]
    coverage = by_id["ev-policy-coverage"].attributes["coverage"]
    high_fraud = score >= config.FRAUD_HIGH_THRESHOLD

    # 2. effective dates (clause C-01)
    if not (start <= inc_date <= end):
        cites = ["ev-form-incident-date", "ev-policy-period", "C-01"]
        step(f"The incident date {inc_date} is outside the policy period {start} to {end}.", cites)
        route = "fraud_review" if high_fraud else "automatic"
        return record("not_covered", route, cites,
                      f"Not covered: the incident ({inc_date}) is outside the policy period ({start} to {end}).",
                      eligible=0.0)

    # 3. exclusions and coverage
    if itype in EXCLUDED_TYPES and EXCLUDED_TYPES[itype] in clauses:
        cid = EXCLUDED_TYPES[itype]
        cites = ["ev-form-incident-type", "ev-policy-coverage", cid]
        step(f"The declared event '{itype}' is excluded by clause {cid}.", cites)
        route = "fraud_review" if high_fraud else "automatic"
        return record("not_covered", route, cites,
                      f"Not covered: '{itype.replace('_', ' ')}' without a collision is excluded (clause {cid}).",
                      eligible=0.0)
    needed = COVERAGE_FOR_TYPE.get(itype)
    if needed is None:
        step(f"The incident type '{itype}' is not handled automatically.", ["ev-form-incident-type"])
        return record("undetermined", "human_review", ["ev-form-incident-type"],
                      f"Unknown incident type '{itype}': human review required.", missing=True)
    if needed not in coverage:
        cites = ["ev-form-incident-type", "ev-policy-coverage"]
        step(f"The policy does not include the '{needed}' guarantee.", cites)
        route = "fraud_review" if high_fraud else "automatic"
        return record("not_covered", route, cites,
                      f"Not covered: the policy does not include the '{needed}' guarantee.", eligible=0.0)
    step(f"The incident ({itype}) falls within the policy period and the '{needed}' guarantee.",
         ["ev-form-incident-date", "ev-form-incident-type", "ev-policy-period", "ev-policy-coverage", "C-01"])

    # 4a. high fraud risk -> fraud review, never an accusation
    if high_fraud:
        cites = ["C-04", "C-01"] + signal_refs
        step("Material contradictions were found; clause C-04 requires a fraud review. "
             "A fraud signal is not proof of fraud.", cites)
        return record("undetermined", "fraud_review", cites,
                      "Sent to fraud review: " + " ".join(fraud["signals"]) +
                      " These signals are not proof of fraud.")

    # 4b. required evidence
    missing = []
    if not g["relevant_estimates"]:
        missing.append("a repair estimate documenting the declared event")
    if not g["damaged_images"]:
        missing.append("an image showing the declared damage")
    bad_attachments = [e for e in errors if e["state"] in ("low_quality", "extraction_failed", "invalid_input")]
    if missing or bad_attachments:
        cites = ["C-03", "ev-form-attachments"] + [i.evidence_id for i in g["images"]]
        detail = []
        if missing:
            detail.append("missing " + " and ".join(missing))
        if bad_attachments:
            detail.append("unusable attachment(s): " + "; ".join(
                f"{e.get('source_ref') or e['agent']} ({e['detail']})" for e in bad_attachments))
        step("Evidence is incomplete (" + "; ".join(detail) + "). Clause C-03: missing evidence "
             "does not prove fraud and requires human review.", cites)
        return record("undetermined", "human_review", cites,
                      "Human review: " + "; ".join(detail) + ".", missing=True)

    # 4c. medium risk or unresolved inconsistency
    consistency = store["consistency"]
    if score >= config.FRAUD_MEDIUM_THRESHOLD or consistency["status"] != "consistent":
        cites = ["C-04"] + (signal_refs or ["ev-form-description"])
        reasons = " ".join(consistency["issues"] + [s for s in fraud["signals"] if s not in consistency["issues"]])
        step(f"Fraud score {score} (review threshold {config.FRAUD_MEDIUM_THRESHOLD}) or unresolved "
             f"inconsistencies: {reasons}", cites)
        return record("undetermined", "human_review", cites,
                      f"Human review (fraud score {score}, not proof of fraud): {reasons}")

    # 4d. covered
    est = max(g["relevant_estimates"], key=lambda x: x["amount"].confidence)
    amount = est["amount"].attributes["amount_eur"]
    deductible = by_id["ev-policy-deductible"].attributes["deductible_eur"]
    eligible = max(0.0, amount - deductible)
    img = g["damaged_images"][0]
    cites = ["ev-form-incident-date", "ev-form-incident-type", "ev-policy-period", "ev-policy-coverage",
             est["amount"].evidence_id, img.evidence_id, "ev-policy-deductible", "C-01", "C-05"]
    step(f"The damage is documented by the image and the estimate ({amount:.0f} EUR).",
         [est["amount"].evidence_id, img.evidence_id])
    step(f"Clause C-05: the deductible of {deductible:.0f} EUR is subtracted: eligible amount {eligible:.0f} EUR.",
         [est["amount"].evidence_id, "ev-policy-deductible", "C-05"])
    rec = record("covered", "automatic", cites,
                 f"Covered collision. Eligible amount = estimate {amount:.0f} EUR - deductible "
                 f"{deductible:.0f} EUR = {eligible:.0f} EUR.", eligible=eligible)
    if rec.confidence < config.MIN_AUTO_CONFIDENCE:
        reasoning.append({"statement": f"Confidence {rec.confidence} is below the automatic threshold "
                                       f"{config.MIN_AUTO_CONFIDENCE}.", "cites": cites})
        return record("undetermined", "human_review", cites,
                      "Human review: evidence confidence too low for an automatic decision.")
    return rec
