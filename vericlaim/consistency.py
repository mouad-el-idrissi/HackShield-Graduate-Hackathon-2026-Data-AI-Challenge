"""Consistency auditor and fraud aggregator.

Both read ONLY the EvidenceStore evidences. Each signal names the evidence ids
it is based on, so every point of the fraud score can be traced.
"""
from __future__ import annotations

from datetime import date
from typing import Any

from . import config
from .schemas import Evidence
from .text_utils import zones_compatible

# incident type -> repair categories that can document it
RELEVANT_CATEGORIES = {
    "collision": {"bodywork", "unknown"},
    "mechanical_failure": {"mechanical", "unknown"},
    "glass": {"bodywork", "unknown"},
    "theft": {"bodywork", "mechanical", "unknown"},
}


def _d(s: str | None) -> date | None:
    """Parse an ISO date string, or return None."""
    return date.fromisoformat(s) if s else None


def collect(evs: list[Evidence]) -> dict[str, Any]:
    """Group evidence by role. Shared by the auditor, the fraud aggregator and the arbiter."""
    by_id = {e.evidence_id: e for e in evs}
    itype_ev = by_id.get("ev-form-incident-type")
    itype = itype_ev.attributes.get("incident_type") if itype_ev else None
    estimates = []
    for e in evs:
        if e.source_type == "pdf" and e.evidence_id.endswith("-amount"):
            base = e.evidence_id[: -len("-amount")]
            zone_ev = by_id.get(base + "-zone")
            date_ev = by_id.get(base + "-date")
            category = zone_ev.attributes.get("repair_category", "unknown") if zone_ev else "unknown"
            relevant = category in RELEVANT_CATEGORIES.get(itype or "", {"unknown", "bodywork", "mechanical"})
            estimates.append({"amount": e, "zone": zone_ev, "date": date_ev,
                              "category": category, "relevant": relevant})
    images = [e for e in evs if e.source_type == "image"]
    return {
        "by_id": by_id,
        "incident_type": itype,
        "incident_date": _d(by_id["ev-form-incident-date"].attributes["incident_date"])
        if "ev-form-incident-date" in by_id else None,
        "declared_amount": by_id["ev-form-declared-amount"].attributes["declared_amount_eur"]
        if "ev-form-declared-amount" in by_id else None,
        "description": by_id.get("ev-form-description"),
        "declared_at": by_id.get("ev-form-declared-at"),
        "policy_period": by_id.get("ev-policy-period"),
        "estimates": estimates,
        "relevant_estimates": [x for x in estimates if x["relevant"]],
        "images": images,
        "damaged_images": [e for e in images if e.attributes.get("damage_visible") is True],
    }


