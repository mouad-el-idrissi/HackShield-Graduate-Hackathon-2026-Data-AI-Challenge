"""EvidenceStore: the typed boundary between specialists and the arbiter."""
from __future__ import annotations

import json
from functools import lru_cache
from typing import Any

import jsonschema

from . import config
from .schemas import AgentError, Evidence


@lru_cache(maxsize=1)
def _schema() -> dict:
    return json.loads(config.EVIDENCE_SCHEMA_PATH.read_text(encoding="utf-8"))


class EvidenceStore:
    def __init__(self, claim_id: str):
        self.claim_id = claim_id
        self._evidences: dict[str, Evidence] = {}
        self.errors: list[AgentError] = []
        self.rejected: list[dict[str, Any]] = []
        self.fraud: dict[str, Any] = {"score": 0.0, "signals": []}
        self.consistency: dict[str, Any] = {"status": "consistent", "issues": []}

    def add(self, evidence: Evidence) -> None:
        eid = evidence.evidence_id
        n = 2
        while eid in self._evidences:  # keep ids unique
            eid = f"{evidence.evidence_id}-{n}"
            n += 1
        self._evidences[eid] = evidence.model_copy(update={"evidence_id": eid})

    def extend(self, evidences: list[Evidence]) -> None:
        for e in evidences:
            self.add(e)

    def get(self, eid: str) -> Evidence | None:
        return self._evidences.get(eid)

    @property
    def evidences(self) -> list[Evidence]:
        return list(self._evidences.values())

    def to_dict(self) -> dict[str, Any]:
        return {
            "claim_id": self.claim_id,
            "domain": "auto",
            "evidences": [e.model_dump(mode="json") for e in self._evidences.values()],
            "fraud": self.fraud,
            "consistency": self.consistency,
            # extensions (allowed by the schema): processing errors and rejected outputs
            "processing_errors": [e.model_dump() for e in self.errors],
            "rejected_outputs": self.rejected,
        }


def validate_store(store_dict: dict[str, Any]) -> list[str]:
    """Validate against the official JSON schema. Returns a list of error messages."""
    validator = jsonschema.Draft202012Validator(_schema())
    return [f"{'/'.join(map(str, e.path)) or 'root'}: {e.message}"
            for e in validator.iter_errors(store_dict)]
