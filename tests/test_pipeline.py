"""Automated tests: the 4 official cases, perturbations, traceability and blind arbiter."""
import ast
import json
import shutil
from pathlib import Path

import pytest

from vericlaim import arbiter, config
from vericlaim.evidence_store import validate_store
from vericlaim.pipeline import process_claim
from vericlaim.schemas import DecisionRecord

CLAIMS = {c["claim_id"]: c for c in json.loads((config.SYNTHETIC_DIR / "claims.json").read_text())}
EXPECTED = {e["claim_id"]: e for e in json.loads((config.SYNTHETIC_DIR / "expected-results.json").read_text())}


def run(claim_id, base=config.SYNTHETIC_DIR, raw=None):
    """Process an official claim (or a modified copy `raw`) with attachments relative to `base`."""
    return process_claim(raw or CLAIMS[claim_id], base)


# ---------------------------------------------------------------- official cases
@pytest.mark.parametrize("claim_id", sorted(CLAIMS))
def test_official_case(claim_id):
    exp = EXPECTED[claim_id]
    d = run(claim_id)["decision"]
    assert d["decision"] == exp["coverage_decision"]
    assert d["route"] == exp["route"]
    for clause in exp["required_citations"]:
        assert clause in d["citations"], f"{clause} not cited"
    if exp["fraud_risk"] != "unknown":
        assert d["fraud_risk"] == exp["fraud_risk"]


def test_case_001_amount_after_deductible():
    d = run("CLM-SYN-001")["decision"]
    assert d["eligible_amount_eur"] == 1550
    assert d["needs_human_review"] is False


def test_case_003_no_accusation():
    d = run("CLM-SYN-003")["decision"]
    assert d["decision"] == "undetermined"
    assert "not proof of fraud" in d["explanation"]
    assert len(d["fraud_signals"]) >= 2


# ---------------------------------------------------------------- traceability
@pytest.mark.parametrize("claim_id", sorted(CLAIMS))
def test_all_citations_exist(claim_id):
    res = run(claim_id)
    assert arbiter.validate_citations(res["decision"], res["evidence_store"]) == []


@pytest.mark.parametrize("claim_id", sorted(CLAIMS))
def test_evidence_store_matches_official_schema(claim_id):
    assert validate_store(run(claim_id)["evidence_store"]) == []


def test_invented_citation_is_rejected():
    def lying_arbiter(store):
        """Arbiter that adds citations which do not exist."""
        d = arbiter.decide(store)
        return d.model_copy(update={"citations": d.citations + ["ev-invented-proof", "C-99"]})

    res = process_claim(CLAIMS["CLM-SYN-001"], config.SYNTHETIC_DIR, arbiter_fn=lying_arbiter)
    d = res["decision"]
    assert "citation_invalid" in d["error_states"]
    assert d["route"] == "human_review" and d["decision"] != "covered"
    rejected = res["evidence_store"]["rejected_outputs"]
    assert rejected and set(rejected[0]["invalid_citations"]) == {"ev-invented-proof", "C-99"}


def test_arbiter_is_blind_to_raw_files(tmp_path):
    """Build the EvidenceStore, delete every raw file, then run the arbiter: same decision."""
    base = tmp_path / "synthetic-dataset"
    shutil.copytree(config.SYNTHETIC_DIR, base)
    shutil.copytree(config.DATA_DIR / "sample-claim", tmp_path / "sample-claim")
    res = process_claim(CLAIMS["CLM-SYN-001"], base)
    shutil.rmtree(base)
    shutil.rmtree(tmp_path / "sample-claim")
    again = arbiter.decide(json.loads(json.dumps(res["evidence_store"])))
    assert again.decision == res["decision"]["decision"] == "covered"
    assert again.citations == res["decision"]["citations"]


def test_arbiter_source_has_no_file_access():
    tree = ast.parse(Path(arbiter.__file__).read_text())
    names = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)} | \
            {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)}
    assert not names & {"open", "read_text", "read_bytes", "Path", "listdir"}


# ---------------------------------------------------------------- perturbations
def _copy_case(tmp_path):
    """Copy the sample-claim files to a temporary folder and return the claims folder to use."""
    shutil.copytree(config.DATA_DIR / "sample-claim", tmp_path / "sample-claim")
    (tmp_path / "synthetic-dataset").mkdir()
    return tmp_path / "synthetic-dataset"


def test_missing_attachment_file(tmp_path):
    base = _copy_case(tmp_path)
    (tmp_path / "sample-claim" / "repair-estimate.txt").unlink()
    d = run("CLM-SYN-001", base)["decision"]
    assert d["route"] == "human_review" and d["decision"] == "undetermined"
    assert "extraction_failed" in d["error_states"] and "C-03" in d["citations"]


def test_unreadable_document(tmp_path):
    base = _copy_case(tmp_path)
    (tmp_path / "sample-claim" / "repair-estimate.txt").write_bytes(bytes(range(256)) * 3)
    d = run("CLM-SYN-001", base)["decision"]
    assert d["route"] == "human_review"
    assert "low_quality" in d["error_states"]


