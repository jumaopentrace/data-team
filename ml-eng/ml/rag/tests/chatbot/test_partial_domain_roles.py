"""The remaining partial domains declare measure roles, and tables that cannot meet them are not served.

docs/reasoning-ontology/reasoning-contracts.yaml: operations.aggregate (extensive, intensive, stock),
principles.sources. Plan slice A4 step 6.
"""
from __future__ import annotations

import pytest

from ml.rag.chatbot.bq_sql_validate import validate_measure_aggregation


def _t(table: str) -> str:
    return f"`p.mart_dev.{table}`"


@pytest.mark.parametrize(("sql", "phrase"), [
    # Inputs and land: per-hectare and percent rows do not add; one metric at a time; areas are stocks.
    (f"SELECT SUM(value) FROM {_t('fct_land_inputs')} WHERE metric = 'use_or_cover_use_per_area_of_cropland' AND year = 2020", "filtering unit to one of"),
    (f"SELECT SUM(value) FROM {_t('fct_land_inputs')} WHERE unit = 't' AND year = 2020 AND source_key = 'a'", "across input_grain values"),
    (f"SELECT SUM(value) FROM {_t('fct_land_inputs')} WHERE metric = 'use_or_cover_area' AND input_grain = 'use_or_cover' AND unit = '1000 ha' AND year BETWEEN 2018 AND 2020 AND source_key = 'a'", "stocks counted at one moment"),
    # Emissions: totals and components are separate metrics; per-capita rows do not add.
    (f"SELECT SUM(value) FROM {_t('fct_emissions')} WHERE unit = 'kt' AND year = 2020 AND source_key = 'a' AND item_key = 'i'", "across metric values"),
    (f"SELECT SUM(value) FROM {_t('fct_emissions')} WHERE metric = 'x' AND year = 2020", "filtering unit to one of"),
    (f"SELECT SUM(value_avg) FROM {_t('agg_emissions_country_year')} WHERE year = 2020", "filtering unit to one of"),
    # Food balance: elements are separate series; per-capita supplies do not add; opening stocks are stocks.
    (f"SELECT SUM(value) FROM {_t('fct_food_balance')} WHERE unit = '1000 t' AND year = 2020 AND source_key = 'a'", "across element values"),
    (f"SELECT SUM(value) FROM {_t('fct_food_balance')} WHERE element = 'Food supply (kcal/capita/day)' AND year = 2020", "filtering unit to one of"),
    (f"SELECT SUM(production_sum) FROM {_t('agg_food_balance_country_year')} WHERE year = 2020", "across sources"),
    # Trade: tonnes, head and bags are different quantities; FAOSTAT and FEWS NET are separate series.
    (f"SELECT SUM(value) FROM {_t('fct_trade')} WHERE element = 'Import quantity' AND trade_grain = 'faostat_country_year' AND year = 2020 AND source_key = 'a' AND product_key = 'p'", "across unit values"),
    (f"SELECT SUM(value) FROM {_t('fct_trade')} WHERE unit = 't' AND element = 'Import quantity' AND year = 2020 AND source_key = 'a' AND product_key = 'p'", "across trade_grain values"),
    # Trade indices carry no unit, and imports and exports share 't': each element is its own series.
    (f"SELECT SUM(value) FROM {_t('fct_trade')} WHERE unit IS NULL AND trade_grain = 'faostat_country_year' AND product_key = 'p' AND year = 2020 AND source_key = 'a'", "across element values"),
    (f"SELECT SUM(value) FROM {_t('fct_trade')} WHERE unit = 't' AND trade_grain = 'faostat_country_year' AND product_key = 'p' AND year = 2020 AND source_key = 'a'", "across element values"),
    # Machinery in use is a stock; forestry flows are separate metrics.
    (f"SELECT SUM(value) FROM {_t('fct_machinery')} WHERE element = 'In Use' AND year > 2010 AND source_key = 'a'", "stocks counted at one moment"),
    (f"SELECT SUM(value) FROM {_t('fct_forestry')} WHERE unit = '1000 USD' AND forestry_grain = 'trade_flow' AND year = 2020 AND source_key = 'a' AND item_key = 'i'", "across metric values"),
    # Investment: shares and indices do not add.
    (f"SELECT SUM(value) FROM {_t('fct_investment')} WHERE metric = 'share_of_total_us$' AND year = 2020", "filtering unit to one of"),
    # Soil and vegetation: intensive, one property and source, weighted across places.
    (f"SELECT SUM(value) FROM {_t('fct_soil_health')} WHERE soil_property = 'ph' AND depth = '0-20' AND source_key = 'a'", "intensive measure"),
    (f"SELECT AVG(value) FROM {_t('fct_soil_health')} WHERE soil_property = 'ph' AND depth = '0-20' AND country_iso3 = 'KEN'", "across source_key values"),
    (f"SELECT AVG(value) FROM {_t('fct_soil_health')} WHERE soil_property = 'ph' AND depth = '0-20' AND source_key = 'a' AND country_iso3 = 'KEN'", "equal weight"),
    (f"SELECT country_name, AVG(value_avg) FROM {_t('agg_soil_admin')} WHERE soil_property = 'ph' AND depth = '0-20' AND source_key = 'a' GROUP BY country_name", "SUM(value_avg * point_count)"),
    (f"SELECT AVG(value) FROM {_t('fct_vegetation')} WHERE metric = 'ndvi_mean' AND vegetation_grain = 'ndvi_grid'", "equal weight"),
    (f"SELECT AVG(value) FROM {_t('fct_air_quality')}", "across metric values"),
    # Household and animal health: scores and rates do not add.
    (f"SELECT SUM(fies_score) FROM {_t('fct_household')}", "intensive measure"),
    (f"SELECT SUM(incidence_rate) FROM {_t('fct_animal_health')}", "intensive measure"),
])
def test_a_mixed_or_non_additive_aggregate_is_rejected(sql: str, phrase: str) -> None:
    error = validate_measure_aggregation(sql)
    assert error and phrase in error, error


