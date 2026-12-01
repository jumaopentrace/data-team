"""Practice questions search the guidance corpora and skip the warehouse.

docs/plans/reasoning-ontology-coverage.md, slice C4.
"""
from unittest.mock import Mock

import pytest

from ml.rag.chatbot import graph
from ml.rag.chatbot.analytical_intent import asks_for_practice, is_practice_question
from ml.rag.chatbot.language_enrich import LanguageEnrichment

_CORPORA = ("news", "academic_papers", "policies", "public_reports", "formation", "ota", "legacy_research")


@pytest.mark.parametrize(
    "query",
    [
        "How do I grow mushrooms?",
        "How much fertilizer should I apply per hectare of maize in Kenya?",
        "How to control fall armyworm on maize in Nigeria",
        "What is the best time to plant sorghum in Mali?",
        "What should I spray on tomatoes for blight?",
    ],
)
def test_practice_questions_are_recognised(query: str) -> None:
    assert is_practice_question(query)


@pytest.mark.parametrize(
    "query",
    [
        "What was maize production in Nigeria in 2022?",
        "How much maize did Nigeria produce in 2023?",
        "How did maize prices change in Kenya?",
        "How does the Kenya fertilizer subsidy policy work?",
        "How has rainfall affected yields in Ghana?",
        "Show me statistics on how to reduce post-harvest loss",
    ],
)
def test_figure_and_document_questions_are_not_practice_questions(query: str) -> None:
    assert not is_practice_question(query)


def test_a_practice_clause_with_a_figure_clause_keeps_both() -> None:
    query = "How to control fall armyworm and how much maize did Nigeria produce in 2023?"
    assert asks_for_practice(query)
    assert not is_practice_question(query)


def _decompose(monkeypatch, query, **facets):
    monkeypatch.setattr(graph, "decompose_query", lambda *args, **kwargs: facets.copy())
    monkeypatch.setattr(
        graph, "enrich_query_to_english",
        lambda *args, **kwargs: LanguageEnrichment(
            answer_lang="en", english_query="", needs_enrich=False, enrich_source="none",
        ),
    )
    monkeypatch.setattr(graph, "metacog_enabled", lambda: False)
    return graph.node_decompose({"query": query})


def _mock_corpora(monkeypatch) -> dict[str, Mock]:
    mocks = {name: Mock(return_value=[]) for name in _CORPORA}
    for name, mock in mocks.items():
        monkeypatch.setattr(graph, f"_retrieve_{name}", mock)
    monkeypatch.setattr(graph, "_use_legacy_research_collection", lambda: False)
    return mocks


@pytest.mark.parametrize(
    ("query", "facets"),
    [
        (
            "How to control fall armyworm on maize in Nigeria",
            {"geography": ["Nigeria"], "entities": ["maize"], "job": "fact"},
        ),
        (
            "How much fertilizer should I apply per hectare of maize in Kenya?",
            {"geography": ["Kenya"], "entities": ["maize", "fertilizer"], "job": "fact"},
        ),
    ],
)
def test_practice_question_searches_guidance_and_skips_the_warehouse(monkeypatch, query, facets):
    state = _decompose(monkeypatch, query, **facets)
    assert state["route_candidate"] == "full_rag"
    assert state["task_mode"] == "chat"
    assert not state["source_selection"]["bigquery"]["selected"]
    assert state["source_selection"]["qdrant"]["reason"] == "practice_guidance"

    bq = Mock()
    monkeypatch.setattr(graph, "node_bq_reason", bq)
    monkeypatch.setattr(graph, "node_bq_retrieve", bq)
    mocks = _mock_corpora(monkeypatch)
    result = graph.node_retrieve_legs(state)

    bq.assert_not_called()
    assert result["corpus_selection"]["rationale"] == "practice_guidance"
    assert sorted(result["corpus_selection"]["active"]) == ["academic_papers", "formation", "public_reports"]
    for name in ("formation", "academic_papers", "public_reports"):
        mocks[name].assert_called_once()
    for name in ("news", "ota", "policies"):
        mocks[name].assert_not_called()


def test_practice_clause_beside_a_figure_adds_guidance_to_indicator_context(monkeypatch):
    state = _decompose(
        monkeypatch,
        "How to control fall armyworm and how much maize did Nigeria produce in 2023?",
        geography=["Nigeria"], entities=["maize"], job="fact",
        time_start="2023-01-01", time_end="2023-12-31",
    )
    assert state["source_selection"]["bigquery"]["selected"]
    assert state["source_selection"]["qdrant"]["reason"] == "indicator_context"

    monkeypatch.setattr(graph, "node_bq_retrieve", Mock(return_value={"bq_results": []}))
    mocks = _mock_corpora(monkeypatch)
    result = graph.node_retrieve_legs(state)

    assert set(result["corpus_selection"]["active"]) == {
        "ota", "public_reports", "news", "formation", "academic_papers",
    }
    mocks["formation"].assert_called_once()
