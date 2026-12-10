"""VeriClaim demo: claim processing, live perturbations, review queue and evaluation dashboard.

    streamlit run app/streamlit_app.py
"""
from __future__ import annotations

import json
import shutil
import sys
import tempfile
from pathlib import Path

import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from vericlaim import config  # noqa: E402
from vericlaim.intake import load_policies  # noqa: E402
from vericlaim.pipeline import process_claim  # noqa: E402

st.set_page_config(page_title="VeriClaim - M&Ms", layout="wide")

TEST_DIR = ROOT / "data" / "generated" / "test"


@st.cache_data
def official_claims():
    """The 4 official synthetic claims (cached)."""
    return json.loads((config.SYNTHETIC_DIR / "claims.json").read_text(encoding="utf-8"))


@st.cache_data
def generated_claims():
    """Claims and labels of the held-out test set (cached); empty if not generated."""
    if not (TEST_DIR / "claims.json").exists():
        return [], []
    return (json.loads((TEST_DIR / "claims.json").read_text(encoding="utf-8")),
            json.loads((TEST_DIR / "labels.json").read_text(encoding="utf-8")))


def apply_perturbation(raw: dict, base: Path, kind: str) -> tuple[dict, Path]:
    """Copy the claim files to a temp folder and apply a perturbation there."""
    if kind == "None":
        return raw, base
    raw = json.loads(json.dumps(raw))
    tmp = Path(tempfile.mkdtemp(prefix="vericlaim-"))
    new_atts = []
    for i, ref in enumerate(raw.get("attachments", [])):
        src = (base / ref).resolve()
        dst = tmp / f"{i}-{src.name}"
        if src.is_file():
            shutil.copy(src, dst)
        new_atts.append(dst.name)
    raw["attachments"] = new_atts
    docs = [a for a in new_atts if a.endswith((".txt", ".pdf"))]
    imgs = [a for a in new_atts if a.endswith((".svg", ".png", ".jpg", ".jpeg"))]
    if kind == "Remove the repair estimate" and docs:
        (tmp / docs[0]).unlink()
    elif kind == "Make the estimate unreadable" and docs:
        (tmp / docs[0]).write_bytes(bytes(range(256)) * 4)
    elif kind == "Corrupt the damage image" and imgs:
        (tmp / imgs[0]).write_text("<svg><broken")
    elif kind == "Move incident date 30 days later":
        from datetime import date, timedelta
        d = date.fromisoformat(raw["incident"]["date"]) + timedelta(days=30)
        raw["incident"]["date"] = d.isoformat()
    elif kind == "Inflate declared amount x4":
        raw["estimated_amount_eur"] = raw.get("estimated_amount_eur", 0) * 4
    elif kind == "Remove the incident date":
        raw.get("incident", {}).pop("date", None)
    return raw, tmp


