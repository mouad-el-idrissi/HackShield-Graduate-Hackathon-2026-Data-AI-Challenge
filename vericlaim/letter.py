"""Output writer: draft letter built from the arbiter's decision only.

Default: deterministic template (no cost, reproducible). Optional: if LLM_MODEL is
set and `litellm` is installed, an LLM rewrites the template; any failure falls back
to the template and is recorded.
"""
from __future__ import annotations

import os
from typing import Any

from .schemas import DecisionRecord

TEMPLATES = {
    "covered": ("Nous avons le plaisir de vous informer que votre sinistre {claim_id} est pris en charge. "
                "Montant eligible apres franchise : {amount} EUR."),
    "not_covered": ("Apres examen de votre dossier {claim_id}, nous ne sommes pas en mesure de le prendre "
                    "en charge. Motif : {explanation}"),
    "human_review": ("Votre dossier {claim_id} a bien ete recu. Il est en cours d'examen par un gestionnaire, "
                     "qui pourra vous demander des pieces complementaires."),
    "fraud_review": ("Votre dossier {claim_id} a bien ete recu. Des verifications complementaires sont "
                     "necessaires avant toute decision ; un gestionnaire vous contactera."),
}


def template_letter(d: DecisionRecord) -> str:
    """French letter for the outcome of the decision, listing the cited clauses."""
    key = d.decision if d.route == "automatic" else d.route
    body = TEMPLATES.get(key, TEMPLATES["human_review"]).format(
        claim_id=d.claim_id, amount=f"{d.eligible_amount_eur or 0:.0f}", explanation=d.explanation)
    refs = ", ".join(c for c in d.citations if c.startswith("C-"))
    footer = f"\nReferences contractuelles : {refs}." if refs else ""
    return f"Madame, Monsieur,\n\n{body}{footer}\n\nCordialement,\nService Sinistres - VeriClaim Mutual (fictif)"


def draft_letter(d: DecisionRecord) -> dict[str, Any]:
    """Draft letter: the template, optionally reworded by an LLM if LLM_MODEL is set.
    Any LLM failure falls back to the template."""
    letter = template_letter(d)
    model = os.getenv("LLM_MODEL")
    if not model:
        return {"text": letter, "generator": "template", "llm_error": None}
    try:
        import litellm  # optional dependency
        resp = litellm.completion(
            model=model,
            api_key=os.getenv("LLM_API_KEY") or None,
            messages=[{"role": "system", "content": "Rewrite this insurance letter in clear, polite French. "
                       "Do not add any fact, amount or clause that is not in the text."},
                      {"role": "user", "content": letter}],
            timeout=20,
        )
        return {"text": resp.choices[0].message.content, "generator": model, "llm_error": None}
    except Exception as exc:
        return {"text": letter, "generator": "template", "llm_error": f"{type(exc).__name__}"}
