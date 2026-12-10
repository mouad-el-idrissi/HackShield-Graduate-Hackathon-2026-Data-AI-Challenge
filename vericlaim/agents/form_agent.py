"""Form agent: turns the declaration form into structured evidence."""
from __future__ import annotations

from ..schemas import Claim, Evidence
from ..text_utils import declared_severity, extract_zone, zone_label


def run(claim: Claim) -> list[Evidence]:
    """Turn the claim form into evidence: incident date, type, description, declared amount,
    attachments and declaration date (ids ev-form-*)."""
    inc = claim.incident
    zone = extract_zone(f"{inc.description} {inc.location or ''}")
    severity = declared_severity(inc.description)
    ev = [
        Evidence(
            evidence_id="ev-form-incident-date",
            source_type="form",
            source_ref="claim#/incident/date",
            claim=f"The declared incident date is {inc.date.isoformat()}.",
            confidence=1.0,
            attributes={"incident_date": inc.date.isoformat()},
        ),
        Evidence(
            evidence_id="ev-form-incident-type",
            source_type="form",
            source_ref="claim#/incident/type",
            claim=(f"The incident type '{inc.type}' was inferred from the description."
                   if inc.type_inferred else f"The declared incident type is '{inc.type}'."),
            confidence=0.75 if inc.type_inferred else 1.0,
            attributes={"incident_type": inc.type, "inferred": inc.type_inferred},
        ),
        Evidence(
            evidence_id="ev-form-description",
            source_type="form",
            source_ref="claim#/incident/description",
            claim=(f"The declaration describes: \"{inc.description}\" "
                   f"(declared zone: {zone_label(zone)}, declared severity: {severity})."),
            confidence=0.9,
            attributes={"description": inc.description, "zone": zone, "declared_severity": severity},
        ),
        Evidence(
            evidence_id="ev-form-declared-amount",
            source_type="form",
            source_ref="claim#/estimated_amount_eur",
            claim=f"The policyholder declares an amount of {claim.estimated_amount_eur:.0f} EUR.",
            confidence=1.0,
            attributes={"declared_amount_eur": claim.estimated_amount_eur},
        ),
        Evidence(
            evidence_id="ev-form-attachments",
            source_type="form",
            source_ref="claim#/attachments",
            claim=f"The claim lists {len(claim.attachments)} attachment(s).",
            confidence=1.0,
            attributes={"attachment_count": len(claim.attachments), "attachments": claim.attachments},
        ),
    ]
    if claim.declared_at:
        ev.append(Evidence(
            evidence_id="ev-form-declared-at",
            source_type="form",
            source_ref="claim#/declared_at",
            claim=f"The claim was declared on {claim.declared_at.isoformat()}.",
            confidence=1.0,
            attributes={"declared_at": claim.declared_at.isoformat()},
        ))
    return ev
