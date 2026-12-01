"""A dose verifies only against a passage with the same number and unit.

docs/plans/reasoning-ontology-coverage.md, slice C2.
"""
from __future__ import annotations

from datetime import date
from typing import Any

import pytest

from ml.rag.chatbot import rarr
from ml.rag.chatbot.dose_grounding import dose_grounded, doses

_GUIDE = "For hybrid maize, apply 50 kg/ha of DAP at planting and top dress with 100-150 kg CAN per hectare."


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Apply 50 kg/ha of DAP at planting.", [("kg/ha", ((50.0, 0),))]),
        ("Use 100–150 kg of DAP per hectare.", [("kg/ha", ((100.0, 0), (150.0, 0)))]),
        ("Top dress with 2 bags of CAN per acre.", [("bag/acre", ((2.0, 0),))]),
        ("Mix 5 ml per litre of water.", [("ml/l", ((5.0, 0),))]),
        ("Spray 1.5 L/ha of emamectin benzoate.", [("l/ha", ((1.5, 1),))]),
        ("Apply 1,200 kg per ha of lime.", [("kg/ha", ((1200.0, 0),))]),
        ("Maize production was 12 million tonnes in 2022.", []),
        ("Plant at 75 cm by 25 cm spacing.", []),
    ],
)
def test_doses_are_read_with_their_unit(text: str, expected: list) -> None:
    assert doses(text) == expected


@pytest.mark.parametrize(
    ("statement", "grounded"),
    [
        ("Apply 50 kg/ha of DAP at planting.", True),
        ("Apply 50 kg of DAP per hectare.", True),
        ("Top dress with 150 kg CAN per hectare.", True),
        ("Apply 60 kg/ha of DAP at planting.", False),
        ("Apply 50 kg/acre of DAP at planting.", False),
        ("Apply 50 g/ha of DAP at planting.", False),
        ("Use 100-200 kg CAN per hectare.", False),
        ("Soil testing guides the rate.", True),
    ],
)
def test_a_dose_must_match_number_and_unit(statement: str, grounded: bool) -> None:
    assert dose_grounded(statement, [_GUIDE]) is grounded


def test_a_rounded_number_matches_the_passage() -> None:
    assert dose_grounded("Apply about 1.8 t/ha of manure.", ["Manure at 1.83 t/ha raised yields."])
    assert not dose_grounded("Apply about 1.9 t/ha of manure.", ["Manure at 1.83 t/ha raised yields."])


def _guide_item() -> dict[str, Any]:
    return {
        "content": _GUIDE,
        "source": "formation",
        "_context_kind": "formation",
        "metadata": {
            "doc_kind": "agricultural_practise",
            "document_id": "guide-1",
            "title": "Maize fertilizer guide",
            "publisher": "KALRO",
            "publication_year": "2019",
            "geo_countries": "Kenya",
            "geo_country_primary": "Kenya",
        },
    }


def _revise(monkeypatch: pytest.MonkeyPatch, query: str, revised: str):
    monkeypatch.setattr(rarr, "llm_chat_complete", lambda messages, **kw: revised)
    return rarr.revise_with_evidence(
        query,
        "Apply fertilizer at planting.",
        {"reranked_context": [_guide_item()]},
        reference_date=date(2026, 11, 30),
    )


def test_an_invented_dose_loses_its_marker(monkeypatch: pytest.MonkeyPatch) -> None:
    revision = _revise(
        monkeypatch,
        "How much fertilizer should I apply per hectare of maize in Kenya?",
        "Apply 50 kg/ha of DAP at planting [Source 1]. Top dress with 80 kg/ha of CAN [Source 1].",
    )
    assert revision is not None
    assert "Top dress with 80 kg/ha of CAN." in revision.answer
    assert "80 kg/ha of CAN [Source 1]" not in revision.answer
    assert [r["verified"] for r in revision.statements] == [True, False]
    assert revision.trace["dose_unmarked"] == ["Top dress with 80 kg/ha of CAN."]
    assert [c["text"] for c in revision.citations] == ["[Practice guide] Maize fertilizer guide — KALRO (2019)"]


def test_every_dose_invented_leaves_no_verified_statement(monkeypatch: pytest.MonkeyPatch) -> None:
    revision = _revise(
        monkeypatch,
        "How much DAP should I apply on maize?",
        "Apply 75 kg/ha of DAP at planting [Source 1].",
    )
    assert revision is not None
    assert revision.acf.score == 0
    assert revision.answer.endswith(rarr.NO_EVIDENCE_NOTE)


def test_figure_questions_are_left_to_the_existing_check(monkeypatch: pytest.MonkeyPatch) -> None:
    revision = _revise(
        monkeypatch,
        "What was average fertilizer use in Kenya in 2020?",
        "Fertilizer use averaged 75 kg/ha [Source 1].",
    )
    assert revision is not None
    assert [r["verified"] for r in revision.statements] == [True]
    assert "dose_unmarked" not in revision.trace
