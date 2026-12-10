"""Deterministic orchestrator.

The order of steps, retries and error states are fixed in code. Specialists run in
parallel; each failure becomes an explicit error state and the graph always runs to
the end. The arbiter receives a JSON round-trip of the EvidenceStore only.
"""
from __future__ import annotations

import json
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Callable, Optional

from . import arbiter, contract_rag, letter, ml_fraud
from .agents import document_agent, form_agent, image_agent, policy_agent
from .consistency import audit, fraud_score
from .evidence_store import EvidenceStore, validate_store
from .intake import load_policies, run_intake
from .schemas import AgentError, DecisionRecord


def _timed(timings: dict, name: str, fn: Callable, *args):
    """Call fn(*args) and store its duration in milliseconds under `name`."""
    t0 = time.perf_counter()
    try:
        return fn(*args)
    finally:
        timings[name] = round((time.perf_counter() - t0) * 1000, 2)


def _run_specialist(fn: Callable, path: Path, ref: str, agent: str, retries: int = 1):
    """Run one specialist with a retry on unexpected exceptions."""
    last = None
    for _ in range(retries + 1):
        try:
            return fn(path, ref)
        except Exception as exc:  # pragma: no cover - specialists already catch their errors
            last = exc
    return [], [AgentError(agent=agent, state="extraction_failed", source_ref=ref,
                           detail=f"Agent crashed after retry: {type(last).__name__}")]


def process_claim(raw: dict[str, Any], base_dir: Path, policies: Optional[dict] = None,
                  arbiter_fn: Callable[[dict], DecisionRecord] = arbiter.decide) -> dict[str, Any]:
    """Process one claim end to end and return decision, EvidenceStore, letter, trace and timings.

    Steps: intake, form and policy agents, image and document agents in parallel,
    clause retrieval, consistency and fraud, schema check, blind arbiter on a JSON copy,
    citation check (reject, record, regenerate, human review) and draft letter."""
    t_start = time.perf_counter()
    timings: dict[str, float] = {}
    trace: list[str] = []
    policies = policies if policies is not None else load_policies()

    intake = _timed(timings, "intake", run_intake, raw, Path(base_dir), policies)
    claim_id = (intake.claim.claim_id if intake.claim else str(raw.get("claim_id") or "UNKNOWN"))
    store = EvidenceStore(claim_id)
    store.errors.extend(intake.errors)
    trace.append(f"intake: valid={intake.valid}, attachments={len(intake.attachments)}, "
                 f"errors={[e.state for e in intake.errors]}")

    if intake.valid:
        store.extend(_timed(timings, "form_agent", form_agent.run, intake.claim))
        if intake.policy:
            store.extend(policy_agent.run(intake.policy))

        jobs = []
        t0 = time.perf_counter()
        with ThreadPoolExecutor(max_workers=4) as pool:
            for att in intake.attachments:
                if not att.exists:
                    continue
                if att.modality == "image":
                    jobs.append(("image_agent", att, pool.submit(_run_specialist, image_agent.run,
                                                                 att.path, att.ref, "image_agent")))
                else:
                    jobs.append(("document_agent", att, pool.submit(_run_specialist, document_agent.run,
                                                                    att.path, att.ref, "document_agent")))
            for agent, att, fut in jobs:
                evs, errs = fut.result()
                store.extend(evs)
                store.errors.extend(errs)
                trace.append(f"{agent}: {att.ref} -> {len(evs)} evidence(s), "
                             f"errors={[e.state for e in errs]}")
        timings["specialists_parallel"] = round((time.perf_counter() - t0) * 1000, 2)

        by_id = {e.evidence_id: e for e in store.evidences}
        store.extend(_timed(timings, "contract_rag", contract_rag.retrieve, by_id))

        audit_res = _timed(timings, "consistency_fraud", audit, store.evidences)
        store.consistency = {"status": audit_res["status"], "issues": audit_res["issues"]}
        store.fraud = {"score": fraud_score(audit_res["signals"]),
                       "signals": [s["explanation"] for s in audit_res["signals"]],
                       "signal_details": audit_res["signals"]}
        trace.append(f"fraud: score={store.fraud['score']} consistency={store.consistency['status']}")

        # advisory learned model: reads the evidence only, does not change the decision
        ml = _timed(timings, "ml_fraud", ml_fraud.predict, ml_fraud.extract_features(
            store.evidences, [s["signal"] for s in audit_res["signals"]]))
        if ml:
            store.fraud["ml_model"] = ml
            trace.append(f"ml_fraud: probability={ml['probability']} (advisory)")

    store_dict = store.to_dict()
    schema_errors = validate_store(store_dict)
    if schema_errors:
        store.errors.append(AgentError(agent="evidence_store", state="extraction_failed",
                                       detail="EvidenceStore schema violation: " + "; ".join(schema_errors)))
        store_dict = store.to_dict()
    trace.append(f"evidence_store: {len(store_dict['evidences'])} evidences, schema_errors={len(schema_errors)}")

    # Blind arbiter: receives a JSON copy of the EvidenceStore only
    blind_input = json.loads(json.dumps(store_dict))
    decision = _timed(timings, "arbiter", arbiter_fn, blind_input)
    invalid = arbiter.validate_citations(decision.model_dump(), store_dict)
    if invalid:
        # reject the output, keep it observable, regenerate once with the reference arbiter
        store.rejected.append({"output": decision.model_dump(), "invalid_citations": invalid})
        store.errors.append(AgentError(agent="arbiter", state="citation_invalid",
                                       detail=f"Cited ids not in EvidenceStore: {invalid}"))
        trace.append(f"arbiter: output rejected, invalid citations {invalid}; regenerating")
        store_dict = store.to_dict()
        decision = arbiter.decide(json.loads(json.dumps(store_dict)))
        if arbiter.validate_citations(decision.model_dump(), store_dict):
            decision = decision.model_copy(update={
                "decision": "undetermined", "route": "human_review", "needs_human_review": True,
                "explanation": "Arbiter output rejected twice (invalid citations)."})
        states = sorted(set(decision.error_states) | {"citation_invalid", "needs_human_review"})
        decision = decision.model_copy(update={"error_states": states, "route": "human_review",
                                               "needs_human_review": True,
                                               "decision": "undetermined" if decision.decision == "covered"
                                               else decision.decision})
    trace.append(f"arbiter: decision={decision.decision} route={decision.route}")

    out_letter = _timed(timings, "letter", letter.draft_letter, decision)
    timings["total"] = round((time.perf_counter() - t_start) * 1000, 2)
    return {
        "decision": decision.model_dump(mode="json"),
        "evidence_store": store.to_dict(),
        "letter": out_letter,
        "trace": trace,
        "timings_ms": timings,
    }


def process_claim_file(path: Path) -> dict[str, Any]:
    """Load a claim JSON file and process it (attachments relative to the file)."""
    path = Path(path)
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raw = {"claim_id": path.stem, "_load_error": str(exc)}
    return process_claim(raw, path.parent)
