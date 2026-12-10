"""Intake: load a claim file, validate it and resolve its attachments.

Produces either a validated claim + resolved attachments, or explicit
`invalid_input` errors. Nothing here raises to the caller.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

from pydantic import ValidationError

from . import config
from .schemas import AgentError, Claim, Policy
from .text_utils import normalise

# Keyword-based zero-shot routing of the incident type when the form omits it
TYPE_KEYWORDS = [
    ("mechanical_failure", ["panne", "moteur", "engine", "mechanical", "breakdown", "boite de vitesse"]),
    ("theft", ["vol", "theft", "stolen", "vole"]),
    ("glass", ["bris de glace", "pare-brise", "windshield", "windscreen", "vitre"]),
    ("collision", ["choc", "collision", "impact", "accroch", "accident", "heurt", "manoeuvre"]),
]
COVERAGE_ALIASES = {"dommages collision": "collision_damage", "collision": "collision_damage",
                    "vol": "theft", "bris de glace": "glass", "responsabilite civile": "third_party_liability"}


def infer_incident_type(description: str) -> str:
    """Guess the incident type from the description with keywords; return 'unknown' if nothing matches."""
    t = normalise(description)
    for itype, words in TYPE_KEYWORDS:
        if any(w in t for w in words):
            return itype
    return "unknown"


@dataclass
class Attachment:
    """One attachment of the claim: path as written, resolved path, modality (image or pdf), existence."""
    ref: str            # path as written in the claim
    path: Path          # resolved path
    modality: str       # image | pdf
    exists: bool


@dataclass
class IntakeResult:
    """Result of the intake step: parsed claim, raw data, policy, attachments and errors."""
    claim: Optional[Claim]
    raw: dict[str, Any]
    policy: Optional[Policy]
    attachments: list[Attachment] = field(default_factory=list)
    errors: list[AgentError] = field(default_factory=list)

    @property
    def valid(self) -> bool:
        """True when the claim matched the schema (policy or attachment problems are handled later)."""
        return self.claim is not None


def load_policies(path: Path = config.POLICIES_PATH) -> dict[str, Policy]:
    """Read a policies JSON file and return the policies indexed by policy id."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return {p["policy_id"]: Policy(**p) for p in data}


def _normalise(raw: dict[str, Any]) -> dict[str, Any]:
    """Accept both the synthetic-dataset and the sample-claim layouts."""
    out = dict(raw)
    inc = dict(raw.get("incident") or {})
    if "estimated_amount_eur" not in out and "estimated_amount_eur" in inc:
        out["estimated_amount_eur"] = inc.pop("estimated_amount_eur")
    if "policy_id" not in out and isinstance(raw.get("policy"), dict):
        out["policy_id"] = raw["policy"].get("policy_id")
    atts = []
    for a in raw.get("attachments") or []:
        atts.append(a["path"] if isinstance(a, dict) else a)
    out["attachments"] = atts
    if raw.get("declared_at"):
        out["declared_at"] = str(raw["declared_at"])[:10]
    if inc and not inc.get("type"):
        inc["type"] = infer_incident_type(inc.get("description", ""))
        inc["type_inferred"] = True
    if inc:
        out["incident"] = inc
    return out


def _inline_policy(raw: dict[str, Any]) -> Optional[Policy]:
    """Build a policy from a policy block embedded in the claim (sample-claim layout)."""
    p = raw.get("policy")
    if not isinstance(p, dict) or not p.get("policy_id"):
        return None
    cov = p.get("coverage") or []
    cov = [cov] if isinstance(cov, str) else cov
    cov = [COVERAGE_ALIASES.get(normalise(c), c) for c in cov]
    return Policy(policy_id=p["policy_id"], product=p.get("product", "embedded"),
                  effective_from=p.get("effective_from"), effective_to=p.get("effective_to"),
                  coverage=cov, deductible_eur=p.get("deductible_eur", 0))


def run_intake(raw: dict[str, Any], base_dir: Path, policies: dict[str, Policy]) -> IntakeResult:
    """Validate the claim, find its policy and check every attachment.

    Never raises: problems are returned as invalid_input or extraction_failed errors."""
    errors: list[AgentError] = []
    try:
        claim = Claim(**_normalise(raw))
    except ValidationError as exc:
        fields = ", ".join(".".join(str(p) for p in e["loc"]) or "claim" for e in exc.errors())
        errors.append(AgentError(agent="intake", state="invalid_input",
                                 detail=f"Claim does not match the expected schema: {fields}"))
        return IntakeResult(claim=None, raw=raw, policy=None, errors=errors)

    policy = policies.get(claim.policy_id) or _inline_policy(raw)
    if policy is None:
        errors.append(AgentError(agent="intake", state="invalid_input",
                                 detail=f"Unknown policy {claim.policy_id}"))

    attachments: list[Attachment] = []
    for ref in claim.attachments:
        path = (base_dir / ref).resolve()
        modality = config.SUPPORTED_EXTENSIONS.get(path.suffix.lower())
        if modality is None:
            errors.append(AgentError(agent="intake", state="invalid_input", source_ref=ref,
                                     detail=f"Unsupported file type '{path.suffix}'"))
            continue
        exists = path.is_file()
        if not exists:
            errors.append(AgentError(agent="intake", state="extraction_failed", source_ref=ref,
                                     detail="Attachment referenced in the claim was not found"))
        attachments.append(Attachment(ref=ref, path=path, modality=modality, exists=exists))

    return IntakeResult(claim=claim, raw=raw, policy=policy, attachments=attachments, errors=errors)
