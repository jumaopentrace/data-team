"""IPC phases are never averaged, and population is added only within one scenario.

docs/plans/reasoning-ontology-coverage.md, slice A4 step 2 (NUT and HUM). Both country-month
food-security rollups break these rules, so IPC figures come from fct_food_security.
"""
from __future__ import annotations

import pytest

from ml.rag.chatbot.agri_measure_ontology import MEASURES
from ml.rag.chatbot.bq_context_enrich import _fews_measure_label
from ml.rag.chatbot.bq_sql_templates import build_mart_food_security_sql
from ml.rag.chatbot.bq_sql_validate import validate_measure_aggregation
from ml.rag.chatbot.bq_table_schema_yaml import compile_measure_filters
from ml.rag.chatbot.compile_sql_from_bind import _discriminators
from ml.rag.chatbot.capability_registry import resolve_capability
from ml.rag.chatbot.facet_compiler import compile_turn_contract
from ml.rag.chatbot.mart_indicator_classes import companion_facts_for_class, facts_for_class
from ml.rag.chatbot.retrieval_contract import choose_agg_vs_fact
from ml.rag.chatbot.schema_card import load_schema_card

FS = "`p.mart_dev.fct_food_security`"
ROLLUPS = {"agg_food_security_monthly", "agg_food_security_country_month"}


@pytest.mark.parametrize(
    ("sql", "error"),
    [
        (f"SELECT country_iso3, AVG(value) FROM {FS} WHERE measure_type = 'classification' GROUP BY 1",
         "without measure_type = 'population'"),
        (f"SELECT country_iso3, SUM(value) FROM {FS} WHERE source_key = 'fews' GROUP BY 1",
         "without measure_type = 'population'"),
        (f"SELECT country_iso3, SUM(value) FROM {FS} "
         "WHERE measure_type = 'population' AND source_key = 'fews' GROUP BY 1",
         "across scenario_name values"),
        (f"SELECT country_iso3, SUM(value) OVER (PARTITION BY country_iso3) FROM {FS} "
         "WHERE measure_type = 'population' AND source_key = 'fews'",
         "across scenario_name values"),
    ],
)
def test_phase_codes_and_scenarios_are_not_combined(sql: str, error: str) -> None:
    message = validate_measure_aggregation(sql)
    assert message and error in message


@pytest.mark.parametrize(
    "sql",
    [
        f"SELECT country_iso3, SUM(value) FROM {FS} WHERE measure_type = 'population' "
        "AND scenario_name = 'Current Situation' AND source_key = 'fews' GROUP BY 1",
        f"SELECT country_iso3, scenario_name, source_key, SUM(value) FROM {FS} "
        "WHERE measure_type = 'population' GROUP BY 1, 2, 3",
        f"SELECT country_iso3, MAX(value) FROM {FS} WHERE measure_type = 'classification' GROUP BY 1",
        f"SELECT country_iso3, scenario_name, value FROM {FS} WHERE measure_type = 'classification'",
    ],
)
def test_population_within_one_scenario_and_raw_phases_pass(sql: str) -> None:
    assert validate_measure_aggregation(sql) is None


def test_no_route_reaches_the_food_security_rollups() -> None:
    assert all(not ROLLUPS & set(spec.candidate_tables) for spec in MEASURES.values())
    assert not ROLLUPS & set((load_schema_card("FS") or {}).get("tables") or [])
    assert not ROLLUPS & set(facts_for_class("FS") + companion_facts_for_class("FS"))
    for query in ("IPC phase 3 population in Somalia by month", "national food insecurity in Mali"):
        routed = choose_agg_vs_fact("fct_food_security", query=query, multi_country=False, year_hint="2024", single_country=True)
        assert routed == "fct_food_security"


def test_snapshot_rows_name_their_scenario_and_measure() -> None:
    sql = build_mart_food_security_sql(
        project_id="p", dataset="mart_dev", table_id="fct_food_security", year=2024,
        countries=["Somalia"], blob="people in IPC phase 3+",
    )
    assert "scenario_name, measure_type, metric" in sql
    assert validate_measure_aggregation(sql) is None


@pytest.mark.parametrize(
    ("row", "label"),
    [
        ({"measure_type": "population", "metric": "population_3+", "scenario_name": "Current Situation"},
         "Food-insecure population estimate (IPC Phase 3+, Current Situation)"),
        ({"measure_type": "classification", "metric": "classification_3", "scenario_name": "Most Likely"},
         "IPC area food-security classification (Most Likely); the value is a phase number, not a quantity"),
    ],
)
def test_evidence_labels_scenario_and_phase_codes(row: dict, label: str) -> None:
    assert _fews_measure_label(row) == label


def test_snapshot_keeps_the_latest_analysis_per_scenario_not_the_largest_row() -> None:
    sql = build_mart_food_security_sql(
        project_id="p", dataset="mart_dev", table_id="fct_food_security", year=2020, year_end=2024,
        countries=["Somalia"], blob="people in IPC phase 3+", limit=1,
    )
    assert "BETWEEN 2020 AND 2024" in sql
    assert "QUALIFY as_of_date = MAX(as_of_date) OVER (PARTITION BY" in sql
    assert "ORDER BY scenario_name = 'Current Situation' DESC" in sql
    assert validate_measure_aggregation(sql) is None


@pytest.mark.parametrize(("question", "start", "end"), [
    ("How many people were in IPC Phase 3 or worse in Somalia in 2024?", "2024-01-01", "2024-12-31"),
    ("How many people are in IPC Phase 3 or worse in Somalia right now?", "", ""),
])
def test_year_and_latest_ipc_questions_reach_the_warehouse(question: str, start: str, end: str) -> None:
    turn = compile_turn_contract(question, {
        "job": "fact", "geography": ["Somalia"], "primary_measures": ["food_security_ipc"],
        "time_start": start, "time_end": end,
    })
    turn = resolve_capability(turn)
    assert turn.plan_type != "unsupported", turn.serve_reason
    assert not turn.serve_reason.startswith("no_registry_row"), turn.serve_reason


@pytest.mark.parametrize("phrase", ["IPC Phase 3 or worse", "Phase 3+", "phase 3 and above", "phase 3 or higher"])
def test_phase_three_or_worse_selects_the_phase_three_plus_population(phrase: str) -> None:
    sql = build_mart_food_security_sql(
        project_id="p", dataset="mart_dev", table_id="fct_food_security", year=2024,
        countries=["Somalia"], blob=f"How many people were in {phrase} in Somalia?",
    )
    assert "metric = 'population_3+'" in sql


@pytest.mark.parametrize(("question", "scenario"), [
    ("How many people were in IPC Phase 3 or worse in Somalia in 2024?", "Current Situation"),
    ("How many people are projected to be in IPC Phase 3+ in Somalia next lean season?", "Most Likely"),
    ("IPC Peak Needs population in Somalia in 2024", "Peak Needs"),
])
def test_an_ipc_population_bind_fixes_one_scenario_and_the_phase_three_plus_metric(question: str, scenario: str) -> None:
    filters = dict(compile_measure_filters(
        "fct_food_security", measure_blob_text=question, primary_measures=["food_security_ipc"],
    ))
    assert filters["measure_type"] == "population"
    assert filters["scenario_name"] == scenario
    assert filters["metric"] == "population_3+"


def test_a_filtered_discriminator_is_still_selected_so_the_row_names_its_measure() -> None:
    names = {"metric", "scenario_name", "measure_type", "value"}
    assert {"metric", "scenario_name", "measure_type"} <= set(_discriminators("fct_food_security", names))
