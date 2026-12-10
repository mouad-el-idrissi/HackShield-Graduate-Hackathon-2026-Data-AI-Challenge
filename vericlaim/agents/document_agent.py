"""Document agent: reads repair estimates (TXT or PDF) and extracts key fields."""
from __future__ import annotations

import logging
import re
from datetime import date
from pathlib import Path
from typing import Optional

from ..schemas import AgentError, Evidence
from ..text_utils import BODYWORK_PARTS, MECHANICAL_PARTS, extract_zone, normalise, slug, zone_label

logging.getLogger("pypdf").setLevel(logging.ERROR)

AMOUNT_RE = re.compile(
    r"(?:montant|total|amount|prix|price)[^0-9\n]{0,40}?(\d[\d\s.,]*\d|\d)\s*(?:eur|euros?|€)",
    re.IGNORECASE)
ISO_DATE_RE = re.compile(r"(\d{4})-(\d{2})-(\d{2})")
FR_DATE_RE = re.compile(r"(\d{2})/(\d{2})/(\d{4})")
DATE_LINE_RE = re.compile(r"(?:date[^:\n]*|dated?)\s*:?\s*([0-9/\-]{8,10})", re.IGNORECASE)
ZONE_LINE_RE = re.compile(r"^(?:zone|damaged area|area|pieces?)\s*:\s*(.+)$", re.IGNORECASE | re.MULTILINE)
REF_RE = re.compile(r"^(?:reference|ref)\s*:\s*(\S+)", re.IGNORECASE | re.MULTILINE)


def read_text(path: Path) -> str:
    """Return the text of a PDF (pypdf) or of a text file."""
    if path.suffix.lower() == ".pdf":
        from pypdf import PdfReader  # imported lazily
        reader = PdfReader(str(path))
        return "\n".join((page.extract_text() or "") for page in reader.pages)
    return path.read_bytes().decode("utf-8", errors="replace")


def _parse_amount(raw: str) -> Optional[float]:
    """Parse an amount written as 1850, 1,850.00, 1.850,00 or 1 850,00; None if impossible."""
    s = raw.replace(" ", "").replace("\u202f", "").replace("\xa0", "")
    last_dot, last_comma = s.rfind("."), s.rfind(",")
    dec = "." if last_dot > last_comma else ","
    if max(last_dot, last_comma) >= 0 and len(s) - max(last_dot, last_comma) - 1 == 3 and s.count(dec) == 1 \
            and (("." in s) != ("," in s)):
        dec = None  # "1,850" or "1.850": thousands separator only
    if dec:
        other = "," if dec == "." else "."
        s = s.replace(other, "")
        s = s.replace(dec, ".")
    else:
        s = s.replace(",", "").replace(".", "")
    try:
        return float(s)
    except ValueError:
        return None


def _parse_date(raw: str) -> Optional[date]:
    """Parse a date written as YYYY-MM-DD or DD/MM/YYYY; None if impossible."""
    m = ISO_DATE_RE.search(raw)
    try:
        if m:
            return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        m = FR_DATE_RE.search(raw)
        if m:
            return date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
    except ValueError:
        return None
    return None


def _readable(text: str) -> bool:
    """False if the text is too short or mostly non-printable (corrupted or binary file)."""
    if len(text.strip()) < 20:
        return False
    printable = sum(1 for c in text if c.isprintable() or c in "\n\r\t")
    bad = text.count("�")
    return printable / max(len(text), 1) > 0.9 and bad / max(len(text), 1) < 0.05


def run(path: Path, ref: str) -> tuple[list[Evidence], list[AgentError]]:
    """Extract document type, total amount, date and damaged area from a repair estimate.

    Returns (evidence list, error list). Unreadable files give low_quality,
    fields that cannot be found give extraction_failed."""
    base = f"ev-pdf-{slug(path.stem)}"
    try:
        text = read_text(path)
    except Exception as exc:  # corrupted PDF etc.
        return [], [AgentError(agent="document_agent", state="extraction_failed", source_ref=ref,
                               detail=f"Could not read document: {type(exc).__name__}")]

    if not _readable(text):
        return [], [AgentError(agent="document_agent", state="low_quality", source_ref=ref,
                               detail="Document is empty or unreadable")]

    t = normalise(text)
    evidences: list[Evidence] = []
    errors: list[AgentError] = []

    is_estimate = any(w in t for w in ["devis", "estimate", "quote", "reparation", "repair"])
    ref_match = REF_RE.search(text)
    evidences.append(Evidence(
        evidence_id=f"{base}-doc-type",
        source_type="pdf",
        source_ref=f"{ref}#header",
        claim=("The document is a repair estimate" if is_estimate else "The document type is not recognised")
              + (f" (reference {ref_match.group(1)})." if ref_match else "."),
        confidence=0.95 if is_estimate else 0.5,
        attributes={"doc_type": "repair_estimate" if is_estimate else "unknown",
                    "reference": ref_match.group(1) if ref_match else None},
    ))

    amounts = [a for a in (_parse_amount(m.group(1)) for m in AMOUNT_RE.finditer(text)) if a is not None]
    if amounts:
        amount = max(amounts)  # total is the largest amount on an estimate
        evidences.append(Evidence(
            evidence_id=f"{base}-amount",
            source_type="pdf",
            source_ref=f"{ref}#amount",
            claim=f"The repair estimate total is {amount:.0f} EUR.",
            confidence=0.97 if len(amounts) == 1 else 0.85,
            attributes={"amount_eur": amount},
        ))
    else:
        errors.append(AgentError(agent="document_agent", state="extraction_failed", source_ref=ref,
                                 detail="No total amount found in the document"))

    dm = DATE_LINE_RE.search(text)
    doc_date = _parse_date(dm.group(1)) if dm else None
    if doc_date:
        evidences.append(Evidence(
            evidence_id=f"{base}-date",
            source_type="pdf",
            source_ref=f"{ref}#date",
            claim=f"The estimate is dated {doc_date.isoformat()}.",
            confidence=0.95,
            attributes={"document_date": doc_date.isoformat()},
        ))
    else:
        errors.append(AgentError(agent="document_agent", state="extraction_failed", source_ref=ref,
                                 detail="No document date found"))

    zm = ZONE_LINE_RE.search(text)
    zone = extract_zone(zm.group(1) if zm else text)
    parts = set(zone["parts"])
    category = ("mechanical" if parts & MECHANICAL_PARTS and not parts & BODYWORK_PARTS
                else "bodywork" if parts & BODYWORK_PARTS else "unknown")
    evidences.append(Evidence(
        evidence_id=f"{base}-zone",
        source_type="pdf",
        source_ref=f"{ref}#zone",
        claim=f"The estimate concerns: {zone_label(zone)} (repair category: {category}).",
        confidence=0.9 if zm else 0.6,
        attributes={"zone": zone, "repair_category": category},
    ))
    return evidences, errors