def show_result(res: dict) -> None:
    """Display decision, reasoning, citations, fraud signals, EvidenceStore, trace and letter."""
    d = res["decision"]
    colour = {"automatic": "green", "human_review": "orange", "fraud_review": "red"}[d["route"]]
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Decision", d["decision"])
    c2.markdown(f"**Route**  \n:{colour}[{d['route']}]")
    c3.metric("Fraud score", f"{d['fraud_score']:.2f}", d["fraud_risk"], delta_color="off")
    c4.metric("Eligible amount", "-" if d["eligible_amount_eur"] is None else f"{d['eligible_amount_eur']:.0f} EUR")
    st.info(d["explanation"])
    if d["error_states"]:
        st.warning("Error states: " + ", ".join(d["error_states"]))

    store = res["evidence_store"]
    ev = {e["evidence_id"]: e for e in store["evidences"]}
    clause_ev = {e["attributes"]["clause_id"]: e for e in store["evidences"] if "clause_id" in e.get("attributes", {})}

    st.subheader("Reasoning of the blind arbiter (every step cites evidence)")
    for i, stp in enumerate(d["reasoning"], 1):
        st.markdown(f"**{i}.** {stp['statement']}  \n<small>cites: {', '.join(stp['cites']) or '-'}</small>",
                    unsafe_allow_html=True)

    st.subheader("Citations")
    rows = []
    for c in d["citations"]:
        e = ev.get(c) or clause_ev.get(c)
        rows.append({"citation": c, "exists": e is not None, "source": e["source_type"] if e else "-",
                     "evidence": e["claim"] if e else "NOT FOUND", "confidence": e["confidence"] if e else None})
    st.dataframe(pd.DataFrame(rows), width="stretch", hide_index=True)

    ml = store["fraud"].get("ml_model")
    if ml:
        st.subheader("Learned fraud model (advisory, does not change the decision)")
        c1, c2 = st.columns([1, 3])
        c1.metric("ML fraud probability", f"{ml['probability']:.2f}")
        c2.dataframe(pd.DataFrame(ml["top_factors"]), width="stretch", hide_index=True)

    if store["fraud"].get("signal_details"):
        st.subheader("Fraud signals (a signal is not proof of fraud)")
        st.dataframe(pd.DataFrame([{"signal": s["signal"], "weight": s["weight"], "explanation": s["explanation"],
                                    "evidence": ", ".join(s["evidence_ids"])}
                                   for s in store["fraud"]["signal_details"]]),
                     width="stretch", hide_index=True)

    with st.expander(f"EvidenceStore ({len(store['evidences'])} evidences, consistency: "
                     f"{store['consistency']['status']})"):
        st.dataframe(pd.DataFrame([{"evidence_id": e["evidence_id"], "source": e["source_type"],
                                    "ref": e["source_ref"], "claim": e["claim"], "confidence": e["confidence"]}
                                   for e in store["evidences"]]), width="stretch", hide_index=True)
        if store["consistency"]["issues"]:
            st.write("Consistency issues:", store["consistency"]["issues"])
        if store["processing_errors"]:
            st.write("Processing errors:", store["processing_errors"])
        st.download_button("Download EvidenceStore JSON", json.dumps(store, indent=2),
                           file_name=f"{d['claim_id']}-evidence-store.json")
    with st.expander("Trace and timings"):
        st.code("\n".join(res["trace"]))
        st.json(res["timings_ms"])
    with st.expander("Draft letter"):
        st.text(res["letter"]["text"])
    st.download_button("Download decision JSON", json.dumps(d, indent=2), file_name=f"{d['claim_id']}-decision.json")


tab_claim, tab_queue, tab_eval = st.tabs(["Process a claim", "Human review queue", "Evaluation dashboard"])

with tab_claim:
    st.title("VeriClaim - automobile claim triage")
    st.caption("Team M&Ms - HackShield Graduate Hackathon E2. All data is synthetic.")
    source = st.radio("Claim source", ["Official synthetic cases", "Generated test set", "Upload a claim"],
                      horizontal=True)
    raw, base, policies = None, None, None
    if source == "Official synthetic cases":
        claims = official_claims()
        cid = st.selectbox("Claim", [c["claim_id"] for c in claims])
        raw, base = next(c for c in claims if c["claim_id"] == cid), config.SYNTHETIC_DIR
        policies = load_policies()
    elif source == "Generated test set":
        claims, labels = generated_claims()
        if not claims:
            st.warning("Run `python evaluation/generate_cases.py` first.")
        else:
            lab = {l["claim_id"]: l for l in labels}
            cid = st.selectbox("Claim", [c["claim_id"] for c in claims],
                               format_func=lambda x: f"{x} ({lab[x]['scenario']})")
            raw, base = next(c for c in claims if c["claim_id"] == cid), TEST_DIR
            policies = load_policies(TEST_DIR / "policies.json")
            st.caption(f"Ground truth: {lab[cid]['decision']} / {lab[cid]['route']}")
    else:
        up = st.file_uploader("Claim JSON", type=["json"])
        files = st.file_uploader("Attachments (images, PDF, TXT)", accept_multiple_files=True)
        if up:
            tmp = Path(tempfile.mkdtemp(prefix="vericlaim-up-"))
            for f in files or []:
                (tmp / Path(f.name).name).write_bytes(f.getvalue())
            raw = json.loads(up.getvalue())
            raw["attachments"] = [Path(a["path"] if isinstance(a, dict) else a).name
                                  for a in raw.get("attachments", [])]
            base, policies = tmp, load_policies()

    pert = st.selectbox("Perturbation (live robustness test)",
                        ["None", "Remove the repair estimate", "Make the estimate unreadable",
                         "Corrupt the damage image", "Move incident date 30 days later",
                         "Inflate declared amount x4", "Remove the incident date"])
    if raw is not None:
        with st.expander("Incoming claim file"):
            st.json(raw)
        if st.button("Process claim", type="primary"):
            r, b = apply_perturbation(raw, base, pert)
            st.session_state["last"] = process_claim(r, b, policies)
        if "last" in st.session_state:
            show_result(st.session_state["last"])

