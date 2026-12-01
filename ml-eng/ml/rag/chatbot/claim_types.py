"""Label answer statements with the reasoning package's claim types.

docs/plans/reasoning-ontology-coverage.md, slice B2; docs/reasoning-ontology/reasoning-contracts.yaml,
``claim_types``. A verified statement is reported, associated or causal. A causal statement
stays causal only when a passage it cites states a causal finding; otherwise it is labelled
associated. An unverified statement that asserts a cause, an association, a hedge or a
recommendation is proposed. Other unverified statements carry no claim type.

No statement is labelled calculated here: the reviser does no deterministic arithmetic, so
none of its figures has reproducible inputs and a rule version.
"""
from __future__ import annotations

import re

REPORTED = "reported"
ASSOCIATED = "associated"
CAUSAL = "causal"
PROPOSED = "proposed"

_CAUSAL_RE = re.compile(
    r"\b(?:caus(?:e|es|ed|ing)|l(?:ed|eads?|eading)\s+to|result(?:s|ed|ing)?\s+in|as\s+a\s+result"
    r"|because|due\s+to|owing\s+to|driven\s+by|attribut(?:able|ed)\s+to|contribut(?:e|es|ed|ing)\s+to"
    r"|thanks\s+to|(?:effect|impact)s?\s+of\s+\w[\w\s-]{0,40}?\s+on)\b",
    re.IGNORECASE,
)
_ASSOCIATED_RE = re.compile(
    r"\b(?:associated\s+with|linked\s+(?:to|with)|correlat\w*|coincid\w*|relationship\s+between"
    r"|tend(?:s|ed)?\s+to|went\s+hand\s+in\s+hand)\b",
    re.IGNORECASE,
)
_PROPOSED_RE = re.compile(
    r"\b(?:should|recommend\w*|consider|advis\w*|may|might|could|likely|probably|possibly"
    r"|suggest\w*|perhaps|it\s+is\s+best|best\s+to)\b",
    re.IGNORECASE,
)
# A statement that opens with an instruction is a recommendation.
_INSTRUCTION_RE = re.compile(
    r"^(?:apply|plant|use|spray|avoid|rotate|ensure|add|mix|irrigate|harvest|store|treat|remove"
    r"|inspect|test|choose|select|keep|intercrop|weed|scout|monitor|do\s+not|don't)(?!\w)",
    re.IGNORECASE,
)
# Designs a passage can name for an identified causal effect.
_CAUSAL_DESIGN_RE = re.compile(
    r"\b(?:randomi[sz]ed|controlled\s+trial|field\s+trial|causal\s+effect|treatment\s+effect"
    r"|impact\s+evaluation|difference[-\s]in[-\s]differences?|instrumental\s+variable"
    r"|regression\s+discontinuity|natural\s+experiment)\b",
    re.IGNORECASE,
)


def states_causal_finding(passage: str) -> bool:
    """True when a passage states a cause or names a causal design."""
    return bool(_CAUSAL_RE.search(passage) or _CAUSAL_DESIGN_RE.search(passage))


def claim_type(text: str, *, verified: bool, cited_passages: list[str]) -> str | None:
    """The claim type of one statement, or None for unverified background reasoning."""
    causal = bool(_CAUSAL_RE.search(text))
    associated = bool(_ASSOCIATED_RE.search(text))
    if not verified:
        proposes = _PROPOSED_RE.search(text) or _INSTRUCTION_RE.match(text.strip())
        return PROPOSED if causal or associated or proposes else None
    if causal:
        return CAUSAL if any(states_causal_finding(p) for p in cited_passages) else ASSOCIATED
    return ASSOCIATED if associated else REPORTED


def label_claims(rows: list[dict], passages: dict[int, str]) -> None:
    """Add ``claim_type`` to each statement row, reading the passages its sources point to."""
    for row in rows:
        row["claim_type"] = claim_type(
            row["text"],
            verified=row["verified"],
            cited_passages=[passages[i] for i in row["sources"] if i in passages],
        )


__all__ = ["ASSOCIATED", "CAUSAL", "PROPOSED", "REPORTED", "claim_type", "label_claims", "states_causal_finding"]
