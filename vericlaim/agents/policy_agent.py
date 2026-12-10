"""Policy agent: copies the policy terms that matter into the EvidenceStore.

The arbiter is blind to raw files, so policy terms must reach it as evidence.
"""
from __future__ import annotations

from ..schemas import Evidence, Policy


def run(policy: Policy) -> list[Evidence]:
    """Write the policy period, coverage and deductible as evidence (ids ev-policy-*),
    so that the arbiter never needs the policy file."""
    ref = f"policies.json#{policy.policy_id}"
    known = policy.effective_from is not None and policy.effective_to is not None
    return [
        Evidence(
            evidence_id="ev-policy-period",
            source_type="contract",
            source_ref=ref + "/effective",
            claim=(f"Policy {policy.policy_id} is effective from {policy.effective_from.isoformat()} "
                   f"to {policy.effective_to.isoformat()}." if known else
                   f"The effective dates of policy {policy.policy_id} are not provided."),
            confidence=1.0 if known else 0.3,
            attributes={"policy_id": policy.policy_id,
                        "effective_from": policy.effective_from.isoformat() if known else None,
                        "effective_to": policy.effective_to.isoformat() if known else None},
        ),
        Evidence(
            evidence_id="ev-policy-coverage",
            source_type="contract",
            source_ref=ref + "/coverage",
            claim=f"Policy {policy.policy_id} ({policy.product}) covers: {', '.join(policy.coverage)}.",
            confidence=1.0,
            attributes={"product": policy.product, "coverage": list(policy.coverage)},
        ),
        Evidence(
            evidence_id="ev-policy-deductible",
            source_type="contract",
            source_ref=ref + "/deductible_eur",
            claim=f"The policy deductible is {policy.deductible_eur:.0f} EUR.",
            confidence=1.0,
            attributes={"deductible_eur": policy.deductible_eur},
        ),
    ]
