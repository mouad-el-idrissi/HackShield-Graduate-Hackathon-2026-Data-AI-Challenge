"""Synthetic perturbation generator.

Builds a labelled set of claims (with their own policies, images and estimates) from
scenario templates. Labels come from the scenario definition and the contract
clauses, not from the pipeline. Wording, formats (TXT/PDF, FR/EN, number and date
formats) and attachments vary randomly so the set cannot be memorised.

    python evaluation/generate_cases.py --seed 2026 --n-scale 1 --out data/generated/test
"""
from __future__ import annotations

import argparse
import json
import random
import shutil
from datetime import date, timedelta
from pathlib import Path

import cv2
import numpy as np

ZONES = [
    # (side, position, part, french, english)
    ("left", "front", "door", "portiere avant gauche", "front left door"),
    ("right", "front", "door", "portiere avant droite", "front right door"),
    ("left", "front", "wing", "aile avant gauche", "front left wing"),
    ("right", "rear", "wing", "aile arriere droite", "rear right wing"),
    (None, "rear", "bumper", "pare-chocs arriere", "rear bumper"),
    (None, "front", "bumper", "pare-chocs avant", "front bumper"),
    (None, "front", "hood", "capot", "hood"),
    (None, "rear", "trunk", "coffre", "trunk"),
]

GENERIC_COLLISION = [
    "Collision while parking.", "Accrochage lors d'une manoeuvre de stationnement.",
    "Collision with another vehicle at a roundabout.", "Choc avec un poteau en sortant du parking.",
    "Collision a faible vitesse dans un embouteillage.",
]
ZONED_COLLISION = [
    "Choc sur la {fr} lors d'une manoeuvre.", "Impact on the {en} at low speed.",
    "Accrochage avec un autre vehicule, {fr} endommagee.", "Collision damaged the {en}.",
]
MAJOR_COLLISION = [
    "Major damage after a collision on the {en}.", "Degats majeurs suite a un choc sur la {fr}.",
    "Severe impact, the {en} is heavily damaged.",
]
MECHANICAL = ["Engine failure without a collision.", "Panne moteur sur autoroute, aucun choc.",
              "Gearbox breakdown while driving.", "Panne de la boite de vitesse."]
THEFT = ["Vehicle stolen from the street overnight.", "Vol du vehicule devant le domicile."]


def _svg(path: Path, zone, damaged: bool, english: bool, rng: random.Random) -> None:
    """Draw a synthetic car SVG, damaged (red area on `zone`) or intact, in French or English."""
    side, pos, part, fr, en = zone
    if damaged:
        title = "Damage photo (synthetic)" if english else "Illustration synthetique d'un dommage"
        desc = (f"Car with a red damaged area on the {en}." if english
                else f"Vehicule avec une zone rouge sur la {fr}.")
        red = '<circle cx="{}" cy="{}" r="{}" fill="#d0312d" opacity="0.8"/>'.format(
            rng.randint(300, 900), rng.randint(280, 420), rng.randint(30, 70))
    else:
        title = "View without notable damage" if english else "Vue sans dommage notable"
        desc = f"The {en} is intact." if english else f"La {fr} est intacte."
        red = ""
    path.write_text(
        f'<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="700" viewBox="0 0 1200 700">\n'
        f'  <title>{title}</title>\n  <desc>{desc}</desc>\n'
        f'  <rect width="1200" height="700" fill="#eef2f5"/>\n'
        f'  <path d="M170 460 L260 300 Q290 250 370 245 L790 245 Q875 250 935 325 L1030 460 Z" '
        f'fill="#f7f8f9" stroke="#243746" stroke-width="12"/>\n  {red}\n</svg>\n', encoding="utf-8")


