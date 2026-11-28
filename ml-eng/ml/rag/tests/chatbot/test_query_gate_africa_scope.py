"""Scope gates: non-African places route away from full RAG; farming how-to does not."""
from __future__ import annotations

import pytest

from ml.rag.chatbot.query_decomposer import _extract_countries
from ml.rag.chatbot.query_gate import (
    early_non_rag_route,
    is_non_african_scope_query,
)


@pytest.mark.parametrize(
    "query",
    [
        "What is the average olive oil price in Albania in 2023?",
        "Compare wheat prices in France and Germany for 2022.",
        "What was maize production in Iowa, USA in 2023?",
        "Average tomato prices in Spain last year?",
        "How much rice does Japan produce annually?",
        "Olive harvest yields in southern Italy 2021?",
    ],
)
def test_non_african_place_routes_out_of_scope(query: str) -> None:
    assert is_non_african_scope_query(query)
    assert early_non_rag_route(query) == "out_of_scope"


@pytest.mark.parametrize(
    "query",
    [
        "Compare maize prices in Kenya and France in 2023",
        "Average tomato price in Nigerian markets for 2023",
        "Turkey and chicken prices in Ghana",
        "What is the chile pepper price in Nigeria?",
        "What is the price of maize?",
    ],
)
def test_african_or_unscoped_query_stays_in_scope(query: str) -> None:
    assert not is_non_african_scope_query(query)


@pytest.mark.parametrize(
    "query",
    [
        "How do I grow tomatoes in Kano?",
        "How do I grow mushrooms?",
        "What is the right planting spacing for maize?",
        "How much fertilizer should I apply per hectare of rice?",
        "How to control fall armyworm on maize in Kenya",
    ],
)
def test_farming_how_to_questions_are_answered(query: str) -> None:
    assert early_non_rag_route(query) is None


def test_demonyms_resolve_to_countries() -> None:
    assert _extract_countries("Average cassava price in Ghanaian markets") == ["Ghana"]
    assert _extract_countries("Nigerian tomato prices") == ["Nigeria"]
    assert _extract_countries("Kenyan maize") == ["Kenya"]
