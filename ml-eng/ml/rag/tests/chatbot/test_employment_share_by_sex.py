"""An employment-share question for women and men binds both sexes as separate series.

docs/reasoning-ontology/reasoning-contracts.yaml: dimension_rules.population (numerator and
denominator share one sex definition). The Total is never one of the series.
"""
from __future__ import annotations

import pytest

from ml.rag.chatbot.bq_sql_validate import validate_measure_aggregation
from ml.rag.chatbot.bq_table_schema_yaml import TableBindContract
from ml.rag.chatbot.compile_sql_from_bind import compile_sql_from_bind
from ml.rag.chatbot.evidence_requirements import (
    fact_requirement_coverage,
    plan_fact_requirements,
    render_verified_facts,
)
from ml.rag.chatbot.facet_compiler import compile_turn_contract

_INDICATOR = "Share of employment in agriculture in total employment - ILO Modelled Estimates"


def _plan(question: str) -> tuple:
    facets = {
        "job": "breakdown", "intent": "descriptive", "geography": ["Kenya"],
        "entities": ["agriculture"], "primary_measures": ["employment_share"],
        "time_start": "2019-01-01", "time_end": "2019-12-31",
    }
    turn = compile_turn_contract(question, facets)
    plan = plan_fact_requirements(turn, query=question, facets=facets)
    assert plan is not None
    (key, bind), = plan["bind_contracts"].items()
    return turn, plan, key, bind


def _row(key: str, sex: str, value: float) -> dict:
    raw = {"country_iso3": "KEN", "year": 2019, "sex": sex, "indicator": _INDICATOR, "unit": "%", "value": value,
           "organisation_name": "FAOSTAT"}
    return {"source": "bigquery", "content": str(raw), "metadata": {
        "table_id": "fct_employment", "requirement_id": key, "raw_row": raw, "status": "ok",
        "organisation_name": "FAOSTAT"}}


@pytest.mark.parametrize("question", [
    "What share of employment in Kenya was in agriculture in 2019, for women and men?",
    "What was the share of employment in agriculture in Kenya in 2019 by sex?",
])
def test_women_and_men_are_bound_as_two_series(question: str) -> None:
    turn, _plan_, _key, bind = _plan(question)
    assert turn.breakdown == ["sex"]
    assert bind["member_column"] == "sex" and bind["member_literals"] == ["Female", "Male"]
    assert ["sex", "Total"] not in bind["measure_filters"]
    sql = compile_sql_from_bind(TableBindContract.from_dict(bind), project_id="p", dataset="mart_dev")
    assert "sex IN ('Female', 'Male')" in sql and f"indicator = '{_INDICATOR}'" in sql
    assert "LIMIT 2" in sql
    assert validate_measure_aggregation(sql) is None


def test_a_question_without_a_breakdown_keeps_the_total() -> None:
    _turn, _plan_, _key, bind = _plan("What share of employment in Kenya was in agriculture in 2019?")
    assert ["sex", "Total"] in bind["measure_filters"] and not bind["member_column"]


def test_both_sexes_are_rendered_and_covered() -> None:
    turn, plan, key, _bind = _plan("What share of employment in Kenya was in agriculture in 2019, for women and men?")
    rows = [_row(key, "Female", 30.1), _row(key, "Male", 37.2), _row(key, "Total", 33.6)]
    table = render_verified_facts(turn, plan, list(enumerate(rows, start=1)))
    assert "| Female |" in table and "30.10" in table
    assert "| Male |" in table and "37.20" in table
    assert "Total" not in table and "33.60" not in table
    assert "| Agricultural employment share |" in table
    assert table.index("| Female |") < table.index("| Male |")
    coverage = fact_requirement_coverage(turn, plan, rows, [{"requirement_id": key, "status": "ok"}])
    assert [(gap["member"], gap["status"]) for gap in coverage] == [("Female", "satisfied"), ("Male", "satisfied")]


def test_a_sex_with_no_figure_is_reported_missing() -> None:
    turn, plan, key, _bind = _plan("What share of employment in Kenya was in agriculture in 2019, for women and men?")
    coverage = fact_requirement_coverage(turn, plan, [_row(key, "Female", 30.1)], [{"requirement_id": key, "status": "ok"}])
    assert [(gap["member"], gap["status"]) for gap in coverage] == [("Female", "satisfied"), ("Male", "no_match")]
