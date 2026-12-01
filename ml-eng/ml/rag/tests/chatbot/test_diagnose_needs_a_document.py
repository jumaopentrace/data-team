"""A question about causes is never answered by a figures table alone.

The verified table is rendered outside the model. When no cited passage explains the
figures, the answer says so instead of returning the table as if it were the explanation.
"""
from __future__ import annotations

from ml.rag.chatbot.evidence_requirements import plan_fact_requirements
from ml.rag.chatbot.facet_compiler import compile_turn_contract

QUESTION = "What caused the fall in maize yields in Malawi in 2024?"
FACETS = {
    "job": "diagnose", "intent": "diagnostic", "geography": ["Malawi"], "entities": ["maize"],
    "primary_measures": ["yield"], "time_start": "2024-01-01", "time_end": "2024-12-31",
}


def _yield_row() -> dict:
    raw = {"country_name": "Malawi", "year": 2024, "value": 2.0, "unit": "t/ha", "product_name": "Maize (corn)"}
    return {"source": "bigquery", "content": str(raw), "metadata": {
        **raw, "raw_row": raw, "table_id": "agg_production_annual", "source_name": "FAOSTAT",
        "requirement_id": "yield", "value_semantics": {"measure_label": "Maize (corn) crop yield", "unit": "t/ha"},
    }}


def _unrelated_study() -> dict:
    return {"source": "academic_papers", "content": "Whitefly colonisation of cassava fields in Malawi, 2024.",
            "metadata": {"title": "Whitefly on cassava", "country_name": "Malawi", "publication_year": 2024}}


def _answer(monkeypatch, items: list[dict], model_text: str) -> str:
    from ml.rag.chatbot.generator import generate

    turn = compile_turn_contract(QUESTION, FACETS)
    assert turn.job == "diagnose" and not turn.documents
    plan = plan_fact_requirements(turn, query=QUESTION, facets=FACETS)
    monkeypatch.setattr("ml.rag.chatbot.generator._call_llama", lambda messages, **kwargs: model_text)
    result = generate(QUESTION, items, comparison_plan=plan, turn_contract=turn.to_dict(),
                      decomposition=FACETS, task_mode="analytical", answer_lang="en")
    return result.answer


def test_a_cause_question_with_no_passage_says_no_explanation_is_available(monkeypatch) -> None:
    answer = _answer(monkeypatch, [_yield_row()], "")
    assert "2.00 t/ha" in answer
    assert "explanation" in answer.casefold()


def test_text_that_cites_no_passage_is_not_kept_as_the_explanation(monkeypatch) -> None:
    answer = _answer(monkeypatch, [_yield_row(), _unrelated_study()], "Drought cut yields across Malawi.")
    assert "Drought cut yields" not in answer
    assert "explanation" in answer.casefold()