REVIEW_FILE = ROOT / "reviews" / "review-decisions.json"
ACTIONS = {"approve": "Approved (claim accepted)", "decline": "Declined (claim rejected)",
           "documents": "Documents requested"}


def load_reviews() -> dict:
    """Reviewer decisions saved on disk (empty if none)."""
    try:
        return json.loads(REVIEW_FILE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def save_review(d: dict, action: str, note: str) -> None:
    """Save a reviewer decision (action, note, system route and reason) for a claim."""
    from datetime import datetime
    reviews = load_reviews()
    reviews[d["claim_id"]] = {"claim_id": d["claim_id"], "reviewer_action": ACTIONS[action],
                              "system_route": d["route"], "system_decision": d["decision"],
                              "fraud_score": d["fraud_score"], "reviewer_note": note,
                              "reason_from_system": d["explanation"],
                              "reviewed_at": datetime.now().strftime("%Y-%m-%d %H:%M")}
    REVIEW_FILE.parent.mkdir(parents=True, exist_ok=True)
    REVIEW_FILE.write_text(json.dumps(reviews, indent=2, ensure_ascii=False), encoding="utf-8")


with tab_queue:
    st.title("Human review queue")
    st.caption("Claims routed to a human by the pipeline. The reviewer sees the reasons and the evidence, "
               "then approves, declines or requests documents.")

    # ---- reviewer decisions (saved in reviews/review-decisions.json)
    reviews = load_reviews()
    st.subheader("Reviewer decisions")
    if not reviews:
        st.info("No decision yet. Load the queue below and use Approve / Decline / Request documents.")
    else:
        df = pd.DataFrame(list(reviews.values()))
        c = st.columns(3)
        c[0].metric("Approved", int((df["reviewer_action"] == ACTIONS["approve"]).sum()))
        c[1].metric("Declined (rejected)", int((df["reviewer_action"] == ACTIONS["decline"]).sum()))
        c[2].metric("Documents requested", int((df["reviewer_action"] == ACTIONS["documents"]).sum()))
        show = st.multiselect("Show", list(ACTIONS.values()), default=list(ACTIONS.values()))
        st.dataframe(df[df["reviewer_action"].isin(show)][
            ["claim_id", "reviewer_action", "reviewer_note", "system_route", "fraud_score", "reviewed_at",
             "reason_from_system"]], width="stretch", hide_index=True)
        b1, b2 = st.columns(2)
        b1.download_button("Download reviewer decisions (JSON)", json.dumps(reviews, indent=2, ensure_ascii=False),
                           file_name="review-decisions.json")
        if b2.button("Clear all reviewer decisions"):
            REVIEW_FILE.unlink(missing_ok=True)
            st.rerun()

    st.divider()
    st.subheader("Queue")
    claims, labels = generated_claims()
    pool = [(c, config.SYNTHETIC_DIR, load_policies()) for c in official_claims()]
    if claims:
        tp = load_policies(TEST_DIR / "policies.json")
        pool += [(c, TEST_DIR, tp) for c in claims[:60]]
    if st.button("Load queue"):
        q = []
        for raw, b, p in pool:
            res = process_claim(raw, b, p)
            if res["decision"]["route"] != "automatic":
                q.append(res)
        st.session_state["queue"] = q
    only_open = st.checkbox("Hide claims already reviewed", value=False)
    for res in st.session_state.get("queue", []):
        d = res["decision"]
        key = d["claim_id"]
        done = reviews.get(key)
        if only_open and done:
            continue
        status = f" - REVIEWED: {done['reviewer_action']}" if done else ""
        with st.expander(f"{key} - {d['route']} - fraud {d['fraud_score']:.2f}{status}"):
            st.write(d["explanation"])
            st.write("Citations:", ", ".join(d["citations"]))
            note = st.text_input("Reviewer note (optional)", key=key + "n",
                                 placeholder="e.g. ask the garage for the original estimate")
            c1, c2, c3 = st.columns(3)
            clicked = None
            if c1.button("Approve", key=key + "a"):
                clicked = "approve"
            if c2.button("Decline", key=key + "d"):
                clicked = "decline"
            if c3.button("Request documents", key=key + "r"):
                clicked = "documents"
            if clicked:
                save_review(d, clicked, note)
                st.toast(f"{key}: {ACTIONS[clicked]}")
                st.rerun()
            if done:
                st.success(f"Reviewer decision: {done['reviewer_action']}"
                           + (f" - note: {done['reviewer_note']}" if done["reviewer_note"] else ""))

with tab_eval:
    st.title("Evaluation dashboard")
    choice = st.radio("Set", ["eval-test", "eval-official", "eval-dev"], horizontal=True,
                      help="eval-test is the held-out set (never used for tuning)")
    mpath = ROOT / "results" / choice / "metrics.json"
    if not mpath.exists():
        st.warning(f"Run `python evaluation/run_eval.py` to create {mpath}")
    else:
        m = json.loads(mpath.read_text())
        c = st.columns(5)
        c[0].metric("Claims", m["n_claims"])
        c[1].metric("Decision + route accuracy", f"{m['decision_and_route_accuracy_pct']}%")
        c[2].metric("Human review rate", f"{m['human_review_rate_pct']}%")
        c[3].metric("Valid citations", f"{m['citation_existence_rate_pct']}%")
        c[4].metric("Latency p95", f"{m['latency_ms']['p95']} ms")
        f = m["fraud"]
        c = st.columns(4)
        c[0].metric("Fraud precision", f"{f['precision_pct']}%")
        c[1].metric("Fraud recall", f"{f['recall_pct']}%")
        c[2].metric("Fraud F1", f"{f['f1_pct']}%")
        c[3].metric("Cost per claim", f"{m['estimated_cost_eur_per_claim']} EUR")
        cmp_ = m.get("fraud_rules_vs_ml")
        if cmp_:
            st.subheader("Fraud detection: rules vs learned model (logistic regression)")
            st.dataframe(pd.DataFrame([
                {"method": "Rules (decides)", **{k: cmp_["rules"][k] for k in
                 ("auc", "precision_pct", "recall_pct", "f1_pct", "tp", "fp", "fn")}},
                {"method": "Logistic regression (advisory)", **{k: cmp_["ml_logistic_regression"][k] for k in
                 ("auc", "precision_pct", "recall_pct", "f1_pct", "tp", "fp", "fn")}}]),
                width="stretch", hide_index=True)
            st.caption(f"{cmp_['claims_scored']} claims with evidence; threshold 0.5. " + cmp_["note"])
        st.subheader("Routing confusion matrix (rows = expected, columns = predicted)")
        st.dataframe(pd.DataFrame(m["routing_confusion_matrix"]).T, width="stretch")
        st.subheader("Fraud score distribution")
        st.bar_chart(pd.Series(m["fraud_score_histogram"], name="claims"))
        st.subheader("Accuracy per scenario")
        st.dataframe(pd.DataFrame([{"scenario": k, "correct": v} for k, v in m["accuracy_per_scenario"].items()]),
                     width="stretch", hide_index=True)
        err = ROOT / "results" / choice / "errors.md"
        if err.exists():
            st.subheader("Errors")
            st.markdown(err.read_text())
