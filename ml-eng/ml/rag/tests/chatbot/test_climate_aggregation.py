"""Climate values never add, stay within one series, and are averaged across places only with area weights.

docs/reasoning-ontology/reasoning-contracts.yaml: operations.aggregate.intensive and
operations.aggregate.rainfall. The mart holds no rainfall series, so climate is not served.
"""
from __future__ import annotations

import pytest

from ml.rag.chatbot.bq_sql_validate import validate_measure_aggregation
from ml.rag.chatbot.bq_table_schema_yaml import intensive_columns, place_columns

_T = "`p.mart_dev.fct_climate`"
_W = "COS(latitude * ACOS(-1) / 180)"
_TEMP = "metric = 'temperature_2m' AND geo_level = 'country'"


def test_fct_climate_declares_its_roles() -> None:
    assert intensive_columns("fct_climate") == {"value"}
    places = place_columns("fct_climate")
    assert places is not None and places.columns == {"latitude", "longitude"} and places.weight == _W
    assert (places.marker, places.values) == ("climate_grain", {"point_obs"})


@pytest.mark.parametrize(("sql", "phrase"), [
    (f"SELECT SUM(value) FROM {_T} WHERE {_TEMP} AND country_iso3 = 'KEN'", "intensive measure"),
    (f"SELECT country_iso3, AVG(value) FROM {_T} WHERE geo_level = 'country' GROUP BY country_iso3", "across metric values"),
    (f"SELECT AVG(value) FROM {_T} WHERE metric = 'temperature_2m' AND country_iso3 = 'KEN'", "across geo_level values"),
    (f"SELECT AVG(value) FROM {_T} WHERE {_TEMP} AND country_iso3 = 'KEN'", "equal weight"),
    (f"SELECT as_of_date, AVG(value) OVER (PARTITION BY as_of_date) FROM {_T} WHERE {_TEMP}", "equal weight"),
])
def test_a_climate_value_summed_mixed_or_averaged_without_weights_is_rejected(sql: str, phrase: str) -> None:
    error = validate_measure_aggregation(sql)
    assert error and phrase in error


@pytest.mark.parametrize("sql", [
    f"SELECT SUM(value * {_W}) / SUM({_W}) FROM {_T} WHERE {_TEMP} AND country_iso3 = 'KEN'",
    f"SELECT latitude, longitude, AVG(value) FROM {_T} WHERE {_TEMP} GROUP BY latitude, longitude",
    f"SELECT AVG(value) FROM {_T} WHERE {_TEMP} AND latitude = -1.25 AND longitude = 36.75",
    f"SELECT as_of_date, AVG(value) FROM {_T} WHERE metric = 'co2' AND geo_level = 'country' AND climate_grain = 'country_model' GROUP BY as_of_date",
    f"SELECT value, as_of_date, latitude, longitude FROM {_T} WHERE {_TEMP} AND country_iso3 = 'KEN'",
])
def test_an_area_weighted_mean_one_place_or_a_country_series_is_allowed(sql: str) -> None:
    assert validate_measure_aggregation(sql) is None


def test_the_rejection_names_the_weighted_form() -> None:
    error = validate_measure_aggregation(f"SELECT AVG(value) FROM {_T} WHERE {_TEMP}")
    assert error and f"SUM(value * {_W}) / SUM({_W})" in error


@pytest.mark.parametrize("question", [
    "How much rainfall did Kenya get in 2023?",
    "What was the average temperature in Kenya in June 2023?",
])
def test_climate_at_country_grain_is_unsupported_with_its_reason(question: str) -> None:
    from ml.rag.chatbot.agri_measure_ontology import explicit_measure_ids
    from ml.rag.chatbot.capability_registry import resolve_capability
    from ml.rag.chatbot.facet_compiler import compile_turn_contract

    facets = {"job": "lookup", "geography": ["Kenya"], "primary_measures": explicit_measure_ids(question),
              "time_start": "2023-01-01", "time_end": "2023-12-31"}
    contract = resolve_capability(compile_turn_contract(question, facets))
    assert contract.serve_status == "unsupported_measure"
    assert "No rainfall series in the mart" in contract.serve_reason