def _photo(path: Path, rng: random.Random, kind: str) -> None:
    """Draw a raster photo: sharp, blurry or dark (to test the quality gate)."""
    h, w = 480, 640
    img = np.full((h, w, 3), 200, np.uint8)
    for _ in range(60):
        c = tuple(int(x) for x in np.random.default_rng(rng.randint(0, 10**6)).integers(0, 255, 3))
        cv2.rectangle(img, (rng.randint(0, w), rng.randint(0, h)), (rng.randint(0, w), rng.randint(0, h)), c, -1)
        cv2.line(img, (rng.randint(0, w), rng.randint(0, h)), (rng.randint(0, w), rng.randint(0, h)), (0, 0, 0), 2)
    if kind == "blurry":
        img = cv2.GaussianBlur(img, (0, 0), 12)
    elif kind == "dark":
        img = (img * 0.08).astype(np.uint8)
    cv2.imwrite(str(path), img)


def _estimate_text(zone, amount: float, d: date, fmt: int, ref: str) -> str:
    """Text of a repair estimate in one of three layouts (French ISO, English, French decimals)."""
    _, _, _, fr, en = zone
    if fmt == 0:
        return (f"DOCUMENT SYNTHETIQUE - DEVIS DE REPARATION\nReference: {ref}\nVehicule: modele fictif\n"
                f"Zone: {fr}\nMontant total TTC: {amount:.0f} EUR\nDate du devis: {d.isoformat()}\n")
    if fmt == 1:
        return (f"REPAIR ESTIMATE (synthetic)\nRef: {ref}\nDamaged area: {en}\n"
                f"Labour: {amount * 0.4:,.2f} EUR\nTotal amount: {amount:,.2f} EUR\n"
                f"Quote date: {d.strftime('%d/%m/%Y')}\n")
    fr_amount = f"{amount:,.2f}".replace(",", " ").replace(".", ",")
    return (f"Devis de reparation n {ref}\nGarage fictif VeriClaim\nPieces : {fr}\n"
            f"Total TTC : {fr_amount} €\nDate : {d.strftime('%d/%m/%Y')}\n")


def _write_estimate(folder: Path, name: str, zone, amount, d, rng: random.Random, pdf: bool) -> str:
    """Write the estimate as a TXT file or a real PDF; return the file name."""
    text = _estimate_text(zone, amount, d, rng.randint(0, 2), f"DEV-{rng.randint(100, 999)}")
    if pdf:
        from reportlab.lib.pagesizes import A4
        from reportlab.pdfgen import canvas
        p = folder / f"{name}.pdf"
        c = canvas.Canvas(str(p), pagesize=A4)
        y = 800
        for line in text.splitlines():
            c.drawString(60, y, line.replace("€", "EUR"))
            y -= 18
        c.save()
        return p.name
    p = folder / f"{name}.txt"
    p.write_text(text, encoding="utf-8")
    return p.name


def _policy(pid: str, rng: random.Random, coverage=None, start=date(2026, 1, 1), end=date(2026, 12, 31)):
    """Random policy (product, coverage, deductible) with the given period."""
    return {"policy_id": pid, "product": rng.choice(["auto-basic", "auto-standard", "auto-premium"]),
            "effective_from": start.isoformat(), "effective_to": end.isoformat(),
            "coverage": coverage or rng.choice([["collision_damage"], ["collision_damage", "theft", "glass"],
                                                ["collision_damage", "glass"]]),
            "deductible_eur": rng.choice([0, 150, 300, 500, 750])}


