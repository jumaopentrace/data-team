"""Livestock stocks bind FAOSTAT head counts, are never summed across years, and livestock is a product group.

docs/reasoning-ontology/reasoning-contracts.yaml: operations.aggregate.stock (do not sum reference
instants across time) and dimension_rules.product. vocabulary.ttl: ind:livestock_population.
"""
from __future__ import annotations

import pytest

from ml.rag.chatbot.agri_measure_ontology import explicit_measure_ids
from ml.rag.chatbot.bq_sql_validate import validate_measure_aggregation
from ml.rag.chatbot.bq_table_schema_yaml import TableBindContract, product_group_prefixes
from ml.rag.chatbot.compile_sql_from_bind import compile_sql_from_bind
from ml.rag.chatbot.evidence_requirements import (
    fact_requirement_coverage,
    plan_fact_requirements,
    render_verified_facts,
)
from ml.rag.chatbot.facet_compiler import compile_turn_contract

_T = "`p.mart_dev.fct_production`"


@pytest.mark.parametrize("sql", [
    f"SELECT country_iso3, SUM(value) FROM {_T} WHERE element = 'Stocks' AND year BETWEEN 2018 AND 2020 GROUP BY country_iso3",
    f"SELECT SUM(value) FROM {_T} WHERE element IN ('Stocks') AND year > 2015",
    f"SELECT country_iso3, SUM(value) FROM {_T} WHERE element = 'Milk Animals' GROUP BY country_iso3",
    f"SELECT country_iso3, SUM(value) FROM {_T} WHERE year BETWEEN 2018 AND 2020 GROUP BY country_iso3",
])
def test_a_stock_summed_across_years_is_rejected(sql: str) -> None:
    error = validate_measure_aggregation(sql)
    assert error and "stocks counted at one moment" in error


@pytest.mark.parametrize("sql", [
    f"SELECT country_iso3, year, SUM(value) FROM {_T} WHERE element = 'Stocks' AND year BETWEEN 2018 AND 2020 GROUP BY country_iso3, year",
    f"SELECT country_iso3, SUM(value) FROM {_T} WHERE element = 'Stocks' AND year = 2020 GROUP BY country_iso3",
    f"SELECT country_iso3, AVG(value) FROM {_T} WHERE element = 'Stocks' AND year BETWEEN 2018 AND 2020 GROUP BY country_iso3",
    f"SELECT year, SUM(value) OVER (PARTITION BY year) FROM {_T} WHERE element = 'Stocks'",
    f"SELECT country_iso3, SUM(value) FROM {_T} WHERE element = 'Production' AND year BETWEEN 2018 AND 2020 GROUP BY country_iso3",
])
def test_a_stock_per_year_an_explicit_mean_or_a_flow_is_allowed(sql: str) -> None:
    assert validate_measure_aggregation(sql) is None


def _plan(question: str, entities: list[str], start: int = 2020, end: int = 2020) -> tuple:
    facets = {
        "job": "lookup", "intent": "descriptive", "geography": ["Kenya"], "entities": entities,
        "primary_measures": explicit_measure_ids(question),
        "time_start": f"{start}-01-01", "time_end": f"{end}-12-31",
    }
    turn = compile_turn_contract(question, facets)
    plan = plan_fact_requirements(turn, query=question, facets=facets)
    assert plan is not None
    return turn, plan


def _row(key: str, product: str, unit: str, value: float, year: int = 2020) -> dict:
    raw = {"country_iso3": "KEN", "country_name": "Kenya", "year": year, "product_name": product,
           "element": "Stocks", "unit": unit, "value": value, "organisation_name": "FAOSTAT"}
    return {"source": "bigquery", "content": str(raw), "metadata": {
        "table_id": "fct_production", "requirement_id": key, "raw_row": raw, "status": "ok",
        "organisation_name": "FAOSTAT"}}


@pytest.mark.parametrize("question", [
    "How many cattle were there in Kenya in 2020?",
    "What was the cattle population in Kenya in 2020?",
])
def test_a_species_count_binds_faostat_stocks(question: str) -> None:
    assert explicit_measure_ids(question) == ["livestock_population"]
    _turn, plan = _plan(question, ["cattle"])
    (key, bind), = plan["bind_contracts"].items()
    assert key == "livestock_population" and bind["table_id"] == "fct_production"
    assert bind["product_literals"] == ["Cattle"]
    assert bind["measure_filters"] == [["production_grain", "physical"], ["element", "Stocks"]]
    assert bind["measure_columns"] == ["value"]
    sql = compile_sql_from_bind(TableBindContract.from_dict(bind), project_id="p", dataset="mart_dev")
    assert "element = 'Stocks'" in sql and "production_grain = 'physical'" in sql
    assert validate_measure_aggregation(sql) is None