@pytest.mark.parametrize("sql", [
    f"SELECT country_iso3, SUM(value) FROM {_t('fct_land_inputs')} WHERE metric = 'use_or_cover_agricultural_use' AND input_grain = 'use_or_cover' AND unit = 't' AND year = 2020 AND source_key = 'a' AND item_key = 'i' GROUP BY country_iso3",
    f"SELECT year, SUM(value) FROM {_t('fct_land_inputs')} WHERE metric = 'use_or_cover_area' AND input_grain = 'use_or_cover' AND unit = '1000 ha' AND source_key = 'a' AND item_key = 'i' GROUP BY year",
    f"SELECT year, SUM(value) FROM {_t('fct_emissions')} WHERE metric = 'emissions_emissions_(ch4)' AND unit = 'kt' AND source_key = 'a' AND item_key = 'i' GROUP BY year",
    f"SELECT year, SUM(value) FROM {_t('fct_food_balance')} WHERE element = 'Production' AND unit = '1000 t' AND source_key = 'a' AND product_key = 'p' GROUP BY year",
    f"SELECT source_key, SUM(production_sum) FROM {_t('agg_food_balance_country_year')} WHERE year = 2020 AND product_key = 'p' GROUP BY source_key",
    f"SELECT unit, SUM(value) FROM {_t('fct_trade')} WHERE element = 'Import quantity' AND trade_grain = 'faostat_country_year' AND year = 2020 AND source_key = 'a' AND product_key = 'p' GROUP BY unit",
    f"SELECT year, value FROM {_t('fct_machinery')} WHERE element = 'In Use'",
    f"SELECT SUM(value * COS(latitude * ACOS(-1) / 180)) / SUM(COS(latitude * ACOS(-1) / 180)) FROM {_t('fct_soil_health')} WHERE soil_property = 'ph' AND depth = '0-20' AND source_key = 'a'",
    f"SELECT country_name, SUM(value_avg * point_count) / SUM(point_count) FROM {_t('agg_soil_admin')} WHERE soil_property = 'ph' AND depth = '0-20' AND source_key = 'a' GROUP BY country_name",
    f"SELECT admin_1_name, value_avg FROM {_t('agg_soil_admin')} WHERE soil_property = 'ph' AND depth = '0-20'",
    f"SELECT AVG(fies_score) FROM {_t('fct_household')}",
    f"SELECT SUM(animals_sold) FROM {_t('fct_animal_health')} WHERE source_key = 'a'",
])
def test_a_single_series_quantity_or_weighted_mean_is_allowed(sql: str) -> None:
    assert validate_measure_aggregation(sql) is None


@pytest.mark.parametrize("table", [
    "fct_land_use", "fct_fertilizer", "fct_pesticide", "agg_forestry_country_year",
])
def test_tables_that_cannot_meet_the_rules_are_not_served(table: str) -> None:
    from ml.rag.chatbot.agri_measure_ontology import MEASURES
    from ml.rag.chatbot.retrieval_contract import _COUNTRY_ROLLUP
    from ml.rag.helpers.mart_semantic_relationships import SEMANTIC_RELATIONSHIPS
    import yaml
    from pathlib import Path

    root = Path(__file__).resolve().parents[2]
    assert all(table not in spec.candidate_tables for spec in MEASURES.values())
    assert table not in _COUNTRY_ROLLUP.values()
    assert table not in SEMANTIC_RELATIONSHIPS
    classes = yaml.safe_load((root / "helpers" / "mart_indicator_classes.yaml").read_text(encoding="utf-8"))
    assert table not in str(classes)
    for card in (root / "schema_cards").glob("*.yaml"):
        assert table not in card.read_text(encoding="utf-8"), card.name
    described = yaml.safe_load((root / "bq_mart_tables_yaml_files" / f"{table}.yml").read_text(encoding="utf-8"))
    assert "Not served" in described["description"]
