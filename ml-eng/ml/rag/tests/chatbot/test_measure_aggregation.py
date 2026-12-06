"""Yield is recomputed from summed parts, and a missing measure never becomes zero.

docs/reasoning-ontology/reasoning-contracts.yaml: aggregate, derive_yield, missing.
"""
from __future__ import annotations

import pytest

from ml.rag.chatbot.africa_rank import crop_leaders_sql, named_crop_ranking_sql, total_ranking_sql
from ml.rag.chatbot.bq_engine_validate import validate_engine_sql
from ml.rag.chatbot.bq_sql_validate import validate_measure_aggregation
from ml.rag.chatbot.bq_table_schema_yaml import additive_columns, compile_table_bind_contract, ratio_columns
from ml.rag.chatbot.compile_sql_from_bind import compile_sql_from_bind

_AGG = "`p.mart_dev.agg_production_country_year`"
_FNID = "`p.mart_dev.fct_yield`"
_RATIO_OF_SUMS = "SAFE_DIVIDE(SUM(production_qty), SUM(area_harvested))"


def test_production_tables_declare_their_measure_roles() -> None:
    assert additive_columns("agg_production_country_year") == {"production_qty", "area_harvested"}
    assert ratio_columns("agg_production_country_year") == {"yield_recomputed": ("production_qty", "area_harvested")}
    assert ratio_columns("mart_dev.fct_yield") == {"yield_value": ("production_qty", "area_harvested")}


@pytest.mark.parametrize(
    "sql",
    [
        f"SELECT country_name, AVG(yield_recomputed) AS y FROM {_AGG} GROUP BY 1",
        f"SELECT f.country_name, SUM(f.yield_value) AS y FROM {_FNID} AS f GROUP BY 1",
        f"WITH r AS (SELECT country_name, yield_recomputed FROM {_AGG}) SELECT AVG(yield_recomputed) FROM r",
        f"SELECT year, AVG(yield_recomputed) OVER (PARTITION BY country_name) AS y FROM {_AGG}",
    ],
)
def test_summing_or_averaging_yield_is_rejected_with_the_fix(sql: str) -> None:
    err = validate_measure_aggregation(sql)
    assert err and "ratio column" in err
    assert _RATIO_OF_SUMS in err


@pytest.mark.parametrize(
    "sql",
    [
        f"SELECT COALESCE(production_qty, 0) AS q FROM {_AGG}",
        f"SELECT IFNULL(area_harvested, 0.0) AS a FROM {_FNID}",
        f"SELECT country_name, source_key, COALESCE(SUM(production_qty), 0) AS q FROM {_AGG} WHERE product_key = 'm' GROUP BY 1, 2",
    ],
)
def test_zero_filling_a_measure_is_rejected(sql: str) -> None:
    err = validate_measure_aggregation(sql)
    assert err and "not zero" in err


@pytest.mark.parametrize(
    "sql",
    [
        f"SELECT country_name, source_key, {_RATIO_OF_SUMS} AS y FROM {_AGG} WHERE product_key = 'm' GROUP BY 1, 2",
        f"SELECT country_name, MAX(yield_recomputed) AS y FROM {_AGG} GROUP BY 1",
        f"SELECT COALESCE(country_name, 'Unknown') AS c, SUM(production_qty) AS q FROM {_AGG} WHERE source_key = 3 AND product_key = 'm' GROUP BY 1",
        f"SELECT COALESCE(production_qty, area_harvested) AS q FROM {_AGG}",
        "SELECT AVG(value) AS avg_price FROM `p.mart_dev.fct_prices`",
    ],
)
def test_valid_aggregates_pass(sql: str) -> None:
    assert validate_measure_aggregation(sql) is None


@pytest.mark.parametrize(
    "sql",
    [
        f"SELECT country_name, SUM(production_qty) AS q FROM {_AGG} GROUP BY 1",
        f"SELECT product_key, SUM(area_harvested) AS a FROM {_FNID} GROUP BY product_key",
        f"SELECT country_name, production_qty / SUM(production_qty) OVER (PARTITION BY product_key) AS share FROM {_AGG}",
        f"WITH c AS (SELECT product_key, production_qty FROM {_AGG}) SELECT product_key, SUM(production_qty) FROM c GROUP BY 1",
    ],
)
def test_adding_a_measure_across_sources_is_rejected(sql: str) -> None:
    err = validate_measure_aggregation(sql)
    assert err and "across sources" in err