SCENARIOS = {
    # name: (count, decision, route, fraud_truth, required_clauses)
    "clean_collision": (30, "covered", "automatic", False, ["C-01", "C-05"]),
    "missing_estimate": (8, "undetermined", "human_review", False, ["C-03"]),
    "missing_image": (6, "undetermined", "human_review", False, ["C-03"]),
    "no_attachments": (4, "undetermined", "human_review", False, ["C-03"]),
    "unreadable_estimate": (6, "undetermined", "human_review", False, ["C-03"]),
    "blurry_photo_only": (6, "undetermined", "human_review", False, ["C-03"]),
    "missing_file": (5, "undetermined", "human_review", False, ["C-03"]),
    "outside_period": (8, "not_covered", "automatic", False, ["C-01"]),
    "mechanical_exclusion": (8, "not_covered", "automatic", False, ["C-02"]),
    "theft_not_covered": (5, "not_covered", "automatic", False, []),
    "backdated_estimate": (8, "undetermined", "fraud_review", True, ["C-04"]),
    "inflated_amount": (8, "undetermined", "fraud_review", True, ["C-04"]),
    "zone_mismatch": (6, "undetermined", "fraud_review", True, ["C-04"]),
    "moderate_amount_gap": (5, "undetermined", "human_review", False, []),
    "severity_mismatch": (5, "undetermined", "human_review", False, []),
    "new_policy_clean": (5, "covered", "automatic", False, ["C-01", "C-05"]),
    "legit_weak_signals": (5, "covered", "automatic", False, ["C-01", "C-05"]),
    "staged_consistent": (5, "undetermined", "fraud_review", True, ["C-04"]),
    "invalid_input": (4, "undetermined", "human_review", False, []),
    "unknown_policy": (3, "undetermined", "human_review", False, []),
}


