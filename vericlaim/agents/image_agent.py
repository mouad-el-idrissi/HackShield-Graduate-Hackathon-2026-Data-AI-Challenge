"""Image agent: damage evidence from claim images.

* SVG (synthetic kit images): reads the accessible title/description and checks
  that a highlighted (red) damage region is actually drawn.
* Raster photos (PNG/JPG): quality gate (decodable, resolution, blur, exposure).
  Automatic damage localisation on real photos (e.g. a detector trained on VehiDE)
  is a documented extension point: see `analyse_raster`.
"""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from pathlib import Path

from .. import config
from ..schemas import AgentError, Evidence
from ..text_utils import HIGH_SEVERITY_WORDS, NO_DAMAGE_WORDS, extract_zone, normalise, slug, zone_label

RED_FILL_RE = re.compile(r'fill="#([0-9a-fA-F]{6})"')
DAMAGE_WORDS = ["dommage", "damage", "zone rouge", "red zone", "rayure", "scratch",
                "enfonce", "dent", "choc", "impact", "casse", "broken"]


def _has_red_region(svg_text: str) -> bool:
    """True if the SVG draws a red shape, i.e. a highlighted damaged area."""
    for hexcol in RED_FILL_RE.findall(svg_text):
        r, g, b = int(hexcol[0:2], 16), int(hexcol[2:4], 16), int(hexcol[4:6], 16)
        if r > 170 and g < 110 and b < 110:
            return True
    return False


def analyse_svg(path: Path, ref: str) -> tuple[list[Evidence], list[AgentError]]:
    """Read a synthetic SVG image: damaged zone and severity from its title and description,
    confirmed by the drawn red region. Returns (evidence list, error list)."""
    eid = f"ev-image-{slug(path.stem)}"
    raw = path.read_text(encoding="utf-8", errors="replace")
    try:
        root = ET.fromstring(raw)
    except ET.ParseError:
        return [], [AgentError(agent="image_agent", state="low_quality", source_ref=ref,
                               detail="Image file is corrupted (SVG cannot be parsed)")]
    ns = "{http://www.w3.org/2000/svg}"
    title = " ".join((e.text or "") for e in root.iter(ns + "title"))
    desc = " ".join((e.text or "") for e in root.iter(ns + "desc"))
    text = f"{title}. {desc}".strip(". ")
    if not text:
        return [], [AgentError(agent="image_agent", state="low_quality", source_ref=ref,
                               detail="Image carries no interpretable content")]

    t = normalise(text)
    red = _has_red_region(raw)
    if any(w in t for w in NO_DAMAGE_WORDS):
        damage, severity = False, "none"
    elif any(w in t for w in DAMAGE_WORDS) or red:
        damage = True
        severity = "severe" if any(w in t for w in HIGH_SEVERITY_WORDS) else "moderate"
    else:
        damage, severity = False, "unknown"

    zone = extract_zone(text)
    if damage:
        conf = 0.9 if red else 0.75
        statement = f"The image shows damage on: {zone_label(zone)} (severity: {severity})."
    elif severity == "none":
        conf = 0.85 if not red else 0.6
        statement = f"The image ({zone_label(zone)} view) shows no notable damage."
    else:
        conf = 0.4
        statement = "The image content could not be linked to a damage."
    return [Evidence(
        evidence_id=eid,
        source_type="image",
        source_ref=ref,
        claim=statement,
        confidence=conf,
        attributes={"zone": zone, "damage_visible": damage, "severity": severity,
                    "highlighted_region": red, "method": "svg-semantic"},
    )], []


def analyse_raster(path: Path, ref: str) -> tuple[list[Evidence], list[AgentError]]:
    """Quality gate for a PNG/JPG photo: decodability, resolution, blur and brightness.
    Returns (evidence list, error list); unusable photos give a low_quality error."""
    import cv2  # lazy import
    import numpy as np

    eid = f"ev-image-{slug(path.stem)}"
    data = np.frombuffer(path.read_bytes(), dtype=np.uint8)
    img = cv2.imdecode(data, cv2.IMREAD_GRAYSCALE) if data.size else None
    if img is None:
        return [], [AgentError(agent="image_agent", state="low_quality", source_ref=ref,
                               detail="Image cannot be decoded")]
    h, w = img.shape[:2]
    sharp = float(cv2.Laplacian(img, cv2.CV_64F).var())
    bright = float(img.mean())
    issues = []
    if min(h, w) < config.MIN_IMAGE_SIDE_PX:
        issues.append(f"resolution too low ({w}x{h})")
    if sharp < config.MIN_LAPLACIAN_VARIANCE:
        issues.append(f"image blurry (sharpness {sharp:.0f})")
    if bright < config.MIN_BRIGHTNESS:
        issues.append("image too dark")
    if bright > config.MAX_BRIGHTNESS:
        issues.append("image overexposed")
    attrs = {"width": w, "height": h, "sharpness": round(sharp, 1), "brightness": round(bright, 1),
             "method": "raster-quality-gate", "zone": {"side": None, "position": None, "parts": []}}
    if issues:
        attrs.update(damage_visible=None, severity="unknown")
        return ([Evidence(evidence_id=eid, source_type="image", source_ref=ref,
                          claim="The photo is not usable: " + ", ".join(issues) + ".",
                          confidence=0.3, attributes=attrs)],
                [AgentError(agent="image_agent", state="low_quality", source_ref=ref,
                            detail="; ".join(issues))])
    attrs.update(damage_visible=None, severity="unknown")
    return [Evidence(
        evidence_id=eid, source_type="image", source_ref=ref,
        claim="The photo is usable; automatic damage localisation is not enabled, a reviewer must confirm the damage.",
        confidence=0.4, attributes=attrs)], []


def run(path: Path, ref: str) -> tuple[list[Evidence], list[AgentError]]:
    """Analyse one image file (SVG or photo); any unexpected failure becomes extraction_failed."""
    try:
        if path.suffix.lower() == ".svg":
            return analyse_svg(path, ref)
        return analyse_raster(path, ref)
    except Exception as exc:
        return [], [AgentError(agent="image_agent", state="extraction_failed", source_ref=ref,
                               detail=f"Image analysis failed: {type(exc).__name__}")]