def audit(evs: list[Evidence]) -> dict[str, Any]:
    """Return {'status', 'issues', 'signals'}; signals feed the fraud score."""
    g = collect(evs)
    issues: list[str] = []
    signals: list[dict[str, Any]] = []
    inc_date = g["incident_date"]

    def sig(key: str, text: str, refs: list[str]):
        """Record one fraud signal with its weight, explanation and evidence ids."""
        signals.append({"signal": key, "weight": config.FRAUD_WEIGHTS[key],
                        "explanation": text, "evidence_ids": refs})
        if key in config.INCONSISTENCY_SIGNALS:
            issues.append(text)

    for est in g["estimates"]:
        if not est["relevant"]:
            issues.append(f"The repair estimate ({est['category']}) does not document the declared "
                          f"'{g['incident_type']}' event; it is not used for cross-checks.")

    for est in g["relevant_estimates"]:
        a = est["amount"]
        if est["date"] and inc_date:
            ddate = _d(est["date"].attributes["document_date"])
            if ddate < inc_date:
                sig("estimate_before_incident",
                    f"The repair estimate is dated {ddate}, before the declared incident ({inc_date}).",
                    [est["date"].evidence_id, "ev-form-incident-date"])
        declared = g["declared_amount"]
        amount = a.attributes["amount_eur"]
        if declared and amount:
            ratio = max(declared, amount) / max(min(declared, amount), 1)
            refs = [a.evidence_id, "ev-form-declared-amount"]
            if ratio >= config.AMOUNT_GAP_MAJOR:
                sig("amount_gap_major", f"Declared amount ({declared:.0f} EUR) and estimate "
                    f"({amount:.0f} EUR) differ by a factor {ratio:.1f}.", refs)
            elif ratio >= config.AMOUNT_GAP_MINOR:
                sig("amount_gap_minor", f"Declared amount ({declared:.0f} EUR) and estimate "
                    f"({amount:.0f} EUR) differ by a factor {ratio:.1f}.", refs)

    # zone agreement between form, estimate and images
    desc = g["description"]
    form_zone = desc.attributes.get("zone") if desc else {}
    zone_refs: list[str] = []
    for est in g["relevant_estimates"]:
        if est["zone"] and form_zone and not zones_compatible(form_zone, est["zone"].attributes["zone"]):
            zone_refs += [desc.evidence_id, est["zone"].evidence_id]
        if est["zone"] and g["damaged_images"] and not any(
                zones_compatible(img.attributes["zone"], est["zone"].attributes["zone"])
                for img in g["damaged_images"]):
            zone_refs += [est["zone"].evidence_id] + [i.evidence_id for i in g["damaged_images"]]
    if form_zone and g["damaged_images"] and not any(
            zones_compatible(form_zone, img.attributes["zone"]) for img in g["damaged_images"]):
        zone_refs += [desc.evidence_id] + [i.evidence_id for i in g["damaged_images"]]
    if zone_refs:
        sig("zone_mismatch", "The damaged area differs between the declaration, the estimate and/or the images.",
            sorted(set(zone_refs)))

    # declared severity vs observed severity
    if desc and desc.attributes.get("declared_severity") == "high":
        small_estimate = any(e["amount"].attributes["amount_eur"] < 3000 for e in g["relevant_estimates"])
        moderate_imgs = g["damaged_images"] and all(
            i.attributes.get("severity") != "severe" for i in g["damaged_images"])
        if small_estimate or moderate_imgs:
            refs = [desc.evidence_id] + [e["amount"].evidence_id for e in g["relevant_estimates"]] \
                + [i.evidence_id for i in g["damaged_images"]]
            sig("severity_mismatch", "Major damage is declared but the estimate/images show moderate damage.", refs)

    # timing signals
    if g["policy_period"] and inc_date:
        start = _d(g["policy_period"].attributes.get("effective_from"))
        if start and 0 <= (inc_date - start).days < config.NEW_POLICY_DAYS:
            sig("new_policy", f"The incident occurred {(inc_date - start).days} days after the policy start.",
                ["ev-policy-period", "ev-form-incident-date"])
    if g["declared_at"] and inc_date:
        delay = (_d(g["declared_at"].attributes["declared_at"]) - inc_date).days
        if delay > config.LATE_DECLARATION_DAYS:
            sig("late_declaration", f"The claim was declared {delay} days after the incident.",
                ["ev-form-declared-at", "ev-form-incident-date"])
    if g["declared_amount"] and g["declared_amount"] > config.HIGH_AMOUNT_EUR:
        sig("high_amount", f"High declared amount ({g['declared_amount']:.0f} EUR).", ["ev-form-declared-amount"])

    # damage declared but not visible on any provided image (not a fraud signal: needs a human)
    if g["images"] and not g["damaged_images"] and g["incident_type"] == "collision":
        issues.append("No provided image shows the declared damage.")

    fraud_issue = any(s["weight"] >= config.FRAUD_HIGH_THRESHOLD for s in signals)
    status = "inconsistent" if fraud_issue else ("ambiguous" if issues else "consistent")
    return {"status": status, "issues": issues, "signals": signals}


def fraud_score(signals: list[dict[str, Any]]) -> float:
    """Fraud score: sum of the weights of the triggered signals, capped at 1."""
    return round(min(1.0, sum(s["weight"] for s in signals)), 3)


def risk_level(score: float, evidence_missing: bool) -> str:
    """Risk label: high (>= 0.5), unknown (evidence missing), medium (>= 0.25) or low."""
    if score >= config.FRAUD_HIGH_THRESHOLD:
        return "high"
    if evidence_missing:
        return "unknown"
    if score >= config.FRAUD_MEDIUM_THRESHOLD:
        return "medium"
    return "low"
