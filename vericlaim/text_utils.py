"""Shared vocabulary helpers: damage zones and severity (French and English)."""
from __future__ import annotations

import re
import unicodedata

SIDE_WORDS = {
    "left": ["gauche", "left"],
    "right": ["droite", "droit", "right"],
}
POSITION_WORDS = {
    "front": ["avant", "front"],
    "rear": ["arriere", "rear", "back"],
}
PART_WORDS = {
    "door": ["portiere", "porte", "door"],
    "wing": ["aile", "wing", "fender"],
    "bumper": ["pare-chocs", "pare-choc", "parechoc", "bumper"],
    "hood": ["capot", "hood", "bonnet"],
    "trunk": ["coffre", "trunk", "boot"],
    "glass": ["vitre", "pare-brise", "windshield", "windscreen", "glass"],
    "engine": ["moteur", "engine", "gearbox", "boite de vitesse", "transmission"],
}
BODYWORK_PARTS = {"door", "wing", "bumper", "hood", "trunk"}
MECHANICAL_PARTS = {"engine"}

HIGH_SEVERITY_WORDS = ["major", "majeur", "important", "severe", "grave", "totaled",
                       "total loss", "destroyed", "detruit", "heavy"]
LOW_SEVERITY_WORDS = ["low speed", "minor", "leger", "rayure", "scratch", "parking",
                      "stationnement", "small"]
NO_DAMAGE_WORDS = ["sans dommage", "intact", "intacte", "no damage", "aucun dommage",
                   "no visible damage"]


def normalise(text: str) -> str:
    """Lower-case the text and remove accents ('Arriere' and 'arrière' become 'arriere')."""
    text = unicodedata.normalize("NFKD", text or "")
    text = "".join(c for c in text if not unicodedata.combining(c))
    return text.lower()


def _has(text: str, word: str) -> bool:
    """True if `word` appears in `text` as a whole word."""
    return re.search(r"(?<![a-z])" + re.escape(word) + r"(?![a-z])", text) is not None


def extract_zone(text: str) -> dict:
    """Return {'side': str|None, 'position': str|None, 'parts': [..]} found in text."""
    t = normalise(text)
    side = next((k for k, ws in SIDE_WORDS.items() if any(_has(t, w) for w in ws)), None)
    positions = [k for k, ws in POSITION_WORDS.items() if any(_has(t, w) for w in ws)]
    parts = sorted(k for k, ws in PART_WORDS.items() if any(_has(t, w) for w in ws))
    position = positions[0] if len(positions) == 1 else None
    return {"side": side, "position": position, "parts": parts}


def zones_compatible(a: dict, b: dict) -> bool:
    """Two zones conflict only when both state a side or a position and they differ."""
    if a.get("side") and b.get("side") and a["side"] != b["side"]:
        return False
    if a.get("position") and b.get("position") and a["position"] != b["position"]:
        return False
    return True


def zone_label(z: dict) -> str:
    """Readable label of a zone, e.g. 'door front left'."""
    bits = [*z.get("parts", []), z.get("position") or "", z.get("side") or ""]
    label = " ".join(b for b in bits if b)
    return label or "unspecified"


def declared_severity(text: str) -> str:
    """Classify the declared damage as 'high', 'low' or 'medium' from its wording."""
    t = normalise(text)
    if any(w in t for w in HIGH_SEVERITY_WORDS):
        return "high"
    if any(w in t for w in LOW_SEVERITY_WORDS):
        return "low"
    return "medium"


def slug(text: str) -> str:
    """Turn a text (e.g. a file name) into an id fragment made of a-z, 0-9 and dashes."""
    s = re.sub(r"[^a-z0-9]+", "-", normalise(text)).strip("-")
    return s or "item"
