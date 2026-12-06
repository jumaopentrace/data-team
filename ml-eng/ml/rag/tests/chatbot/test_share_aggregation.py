"""Shares are reported as stored or recomputed from totals, and their changes are percentage points.

docs/reasoning-ontology/reasoning-contracts.yaml: aggregate.intensive, compare.percentage_points,
dimension_rules.population. Plan slice A4 step 3 (ECON, GYI, DEM).
"""
from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from ml.rag.chatbot.acf_metadata import stamp_temporal_direction
from ml.rag.chatbot.bq_context_enrich import _format_trend_line
from ml.rag.chatbot.bq_sql_templates import build_mart_employment_share_sql
from ml.rag.chatbot.bq_sql_validate import validate_measure_aggregation
from ml.rag.chatbot.bq_table_schema_yaml import measure_conditions, series_columns

_EMP = "`p.mart_dev.fct_employment`"
_ECON = "`p.mart_dev.fct_economics`"
_GENDER = "`p.mart_dev.fct_gender_inclusion`"
_ONE_SOURCE = "source_key = 's' AND item_key = 'i'"
_HELPERS = Path(__file__).resolve().parents[2] / "helpers"
_ROLLUPS = ("agg_employment_country_year", "agg_economics_country_year")


def test_long_tables_declare_which_rows_add() -> None:
    assert measure_conditions("fct_employment") == {"value": ("unit", frozenset({"1000 No"}))}
    assert measure_conditions("fct_economics")["value"][1] == {"million USD", "million SLC"}
    assert "%" not in measure_conditions("fct_gender_inclusion")["value"][1]
    assert series_columns("fct_employment") == {"sex"}
    assert series_columns("fct_economics") == {"measurement_form", "item_key"}


@pytest.mark.parametrize(
    "sql",
    [
        f"SELECT year, AVG(value) FROM {_EMP} WHERE unit = '%' AND sex = 'Total' AND {_ONE_SOURCE} GROUP BY year",
        f"SELECT year, SUM(value) FROM {_EMP} WHERE sex = 'Total' AND {_ONE_SOURCE} GROUP BY year",
        f"SELECT SUM(value) FROM {_ECON} WHERE measurement_form = 'share_of_gdp' AND {_ONE_SOURCE}",
        f"SELECT SUM(value) FROM {_GENDER} WHERE unit = '%' AND industry = 'total_industries' "
        f"AND factor = 'f' AND {_ONE_SOURCE}",
    ],
)
def test_summing_or_averaging_shares_is_rejected(sql: str) -> None:
    err = validate_measure_aggregation(sql)
    assert err and "recompute a share from its totals" in err


def test_two_units_in_one_filter_do_not_count_as_one() -> None:
    sql = (f"SELECT SUM(value) FROM {_ECON} WHERE unit IN ('million USD', 'million SLC') "
           f"AND measurement_form = 'current_price' AND {_ONE_SOURCE}")
    assert "without filtering unit" in (validate_measure_aggregation(sql) or "")


@pytest.mark.parametrize(
    ("sql", "column"),
    [
        (f"SELECT year, SUM(value) FROM {_EMP} WHERE unit = '1000 No' AND {_ONE_SOURCE} GROUP BY year", "sex"),
        (f"SELECT SUM(value) FROM {_ECON} WHERE unit = 'million USD' AND {_ONE_SOURCE}", "measurement_form"),
        (f"SELECT factor, SUM(value) FROM {_GENDER} WHERE unit = 'million USD' AND {_ONE_SOURCE} GROUP BY factor",
         "industry"),
    ],
)
def test_adding_a_total_to_its_parts_is_rejected(sql: str, column: str) -> None:
    err = validate_measure_aggregation(sql)
    assert err and f"across {column} values" in err


@pytest.mark.parametrize(
    "sql",
    [
        f"SELECT year, SUM(value) FROM {_EMP} WHERE unit = '1000 No' AND sex = 'Total' AND {_ONE_SOURCE} GROUP BY year",
        f"SELECT year, 100 * SAFE_DIVIDE(SUM(IF(indicator = 'a', value, NULL)), SUM(IF(indicator = 'b', value, NULL))) "
        f"FROM {_EMP} WHERE unit IN ('1000 No') AND sex = 'Total' AND {_ONE_SOURCE} GROUP BY year",
        f"SELECT SUM(value) FROM {_ECON} WHERE unit = 'million USD' AND measurement_form = 'constant_price' "
        f"AND {_ONE_SOURCE}",
        f"SELECT country_iso3, year, value FROM {_EMP} WHERE unit = '%' AND sex = 'Total'",
    ],
)
def test_totals_and_shares_recomputed_from_them_pass(sql: str) -> None:
    assert validate_measure_aggregation(sql) is None


@pytest.mark.parametrize("by_sex", [True, False])
def test_the_employment_share_template_reports_shares_as_stored(by_sex: bool) -> None:
    sql = build_mart_employment_share_sql(
        project_id="p", dataset="mart_dev", country_labels=["Kenya", "Ghana"], by_sex=by_sex,
        time_start="2015-01-01", time_end="2020-12-31", latest_only=False, limit=20,
    )
    assert sql and validate_measure_aggregation(sql) is None


def test_rollups_that_average_shares_or_subtotals_are_not_served() -> None:
    registry = yaml.safe_load((_HELPERS / "capability_registry.yaml").read_text(encoding="utf-8"))
    classes = (_HELPERS / "mart_indicator_classes.yaml").read_text(encoding="utf-8")
    card = (_HELPERS.parent / "schema_cards" / "EL.yaml").read_text(encoding="utf-8")
    for table in _ROLLUPS:
        assert table not in str(registry)
        assert table not in classes and table not in card


def test_a_change_in_a_share_is_reported_in_percentage_points() -> None:
    meta = stamp_temporal_direction({"unit": "%", "total_prev": 45.5, "total_curr": 42.0})
    assert meta["direction"] == "decreasing"
    assert meta["magnitude"] == pytest.approx(-3.5)
    assert _format_trend_line(meta["direction"], meta["magnitude"], meta["magnitude_unit"]) == (
        "Trend: decreasing (-3.5 percentage points)"
    )


def test_a_change_in_a_quantity_stays_a_percent_change() -> None:
    meta = stamp_temporal_direction({"unit": "t", "prior_value": 100.0, "value": 120.0})
    assert meta["magnitude"] == pytest.approx(20.0) and "magnitude_unit" not in meta
    assert _format_trend_line(meta["direction"], meta["magnitude"]) == "Trend: increasing (+20% change)"
