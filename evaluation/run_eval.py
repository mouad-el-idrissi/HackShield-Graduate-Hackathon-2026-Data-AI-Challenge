"""Evaluation bench: runs the pipeline on a labelled set and computes the metrics.

    python evaluation/run_eval.py --set data/generated/test --out results/eval-test
    python evaluation/run_eval.py --official --out results/eval-official
"""
from __future__ import annotations

import argparse
import json
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from vericlaim import config  # noqa: E402
from vericlaim.arbiter import validate_citations  # noqa: E402
from vericlaim.intake import load_policies  # noqa: E402
from vericlaim.pipeline import process_claim  # noqa: E402


def official_set():
    """Claims, labels, policies and folder of the 4 official synthetic cases."""
    claims = json.loads((config.SYNTHETIC_DIR / "claims.json").read_text(encoding="utf-8"))
    exp = json.loads((config.SYNTHETIC_DIR / "expected-results.json").read_text(encoding="utf-8"))
    labels = [{"claim_id": e["claim_id"], "scenario": "official", "decision": e["coverage_decision"],
               "route": e["route"], "fraud": e["fraud_risk"] == "high",
               "required_clauses": e["required_citations"], "eligible_amount_eur": None} for e in exp]
    labels[0]["eligible_amount_eur"] = 1550.0
    return claims, labels, load_policies(), config.SYNTHETIC_DIR


def generated_set(folder: Path):
    """Claims, labels, policies and folder of a generated set."""
    claims = json.loads((folder / "claims.json").read_text(encoding="utf-8"))
    labels = json.loads((folder / "labels.json").read_text(encoding="utf-8"))
    policies = load_policies(folder / "policies.json")
    return claims, labels, policies, folder


def pct(x: float) -> float:
    """Fraction to percentage rounded to one decimal."""
    return round(100 * x, 1)


def evaluate(claims, labels, policies, base_dir) -> tuple[dict, list[dict]]:
    """Run every claim and compare it with its label; return (metrics, per-claim rows)."""
    by_id = {l["claim_id"]: l for l in labels}
    rows = []
    for raw in claims:
        lab = by_id[raw["claim_id"]]
        res = process_claim(raw, base_dir, policies)
        d = res["decision"]
        store = res["evidence_store"]
        invalid = validate_citations(d, store)
        req = lab["required_clauses"]
        rows.append({
            "claim_id": raw["claim_id"], "scenario": lab["scenario"],
            "exp_decision": lab["decision"], "pred_decision": d["decision"],
            "exp_route": lab["route"], "pred_route": d["route"],
            "fraud_true": lab["fraud"], "fraud_pred": d["route"] == "fraud_review",
            "fraud_score": d["fraud_score"], "fraud_risk": d["fraud_risk"],
            "required_clauses": req, "citations": d["citations"],
            "clauses_ok": all(c in d["citations"] for c in req),
            "citations_valid": not invalid, "n_citations": len(d["citations"]),
            "exp_amount": lab.get("eligible_amount_eur"), "pred_amount": d["eligible_amount_eur"],
            "error_states": d["error_states"], "latency_ms": res["timings_ms"]["total"],
            "timings": res["timings_ms"], "explanation": d["explanation"],
            "agent_errors": [(e["agent"], e["state"]) for e in store["processing_errors"]],
            "schema_errors": sum(1 for e in store["processing_errors"] if e["agent"] == "evidence_store"),
            "estimate_amount_truth": lab.get("estimate_amount_eur"),
            "estimate_amount_pred": next((e["attributes"]["amount_eur"] for e in store["evidences"]
                                          if e["source_type"] == "pdf" and e["evidence_id"].endswith("-amount")), None),
            "attachment_format": lab.get("attachment_format"),
            "ml_probability": d.get("ml_fraud_probability"),
        })
    return metrics(rows), rows