def test_livestock_numbers_list_each_species_with_its_own_unit() -> None:
    turn, plan = _plan("What were the livestock numbers in Kenya in 2020?", [])
    (key, bind), = plan["bind_contracts"].items()
    assert bind["member_selection"] == "discover" and bind["product_group_prefixes"] == ["02", "211"]
    assert "LIKE '02%'" in bind["required_filters_sql"] and "element = 'Stocks'" in bind["required_filters_sql"]
    rows = [_row(key, "Cattle", "An", 26765935.0), _row(key, "Chickens", "1000 An", 44000.0)]
    table = render_verified_facts(turn, plan, list(enumerate(rows, start=1)))
    assert "| Kenya | Cattle | Livestock population | 2020 | 26,765,935.00 | An |" in table
    assert "| Kenya | Chickens | Livestock population | 2020 | 44,000.00 | 1000 An |" in table
    coverage = fact_requirement_coverage(turn, plan, rows, [{"requirement_id": key, "status": "ok"}])
    assert {gap["measure"] for gap in coverage} == {"livestock_population"}


def test_each_year_of_a_herd_is_reported_and_a_missing_year_is_named() -> None:
    turn, plan = _plan("What was the cattle population in Kenya from 2018 to 2020?", ["cattle"], 2018, 2020)
    (key, _bind), = plan["bind_contracts"].items()
    rows = [_row(key, "Cattle", "An", 20882488.0, 2019), _row(key, "Cattle", "An", 26765935.0, 2020)]
    table = render_verified_facts(turn, plan, list(enumerate(rows, start=1)))
    assert "2019: 20,882,488.00 An" in table and "2020: 26,765,935.00 An" in table
    assert "47,648,423" not in table
    coverage = fact_requirement_coverage(turn, plan, rows, [{"requirement_id": key, "status": "ok"}])
    assert [(gap["status"], gap["missing_years"]) for gap in coverage] == [("no_match", [2018])]


def test_livestock_products_are_discovered_alongside_crops() -> None:
    _turn, plan = _plan("Give me a table of crops and livestock products produced in Kenya in 2020.", [])
    (key, bind), = plan["bind_contracts"].items()
    assert key == "production" and bind["product_group_prefixes"] == ["01", "02", "211"]
    for prefix in ("01", "02", "211"):
        assert f"LIKE '{prefix}%'" in bind["required_filters_sql"]


@pytest.mark.parametrize(("text", "prefixes"), [
    ("cereal production", ("011",)),
    ("all crops", ("01",)),
    ("livestock", ("02", "211")),
    ("animal products", ("02", "211")),
    ("crops and livestock", ("01", "02", "211")),
    ("maize", ()),
])
def test_product_groups_resolve_to_cpc_prefixes(text: str, prefixes: tuple[str, ...]) -> None:
    assert product_group_prefixes(text) == prefixes


def test_the_compiled_stock_sql_passes_the_label_check() -> None:
    from ml.rag.chatbot.bq_sql_validate import validate_sql_value_samples

    _turn, plan = _plan("How many cattle were there in Kenya in 2020?", ["cattle"])
    (bind,) = plan["bind_contracts"].values()
    sql = compile_sql_from_bind(TableBindContract.from_dict(bind), project_id="p", dataset="mart_dev")
    assert "geo_level = 'country'" in sql
    assert validate_sql_value_samples(sql, {"fct_production"}) is None


def test_a_planner_label_inside_a_longer_measure_phrase_is_replaced() -> None:
    from ml.rag.chatbot.request_requirements import compile_fact_requirements

    question = "How many cattle were there in Kenya in 2020?"
    turn = compile_turn_contract(question, {"geography": ["Kenya"], "time_start": "2020-01-01", "time_end": "2020-12-31"})
    facts = compile_fact_requirements(
        turn, question, {"fact_requirements": [{"measure_id": "livestock", "question": question}]},
    )
    assert [fact.measure_id for fact in facts] == ["livestock_population"]


def test_the_country_column_rewrite_leaves_string_values_alone() -> None:
    from ml.rag.retrievers.bq_retriever import _rewrite_faostat_country_ident

    sql = "SELECT country, value FROM `p.mart_dev.fct_production` WHERE geo_level = 'country' AND country = 'KEN'"
    assert _rewrite_faostat_country_ident(sql) == (
        "SELECT country_iso3, value FROM `p.mart_dev.fct_production` WHERE geo_level = 'country' AND country_iso3 = 'KEN'"
    )


def test_a_bound_row_reaches_acf_with_its_own_source_and_tier() -> None:
    from ml.rag.chatbot.acf_metadata import context_item_to_acf_record

    _turn, plan = _plan("How many cattle were there in Kenya in 2020?", ["cattle"])
    (bind,) = plan["bind_contracts"].values()
    sql = compile_sql_from_bind(TableBindContract.from_dict(bind), project_id="p", dataset="mart_dev")
    for column in ("tier", "data_level", "source_id", "place_scope"):
        assert f"f.{column}" in sql
    raw = {"value": 26765935.0, "as_of_date": "2020-12-31", "metric": "faostat_stocks", "unit": "An",
           "tier": 1, "data_level": "national", "source_id": "327b1652", "place_scope": ["KEN", "Kenya"]}
    record = context_item_to_acf_record({"metadata": raw})
    assert record is not None and (record["tier"], record["source_id"]) == (1, "327b1652")
