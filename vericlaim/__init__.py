"""VeriClaim: explainable and traceable triage of automobile insurance claims.

Modules:
    config          paths, thresholds and fraud signal weights
    schemas         Pydantic models (claim, policy, evidence, decision)
    intake          validation of the incoming claim and its attachments
    text_utils      damage zone, severity and text helpers
    agents/         specialist agents (form, policy, image, document)
    evidence_store  typed EvidenceStore validated by the official schema
    contract_rag    clause chunking and BM25 clause retrieval
    consistency     cross-checks between inputs and fraud signals
    arbiter         blind arbiter and citation validator
    pipeline        deterministic orchestrator
    letter          draft letter to the policyholder
"""