@pytest.mark.parametrize(
    "sql",
    [
        f"SELECT country_name, source_key, SUM(production_qty) AS q FROM {_AGG} WHERE product_key = 'm' GROUP BY 1, 2",
        f"SELECT country_name, SUM(production_qty) OVER (PARTITION BY product_key, source_key) AS q FROM {_AGG}",
        f"SELECT f.country_name, SUM(f.production_qty) AS q FROM {_AGG} AS f WHERE f.source_key = 7 AND f.product_key = 'm' GROUP BY 1",
    ],
)
def test_sums_within_one_source_pass(sql: str) -> None:
    assert validate_measure_aggregation(sql) is None


def test_africa_rankings_pass() -> None:
    for sql in (total_ranking_sql(2020), crop_leaders_sql(2020), named_crop_ranking_sql(["Maize"], 2020)):
        assert validate_measure_aggregation(sql) is None, sql


@pytest.mark.parametrize(
    ("table_id", "query", "job"),
    [
        ("agg_production_country_year", "which countries have the highest maize yield in 2020", "rank"),
        ("fct_yield", "maize yield by state in Nigeria in 2020", "breakdown"),
    ],
)
def test_compiled_yield_aggregates_are_a_ratio_of_sums(table_id: str, query: str, job: str) -> None:
    contract = compile_table_bind_contract(
        table_id,
        facets={
            "geography": ["Nigeria"],
            "primary_measures": ["yield"],
            "time_start": "2020-01-01",
            "time_end": "2020-12-31",
        },
        query=query,
        country_labels=["NGA"],
        project_id="p",
        dataset="mart_dev",
    )
    sql = compile_sql_from_bind(contract, project_id="p", dataset="mart_dev", job=job, breakdown=["admin1"]) or ""
    assert sql
    assert validate_measure_aggregation(sql) is None, sql
    assert "GROUP BY" in sql.upper()
    assert _RATIO_OF_SUMS in sql


def test_engine_sql_is_checked_too() -> None:
    ok, err = validate_engine_sql(
        f"SELECT country_iso3, AVG(yield_recomputed) AS y FROM {_AGG} GROUP BY 1 LIMIT 10",
        table_id="agg_production_country_year",
    )
    assert not ok
    assert _RATIO_OF_SUMS in err


@pytest.mark.parametrize(
    ("sql", "column"),
    [
        # Pesticides (total) sits beside its own classes; Grand Total beside every product.
        ("SELECT SUM(value) FROM `p.mart_dev.fct_land_inputs` WHERE metric = 'use_or_cover_agricultural_use' "
         "AND input_grain = 'use_or_cover' AND unit = 't' AND year = 2020 AND source_key = 'a'", "item_key"),
        ("SELECT SUM(food_sum) FROM `p.mart_dev.agg_food_balance_country_year` WHERE year = 2020 AND source_key = 'a'", "product_key"),
        ("SELECT SUM(production_qty) FROM `p.mart_dev.agg_production_country_year` WHERE source_key = 'a'", "product_key"),
        ("SELECT SUM(f.production_qty) FROM `p.mart_dev.agg_production_country_year` AS f JOIN `p.mart_dev.dim_product` AS p "
         "ON p.product_key = f.product_key WHERE p.cpcv2 LIKE \"'F%\" AND f.source_key = 'a'", "product_key"),
    ],
)
def test_adding_a_faostat_total_to_its_parts_is_rejected(sql: str, column: str) -> None:
    err = validate_measure_aggregation(sql)
    assert err and f"across {column} values" in err, err


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT SUM(value) FROM `p.mart_dev.fct_land_inputs` WHERE metric = 'use_or_cover_agricultural_use' "
        "AND input_grain = 'use_or_cover' AND unit = 't' AND year = 2020 AND source_key = 'a' "
        "AND item_key IN (SELECT item_key FROM `p.mart_dev.dim_item` WHERE item_name = 'Pesticides (total)')",
        "SELECT i.item_name, SUM(f.value) FROM `p.mart_dev.fct_land_inputs` AS f JOIN `p.mart_dev.dim_item` AS i "
        "ON i.item_key = f.item_key WHERE f.metric = 'use_or_cover_agricultural_use' AND f.input_grain = 'use_or_cover' "
        "AND f.unit = 't' AND f.source_key = 'a' GROUP BY i.item_name",
        "SELECT SUM(f.production_qty) FROM `p.mart_dev.agg_production_country_year` AS f JOIN `p.mart_dev.dim_product` AS p "
        "ON p.product_key = f.product_key WHERE p.cpcv2 LIKE \"'01%\" AND f.source_key = 'a'",
    ],
)
def test_one_item_or_leaf_members_only_pass(sql: str) -> None:
    assert validate_measure_aggregation(sql) is None
