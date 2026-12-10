"""Pydantic models for claims, policies, evidence and decisions."""
from __future__ import annotations

from datetime import date
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field, field_validator

ErrorState = Literal[
    "invalid_input",
    "low_quality",
    "extraction_failed",
    "citation_invalid",
    "needs_human_review",
]

Decision = Literal["covered", "not_covered", "undetermined"]
Route = Literal["automatic", "human_review", "fraud_review"]


class Incident(BaseModel):
    """Incident described in the claim form (date, type, description, location)."""
    date: date
    type: str = ""
    type_inferred: bool = False
    description: str = ""
    location: Optional[str] = None


class Claim(BaseModel):
    """Normalised claim. Accepts the synthetic-dataset format."""

    claim_id: str = Field(min_length=1)
    policy_id: str = Field(min_length=1)
    incident: Incident
    estimated_amount_eur: float = Field(ge=0)
    attachments: list[str] = Field(default_factory=list)
    reported_by: Optional[str] = None
    declared_at: Optional[date] = None

    @field_validator("incident", mode="before")
    @classmethod
    def _incident_required(cls, v: Any) -> Any:
        """Reject a claim whose incident block is missing or empty."""
        if not v:
            raise ValueError("incident block is missing")
        return v


class Policy(BaseModel):
    """Insurance policy: effective dates (optional), guarantees covered and deductible."""
    policy_id: str
    product: str
    effective_from: Optional[date] = None
    effective_to: Optional[date] = None
    coverage: list[str]
    deductible_eur: float = Field(ge=0)


class Evidence(BaseModel):
    """One verified finding: id (ev-...), source type, source reference, statement, confidence, attributes."""
    evidence_id: str = Field(pattern=r"^ev-[a-z0-9-]+$")
    source_type: Literal["form", "image", "pdf", "audio", "contract"]
    source_ref: str
    claim: str
    confidence: float = Field(ge=0, le=1)
    attributes: dict[str, Any] = Field(default_factory=dict)


class AgentError(BaseModel):
    """Explicit error raised by an agent: agent name, error state, detail and source file."""
    agent: str
    state: ErrorState
    detail: str
    source_ref: Optional[str] = None


class DecisionRecord(BaseModel):
    """Final output of the arbiter: decision, route, fraud score, citations, reasoning and explanation."""
    claim_id: str
    decision: Decision
    route: Route
    fraud_score: float
    fraud_risk: Literal["low", "medium", "high", "unknown"]
    fraud_signals: list[str]
    eligible_amount_eur: Optional[float]
    citations: list[str]
    confidence: float
    needs_human_review: bool
    error_states: list[str]
    explanation: str
    reasoning: list[dict[str, Any]] = Field(default_factory=list)
    ml_fraud_probability: Optional[float] = None
    ml_top_factors: list[dict[str, Any]] = Field(default_factory=list)