def auc(labels: list[bool], scores: list[float]) -> float | None:
    """Area under the ROC curve (probability that a fraud scores higher than a non-fraud)."""
    pos = [s for l, s in zip(labels, scores) if l]
    neg = [s for l, s in zip(labels, scores) if not l]
    if not pos or not neg:
        return None
    wins = sum((p > n) + 0.5 * (p == n) for p in pos for n in neg)
    return round(wins / (len(pos) * len(neg)), 3)


def fraud_table(truth: list[bool], pred: list[bool]) -> dict:
    """Confusion counts, precision, recall and F1 of a fraud prediction."""
    tp = sum(t and p for t, p in zip(truth, pred))
    fp = sum(p and not t for t, p in zip(truth, pred))
    fn = sum(t and not p for t, p in zip(truth, pred))
    prec = tp / (tp + fp) if tp + fp else 0.0
    rec = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * prec * rec / (prec + rec) if prec + rec else 0.0
    return {"tp": tp, "fp": fp, "fn": fn, "tn": len(truth) - tp - fp - fn,
            "precision_pct": pct(prec), "recall_pct": pct(rec), "f1_pct": pct(f1)}


def ml_comparison(rows: list[dict]) -> dict:
    """Compare the rule-based fraud score with the advisory ML probability (claims with evidence)."""
    scored = [r for r in rows if r.get("ml_probability") is not None]
    if not scored:
        return {}
    truth = [r["fraud_true"] for r in scored]
    return {
        "claims_scored": len(scored),
        "rules": {"auc": auc(truth, [r["fraud_score"] for r in scored]),
                  **fraud_table(truth, [r["fraud_score"] >= 0.5 for r in scored])},
        "ml_logistic_regression": {"auc": auc(truth, [r["ml_probability"] for r in scored]),
                                   **fraud_table(truth, [r["ml_probability"] >= 0.5 for r in scored])},
        "note": "threshold 0.5 for both; the ML model is advisory and does not change routing",
    }


