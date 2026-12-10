"""Contract reasoner: section-aware clause parsing + BM25 retrieval.

Clauses are split on their headings (one chunk = one clause). Queries are built
from the EvidenceStore (incident type, missing evidence, contradictions...).
Retrieved clauses are written back into the EvidenceStore as `ev-contract-c-XX`
so the arbiter can cite them without reading the contract file.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from rank_bm25 import BM25Okapi

from . import config
from .schemas import Evidence
from .text_utils import normalise

CLAUSE_RE = re.compile(r"^##\s+Clause\s+(C-\d+)\s*-\s*(.+?)\s*$", re.MULTILINE)
STOPWORDS = {"the", "a", "an", "is", "are", "of", "and", "or", "to", "in", "on", "when", "by",
             "it", "its", "be", "for", "from", "with", "this", "that", "between", "not", "does",
             "itself", "available", "stated", "require", "requires"}


@dataclass(frozen=True)
class Clause:
    """One contract clause: id (C-0X), title and text."""
    clause_id: str
    title: str
    text: str


def tokenize(text: str) -> list[str]:
    """Normalise, remove stop words and lightly stem a text for BM25."""
    toks = re.findall(r"[a-z0-9_]+", normalise(text).replace("_", " "))
    out = []
    for t in toks:
        if t in STOPWORDS:
            continue
        # light stemming so "contradictions"/"contradiction", "covered"/"coverage" match
        for suf in ("ions", "ion", "ies", "es", "s", "ed", "age"):
            if len(t) > 5 and t.endswith(suf):
                t = t[: -len(suf)]
                break
        out.append(t)
    return out


def parse_clauses(path: Path = config.CONTRACT_PATH) -> list[Clause]:
    """Split the contract on its '## Clause C-0X - Title' headings: one chunk per clause."""
    text = Path(path).read_text(encoding="utf-8")
    heads = list(CLAUSE_RE.finditer(text))
    clauses = []
    for i, m in enumerate(heads):
        end = heads[i + 1].start() if i + 1 < len(heads) else len(text)
        body = text[m.end():end].strip()
        clauses.append(Clause(m.group(1), m.group(2), body))
    return clauses


class ClauseIndex:
    """BM25 index over the contract clauses."""
    def __init__(self, clauses: list[Clause]):
        """Build the BM25 index (the title is counted twice to weigh it more)."""
        self.clauses = clauses
        self.bm25 = BM25Okapi([tokenize(f"{c.title} {c.title} {c.text}") for c in clauses])

    def search(self, query: str, k: int = 1) -> list[tuple[Clause, float]]:
        """Return the k best clauses for a query with their BM25 score (only positive scores)."""
        scores = self.bm25.get_scores(tokenize(query))
        ranked = sorted(zip(self.clauses, scores), key=lambda x: -x[1])
        return [(c, float(s)) for c, s in ranked[:k] if s > 0]


@lru_cache(maxsize=1)
def default_index() -> ClauseIndex:
    """Index of the default synthetic contract, built once and cached."""
    return ClauseIndex(parse_clauses())


# Topic -> natural-language query. Each topic is asked when the evidence calls for it.
TOPIC_QUERIES = {
    "coverage": "{incident_type} damage covered policy effective dates",
    "exclusion": "{incident_type} without collision excluded coverage",
    "evidence": "missing evidence of the damage description human review",
    "fraud": "material contradictions date amount estimate fraud review",
    "deductible": "deductible subtracted from eligible repair amount accepted claim",
}


def build_queries(evidence_by_id: dict[str, Evidence]) -> dict[str, str]:
    """Build the five topic queries (coverage, exclusion, evidence, fraud, deductible)
    from the incident type found in the evidence."""
    inc = evidence_by_id.get("ev-form-incident-type")
    itype = (inc.attributes.get("incident_type") if inc else "") or ""
    itype = itype.replace("_", " ")
    return {topic: q.format(incident_type=itype) for topic, q in TOPIC_QUERIES.items()}


def retrieve(evidence_by_id: dict[str, Evidence], index: ClauseIndex | None = None) -> list[Evidence]:
    """Retrieve the best clause per topic and return them as contract evidence."""
    index = index or default_index()
    found: dict[str, tuple[Clause, float, list[str]]] = {}
    for topic, query in build_queries(evidence_by_id).items():
        hits = index.search(query, k=1)
        if not hits:
            continue
        clause, score = hits[0]
        prev = found.get(clause.clause_id)
        topics = (prev[2] if prev else []) + [topic]
        found[clause.clause_id] = (clause, max(score, prev[1] if prev else 0), topics)

    out = []
    max_score = max((s for _, s, _ in found.values()), default=1.0) or 1.0
    for cid, (clause, score, topics) in sorted(found.items()):
        out.append(Evidence(
            evidence_id=f"ev-contract-{cid.lower()}",
            source_type="contract",
            source_ref=f"auto-policy-synthetic.md#{cid}",
            claim=f"Clause {cid} ({clause.title}): {clause.text}",
            confidence=round(0.6 + 0.4 * score / max_score, 3),
            attributes={"clause_id": cid, "title": clause.title, "topics": topics,
                        "bm25_score": round(score, 3)},
        ))
    return out