def generate(out: Path, seed: int, scale: float = 1.0) -> dict:
    """Generate the labelled set for every scenario into `out`; the same seed gives the same set."""
    rng = random.Random(seed)
    np.random.seed(seed)
    if out.exists():
        shutil.rmtree(out)
    files = out / "files"
    files.mkdir(parents=True)
    claims, policies, labels = [], [], []
    n = 0
    for scen, (count, decision, route, fraud, clauses) in SCENARIOS.items():
        for _ in range(max(1, round(count * scale))):
            n += 1
            cid = f"CLM-GEN-{seed % 1000:03d}-{n:03d}"
            pid = f"POL-GEN-{seed % 1000:03d}-{n:03d}"
            zone = rng.choice(ZONES)
            inc = date(2026, 1, 1) + timedelta(days=rng.randint(60, 300))
            pol = _policy(pid, rng)
            if "collision_damage" not in pol["coverage"]:
                pol["coverage"].append("collision_damage")
            itype = "collision"
            english = rng.random() < 0.5
            pdf = rng.random() < 0.35
            est_amount = float(rng.randint(5, 60) * 100 + rng.choice([0, 50]))
            declared = round(est_amount * rng.uniform(0.95, 1.25))
            est_date = inc + timedelta(days=rng.randint(0, 10))
            declared_at = inc + timedelta(days=rng.randint(0, 6))
            desc = rng.choice(GENERIC_COLLISION + [z.format(fr=zone[3], en=zone[4]) for z in ZONED_COLLISION])
            atts: list[str] = []
            img_ok, est_ok = True, True
            expected_amount = None

            if scen in ("missing_estimate",):
                est_ok = False
            if scen in ("missing_image",):
                img_ok = False
            if scen == "no_attachments":
                img_ok = est_ok = False
            if scen == "outside_period":
                if rng.random() < 0.5:
                    pol["effective_from"] = (inc + timedelta(days=rng.randint(5, 40))).isoformat()
                else:
                    pol["effective_to"] = (inc - timedelta(days=rng.randint(5, 40))).isoformat()
            if scen == "mechanical_exclusion":
                itype, desc = "mechanical_failure", rng.choice(MECHANICAL)
                img_ok = False
            if scen == "theft_not_covered":
                itype, desc = "theft", rng.choice(THEFT)
                pol["coverage"] = ["collision_damage", "glass"]
                img_ok = False
            if scen == "backdated_estimate":
                est_date = inc - timedelta(days=rng.randint(3, 30))
            if scen == "inflated_amount":
                declared = round(est_amount * rng.uniform(3.2, 6.0))
            if scen == "moderate_amount_gap":
                declared = round(est_amount * rng.uniform(1.6, 2.6))
            if scen == "severity_mismatch":
                est_amount = float(rng.randint(6, 25) * 100)
                declared = round(est_amount * rng.uniform(1.0, 1.2))
                desc = rng.choice(MAJOR_COLLISION).format(fr=zone[3], en=zone[4])
            if scen == "new_policy_clean":
                pol["effective_from"] = (inc - timedelta(days=rng.randint(2, 25))).isoformat()
            if scen == "legit_weak_signals":
                pol["effective_from"] = (inc - timedelta(days=rng.randint(2, 25))).isoformat()
                declared_at = inc + timedelta(days=rng.randint(35, 70))
                est_amount = float(rng.randint(85, 120) * 100)
                declared = round(est_amount * rng.uniform(1.0, 1.2))
                est_date = declared_at - timedelta(days=rng.randint(0, 5))

            folder = files / cid
            folder.mkdir()
            img_zone = zone
            if scen == "zone_mismatch":
                img_zone = rng.choice([z for z in ZONES if z[1] != zone[1] and z[0] is not None and zone[0] is not None
                                       and z[0] != zone[0]] or [z for z in ZONES if z[1] != zone[1]])
                desc = rng.choice(GENERIC_COLLISION)
            if img_ok and scen != "blurry_photo_only":
                if rng.random() < 0.3:  # an extra undamaged view
                    other = rng.choice([z for z in ZONES if z != img_zone])
                    _svg(folder / "view-other.svg", other, False, english, rng)
                    atts.append(f"files/{cid}/view-other.svg")
                _svg(folder / "damage.svg", img_zone, True, english, rng)
                atts.append(f"files/{cid}/damage.svg")
            if scen == "blurry_photo_only":
                _photo(folder / "photo.jpg", rng, rng.choice(["blurry", "dark"]))
                atts.append(f"files/{cid}/photo.jpg")
            if est_ok and scen not in ("theft_not_covered",):
                if scen == "mechanical_exclusion":
                    name = _write_estimate(folder, "estimate", ("", "", "engine", "moteur", "engine"),
                                           est_amount, est_date, rng, pdf)
                elif scen == "unreadable_estimate":
                    p = folder / ("estimate.pdf" if pdf else "estimate.txt")
                    p.write_bytes(bytes(rng.getrandbits(8) for _ in range(600)) if rng.random() < 0.6 else b"")
                    name = p.name
                else:
                    name = _write_estimate(folder, "estimate", zone, est_amount, est_date, rng, pdf)
                atts.append(f"files/{cid}/{name}")
            if scen == "missing_file":
                atts.append(f"files/{cid}/estimate-missing.pdf")

            if decision == "covered":
                expected_amount = max(0.0, est_amount - pol["deductible_eur"])
            claim = {"claim_id": cid, "policy_id": pid,
                     "incident": {"date": inc.isoformat(), "type": itype, "description": desc},
                     "estimated_amount_eur": declared, "attachments": atts, "reported_by": "policyholder",
                     "declared_at": declared_at.isoformat()}
            if scen == "invalid_input":
                broken = rng.choice(["no_date", "negative_amount", "no_policy"])
                if broken == "no_date":
                    del claim["incident"]["date"]
                elif broken == "negative_amount":
                    claim["estimated_amount_eur"] = -100
                else:
                    claim["policy_id"] = ""
            if scen != "unknown_policy":
                policies.append(pol)
            claims.append(claim)
            labels.append({"claim_id": cid, "scenario": scen, "decision": decision, "route": route,
                           "fraud": fraud, "required_clauses": clauses,
                           "eligible_amount_eur": expected_amount,
                           "estimate_amount_eur": est_amount if est_ok and scen not in (
                               "theft_not_covered", "invalid_input", "unreadable_estimate") else None,
                           "attachment_format": "pdf" if pdf else "txt"})

    (out / "claims.json").write_text(json.dumps(claims, indent=1), encoding="utf-8")
    (out / "policies.json").write_text(json.dumps(policies, indent=1), encoding="utf-8")
    (out / "labels.json").write_text(json.dumps(labels, indent=1), encoding="utf-8")
    return {"claims": len(claims), "out": str(out)}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, default=2026)
    ap.add_argument("--n-scale", type=float, default=1.0)
    ap.add_argument("--out", default="data/generated/test")
    a = ap.parse_args()
    print(generate(Path(a.out), a.seed, a.n_scale))