def test_corrupted_image(tmp_path):
    base = _copy_case(tmp_path)
    (tmp_path / "sample-claim" / "damage-left-side.svg").write_text("<svg><broken")
    d = run("CLM-SYN-001", base)["decision"]
    assert d["route"] == "human_review" and "low_quality" in d["error_states"]


def test_changed_date_before_estimate_goes_to_fraud_review():
    raw = json.loads(json.dumps(CLAIMS["CLM-SYN-001"]))
    raw["incident"]["date"] = "2026-11-25"   # estimate dated 2026-11-18 is now earlier
    d = run(None, raw=raw)["decision"]
    assert d["route"] == "fraud_review" and "C-04" in d["citations"]


def test_date_outside_policy_not_covered():
    raw = json.loads(json.dumps(CLAIMS["CLM-SYN-003"]))
    raw["incident"]["date"] = "2026-03-01"   # policy 003 starts on 2026-06-01
    raw["attachments"] = []
    d = run(None, raw=raw)["decision"]
    assert d["decision"] == "not_covered" and "C-01" in d["citations"]


def test_invalid_input_is_explicit():
    raw = json.loads(json.dumps(CLAIMS["CLM-SYN-001"]))
    del raw["incident"]["date"]
    res = run(None, raw=raw)
    assert "invalid_input" in res["decision"]["error_states"]
    assert res["decision"]["route"] == "human_review"


def test_unknown_policy_goes_to_human():
    raw = json.loads(json.dumps(CLAIMS["CLM-SYN-001"]))
    raw["policy_id"] = "POL-DOES-NOT-EXIST"
    d = run(None, raw=raw)["decision"]
    assert d["route"] == "human_review" and "invalid_input" in d["error_states"]


def test_unsupported_file_type(tmp_path):
    base = _copy_case(tmp_path)
    (tmp_path / "sample-claim" / "voice.exe").write_bytes(b"MZ")
    raw = json.loads(json.dumps(CLAIMS["CLM-SYN-001"]))
    raw["attachments"].append("../sample-claim/voice.exe")
    d = run(None, base, raw=raw)["decision"]
    assert "invalid_input" in d["error_states"] and d["route"] == "human_review"


def test_pdf_estimate_is_read(tmp_path):
    from reportlab.pdfgen import canvas
    base = _copy_case(tmp_path)
    pdf = tmp_path / "sample-claim" / "repair-estimate.pdf"
    c = canvas.Canvas(str(pdf))
    for i, line in enumerate((tmp_path / "sample-claim" / "repair-estimate.txt").read_text().splitlines()):
        c.drawString(60, 800 - 18 * i, line)
    c.save()
    raw = json.loads(json.dumps(CLAIMS["CLM-SYN-001"]))
    raw["attachments"] = ["../sample-claim/damage-left-side.svg", "../sample-claim/repair-estimate.pdf"]
    d = run(None, base, raw=raw)["decision"]
    assert d["decision"] == "covered" and d["eligible_amount_eur"] == 1550


def test_sample_demo_claim_runs():
    res = process_claim(json.loads((config.DATA_DIR / "sample-claim" / "claim.json").read_text()),
                        config.DATA_DIR / "sample-claim")
    assert res["decision"]["route"] == "human_review"   # policy dates are not provided in the demo claim
    assert validate_store(res["evidence_store"]) == []
    assert len(res["evidence_store"]["evidences"]) > 10


def test_decision_record_type():
    assert isinstance(arbiter.decide(run("CLM-SYN-004")["evidence_store"]), DecisionRecord)


# ---------------------------------------------------------------- advisory ML fraud model
def test_ml_model_is_trained_and_loads():
    from vericlaim import ml_fraud
    model = ml_fraud.load_model()
    assert model is not None and len(model["coef"]) == len(ml_fraud.FEATURES)
    assert model["validation_metrics"]["auc"] > 0.9


def test_ml_probability_ranks_suspicious_claim_higher():
    p_normal = run("CLM-SYN-001")["decision"]["ml_fraud_probability"]
    p_suspect = run("CLM-SYN-003")["decision"]["ml_fraud_probability"]
    assert 0 <= p_normal < 0.5 < p_suspect <= 1


def test_ml_is_advisory_and_does_not_change_decisions(monkeypatch):
    """Without the model, every official decision, route and citation stays the same."""
    from vericlaim import ml_fraud
    with_ml = {c: run(c)["decision"] for c in CLAIMS}
    monkeypatch.setattr(ml_fraud, "predict", lambda features, model=None: None)
    for c in CLAIMS:
        d = run(c)["decision"]
        assert d["ml_fraud_probability"] is None
        for k in ("decision", "route", "citations", "fraud_score", "eligible_amount_eur"):
            assert d[k] == with_ml[c][k]


def test_ml_reads_only_the_evidence():
    import ast as _ast
    from vericlaim import ml_fraud
    tree = _ast.parse(Path(ml_fraud.__file__).read_text())
    calls = {n.func.attr if isinstance(n.func, _ast.Attribute) else getattr(n.func, "id", "")
             for n in _ast.walk(tree) if isinstance(n, _ast.Call)}
    # the only file it may read is its own weights file
    assert "read_bytes" not in calls and "open" not in calls
