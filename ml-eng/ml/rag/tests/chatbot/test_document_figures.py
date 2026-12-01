"""A document figure supports a measure only with a matching product, place, period and unit.

docs/plans/reasoning-ontology-coverage.md, slice B3.
"""
from __future__ import annotations

from typing import Any

import pytest

from ml.rag.chatbot.agri_measure_ontology import MEASURES
from ml.rag.chatbot.document_evidence import UNIT_FIGURES, requirement_document_candidates
from ml.rag.chatbot.facet_compiler import compile_turn_contract


def _turn(measure: str, country: str, year: int, entities: tuple[str, ...] = ()):
    question = f"What was {MEASURES[measure].aliases[0]} in {country} in {year}?"
    return compile_turn_contract(question, {
        "job": "fact", "geography": [country], "entities": list(entities),
        "primary_measures": [measure], "time_start": f"{year}-01-01", "time_end": f"{year}-12-31",
    })


def _figures(turn, text: str, country: str) -> list[str]:
    item: dict[str, Any] = {
        "source": "public_reports", "content": text,
        "metadata": {"title": "Synthetic report", "country_name": country},
    }
    accepted = requirement_document_candidates(turn, [item])
    return accepted[0]["metadata"]["document_fact_candidates"] if accepted else []


def test_every_declared_unit_has_a_pattern() -> None:
    declared = {unit for spec in MEASURES.values() for unit in spec.figure_units}
    assert declared <= set(UNIT_FIGURES)
    assert declared == set(UNIT_FIGURES)


@pytest.mark.parametrize(
    ("measure", "country", "year", "entities", "text"),
    [
        ("production", "Kenya", 2022, ("maize",), "Kenya's maize production reached 3.4 million tonnes in 2022."),
        ("yield", "Kenya", 2023, ("maize",), "Kenya recorded maize yield of 2.4 t/ha in 2023."),
        ("area_harvested", "Ghana", 2021, ("cassava",), "Ghana's cassava harvested area was 1.1 million hectares in 2021."),
        ("market_price", "Kenya", 2023, ("maize",), "In 2023 Kenyan maize prices peaked at KES 6,200 per 90-kg bag."),
        ("food_security_ipc", "Somalia", 2022, (), "In 2022, 6.7 million people in Somalia faced IPC Phase 3 or worse food insecurity."),
        ("employment_share", "Ghana", 2019, (), "Agriculture's share of employment in Ghana was 38% in 2019."),
        ("climate", "Ethiopia", 2021, (), "Ethiopia's Somali region received 120 mm of rainfall in 2021."),
        ("livestock", "Ethiopia", 2020, (), "Ethiopia's livestock population included 70 million cattle in 2020."),
        ("emissions", "Nigeria", 2020, (), "Nigeria's agricultural emissions reached 80 Mt CO2e in 2020."),
        ("labour_productivity", "Uganda", 2020, (), "Uganda's agricultural labour productivity was US$1,050 per worker in 2020."),
    ],
)
def test_a_figure_in_the_measure_unit_is_a_candidate(measure, country, year, entities, text) -> None:
    assert _figures(_turn(measure, country, year, entities), text, country) == [measure]


@pytest.mark.parametrize(
    ("why", "text"),
    [
        ("wrong unit", "Kenya's maize production reached 2.4 t/ha in 2022."),
        ("wrong product", "Kenya's wheat production reached 0.3 million tonnes in 2022."),
        ("wrong year", "Kenya's maize production reached 3.4 million tonnes in 2019."),
        ("another country", "Uganda's maize production reached 2.9 million tonnes in 2022."),
        ("figure in another sentence", "Kenya's maize production fell in 2022. Imports reached 0.5 million tonnes."),
        ("no figure", "Kenya's maize production fell sharply in 2022."),
    ],
)
def test_a_mismatched_figure_is_not_a_candidate(why: str, text: str) -> None:
    assert _figures(_turn("production", "Kenya", 2022, ("maize",)), text, "Kenya") == [], why


def test_a_sentence_naming_the_asked_and_another_country_is_kept() -> None:
    turn = _turn("production", "Kenya", 2022, ("maize",))
    text = "Kenya's maize production reached 3.4 million tonnes in 2022, above Uganda's."
    assert _figures(turn, text, "Kenya") == ["production"]


def test_a_rainfall_figure_is_not_a_yield_figure() -> None:
    turn = _turn("yield", "Kenya", 2023, ("maize",))
    assert _figures(turn, "Kenya's maize yield fell as rainfall dropped to 300 mm in 2023.", "Kenya") == []
