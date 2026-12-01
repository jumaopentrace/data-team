"""Answer statements carry the reasoning package's claim types.

docs/plans/reasoning-ontology-coverage.md, slice B2.
"""
from __future__ import annotations

from datetime import date
from typing import Any

import pytest

from ml.rag.chatbot import rarr
from ml.rag.chatbot.claim_types import claim_type

_PRICES = "Maize prices in Nairobi rose 30% in 2022 because the drought cut the long-rains harvest."
_TRIAL = "A randomised field trial found that intercropping with desmodium reduced stemborer damage."
_TABLE = "Kenya maize yield 2022: 1.6 t/ha. Kenya rainfall anomaly 2022: -35%."


@pytest.mark.parametrize(
    ("text", "verified", "passages", "expected"),
    [
        ("Maize prices in Nairobi rose 30% in 2022 [Source 1].", True, [_PRICES], "reported"),
        ("Prices rose because the drought cut the harvest [Source 1].", True, [_PRICES], "causal"),
        ("Push-pull reduced stemborer damage due to desmodium [Source 1].", True, [_TRIAL], "causal"),
        ("Yields fell to 1.6 t/ha due to low rainfall [Source 1].", True, [_TABLE], "associated"),
        ("Low rainfall coincided with yields of 1.6 t/ha [Source 1].", True, [_TABLE], "associated"),
        ("Yields may recover in 2023 [Source 1].", True, [_TABLE], "reported"),
        ("Low yields were caused by poor seed.", False, [], "proposed"),
        ("Farmers should plant drought-tolerant varieties.", False, [], "proposed"),
        ("Apply manure before the rains.", False, [], "proposed"),
        ("Maize is the main staple in Kenya.", False, [], None),
        ("Applying lime is common on acid soils.", False, [], None),
    ],
)
def test_claim_type(text: str, verified: bool, passages: list[str], expected: str | None) -> None:
    assert claim_type(text, verified=verified, cited_passages=passages) == expected


def _item(content: str) -> dict[str, Any]:
    return {
        "content": content,
        "source": "news",
        "_context_kind": "news",
        "metadata": {"title": "Maize prices climb", "publisher": "Nation", "published_date": "2022-09-01"},
    }


def test_revision_labels_each_statement(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        rarr,
        "llm_chat_complete",
        lambda messages, **kw: (
            "Maize prices in Nairobi rose 30% in 2022 [Source 1]. "
            "The rise was due to the drought that cut the harvest [Source 1]. "
            "Prices could ease once the short rains arrive."
        ),
    )
    revision = rarr.revise_with_evidence(
        "Why did maize prices rise in Kenya in 2022?",
        "Maize prices rose in 2022.",
        {"reranked_context": [_item(_PRICES)]},
        reference_date=date(2026, 11, 30),
    )
    assert revision is not None
    assert [r["claim_type"] for r in revision.statements] == ["reported", "causal", "proposed"]
    assert [r["verified"] for r in revision.statements] == [True, True, False]