def metrics(rows: list[dict]) -> dict:
    """Compute accuracy, routing, review rates, citations, fraud, extraction, latency and errors."""
    n = len(rows)
    dec_ok = [r["exp_decision"] == r["pred_decision"] for r in rows]
    route_ok = [r["exp_route"] == r["pred_route"] for r in rows]
    both_ok = [a and b for a, b in zip(dec_ok, route_ok)]
    routes = ["automatic", "human_review", "fraud_review"]
    route_cm = {e: {p: sum(1 for r in rows if r["exp_route"] == e and r["pred_route"] == p) for p in routes}
                for e in routes}
    per_route = {}
    for rt in routes:
        tp = route_cm[rt][rt]
        pred = sum(route_cm[e][rt] for e in routes)
        actual = sum(route_cm[rt].values())
        per_route[rt] = {"precision": pct(tp / pred) if pred else None,
                         "recall": pct(tp / actual) if actual else None, "support": actual}
    tp = sum(1 for r in rows if r["fraud_true"] and r["fraud_pred"])
    fp = sum(1 for r in rows if not r["fraud_true"] and r["fraud_pred"])
    fn = sum(1 for r in rows if r["fraud_true"] and not r["fraud_pred"])
    tn = n - tp - fp - fn
    prec = tp / (tp + fp) if tp + fp else 0.0
    rec = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * prec * rec / (prec + rec) if prec + rec else 0.0
    decided = [r for r in rows if r["pred_decision"] in ("covered", "not_covered")]
    amt_rows = [r for r in rows if r["exp_amount"] is not None and r["pred_decision"] == "covered"]
    ext_rows = [r for r in rows if r["estimate_amount_truth"] is not None]
    lat = sorted(r["latency_ms"] for r in rows)
    agent_fail = Counter(a for r in rows for a, _ in r["agent_errors"])
    state_count = Counter(s for r in rows for _, s in r["agent_errors"])
    scen = defaultdict(lambda: [0, 0])
    for r, ok in zip(rows, both_ok):
        scen[r["scenario"]][0] += ok
        scen[r["scenario"]][1] += 1
    hist = Counter(min(int(r["fraud_score"] * 10), 9) / 10 for r in rows)
    return {
        "n_claims": n,
        "decision_accuracy_pct": pct(sum(dec_ok) / n),
        "routing_accuracy_pct": pct(sum(route_ok) / n),
        "decision_and_route_accuracy_pct": pct(sum(both_ok) / n),
        "routing_per_class": per_route,
        "routing_confusion_matrix": route_cm,
        "automatic_rate_pct": pct(sum(r["pred_route"] == "automatic" for r in rows) / n),
        "human_review_rate_pct": pct(sum(r["pred_route"] == "human_review" for r in rows) / n),
        "fraud_review_rate_pct": pct(sum(r["pred_route"] == "fraud_review" for r in rows) / n),
        "decisions_without_valid_citation_pct": pct(
            sum(1 for r in decided if not r["citations_valid"] or r["n_citations"] == 0) / max(len(decided), 1)),
        "citation_existence_rate_pct": pct(sum(r["citations_valid"] for r in rows) / n),
        "required_clause_recall_pct": pct(sum(r["clauses_ok"] for r in rows) / n),
        "eligible_amount_exact_pct": pct(sum(abs((r["pred_amount"] or 0) - r["exp_amount"]) < 0.01
                                             for r in amt_rows) / max(len(amt_rows), 1)),
        "estimate_amount_extraction_exact_pct": pct(sum(r["estimate_amount_pred"] == r["estimate_amount_truth"]
                                                        for r in ext_rows) / max(len(ext_rows), 1)),
        "fraud": {"tp": tp, "fp": fp, "fn": fn, "tn": tn, "precision_pct": pct(prec), "recall_pct": pct(rec),
                  "f1_pct": pct(f1)},
        "fraud_score_histogram": {f"{k:.1f}-{k + 0.1:.1f}": v for k, v in sorted(hist.items())},
        "latency_ms": {"mean": round(statistics.mean(lat), 2), "p50": lat[len(lat) // 2],
                       "p95": lat[min(len(lat) - 1, int(0.95 * len(lat)))], "max": lat[-1]},
        "agent_error_counts": dict(agent_fail),
        "error_state_counts": dict(state_count),
        "schema_errors": sum(r["schema_errors"] for r in rows),
        "accuracy_per_scenario": {k: f"{v[0]}/{v[1]}" for k, v in scen.items()},
        "estimated_cost_eur_per_claim": 0.0,
        "fraud_rules_vs_ml": ml_comparison(rows),
    }


def write(out: Path, m: dict, rows: list[dict]) -> None:
    """Save metrics.json, predictions.json and errors.md in the output folder."""
    out.mkdir(parents=True, exist_ok=True)
    (out / "metrics.json").write_text(json.dumps(m, indent=2), encoding="utf-8")
    (out / "predictions.json").write_text(json.dumps(rows, indent=1, ensure_ascii=False), encoding="utf-8")
    errs = [r for r in rows if r["exp_decision"] != r["pred_decision"] or r["exp_route"] != r["pred_route"]]
    lines = ["| claim | scenario | expected | predicted | fraud score | explanation |", "|---|---|---|---|---|---|"]
    for r in errs:
        lines.append(f"| {r['claim_id']} | {r['scenario']} | {r['exp_decision']}/{r['exp_route']} | "
                     f"{r['pred_decision']}/{r['pred_route']} | {r['fraud_score']} | "
                     f"{r['explanation'][:140].replace('|', '/')} |")
    (out / "errors.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--set", help="folder of a generated set")
    ap.add_argument("--official", action="store_true", help="evaluate the 4 official synthetic cases")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    data = official_set() if a.official else generated_set(Path(a.set))
    m, rows = evaluate(*data)
    write(Path(a.out), m, rows)
    print(json.dumps({k: m[k] for k in ["n_claims", "decision_and_route_accuracy_pct", "human_review_rate_pct",
                                        "citation_existence_rate_pct", "required_clause_recall_pct", "fraud",
                                        "latency_ms", "accuracy_per_scenario", "fraud_rules_vs_ml"]}, indent=1))
