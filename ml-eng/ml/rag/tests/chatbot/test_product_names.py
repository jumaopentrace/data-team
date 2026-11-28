"""Product filters use the names the queried table stores, and keep the period the query bound."""

from __future__ import annotations

from ml.rag.chatbot.bq_context_enrich import enrich_bq_results
from ml.rag.chatbot.bq_table_schema_yaml import match_product_base_names, match_product_samples
from ml.rag.chatbot.value_index import complete_enum

_FAOSTAT = [
    "Groundnuts, excluding shelled", "Groundnut oil", "Cassava, fresh", "Cassava leaves",
    "Cow peas, dry", "Sweet potatoes", "Potatoes", "Maize (corn)",
    "Broad beans and horse beans, dry", "Broad beans and horse beans, green",
]


def test_the_product_before_the_comma_names_the_crop() -> None:
    assert match_product_base_names("total production for Groundnut in Nigeria", _FAOSTAT) == [
        "Groundnuts, excluding shelled"]
    assert match_product_base_names("groundnut oil output", _FAOSTAT) == ["Groundnut oil"]
    assert match_product_base_names("cassava", _FAOSTAT) == ["Cassava, fresh"]
    assert match_product_base_names("cassava leaves", _FAOSTAT) == ["Cassava leaves"]
    assert match_product_base_names("cowpea yields", _FAOSTAT) == ["Cow peas, dry"]
    assert match_product_base_names("maize", _FAOSTAT) == ["Maize (corn)"]


def test_the_longest_said_name_wins() -> None:
    assert match_product_base_names("sweet potato production", _FAOSTAT) == ["Sweet potatoes"]


def test_forms_of_one_name_need_the_form_said() -> None:
    assert match_product_base_names("broad beans and horse beans", _FAOSTAT) == []
    assert match_product_base_names("dry broad beans and horse beans", _FAOSTAT) == [
        "Broad beans and horse beans, dry"]


def test_one_name_spelled_twice_is_one_product() -> None:
    assert match_product_base_names("sweet potato", ["Sweet Potatoes", "Sweet potatoes", "Potatoes"]) == [
        "Sweet Potatoes", "Sweet potatoes"]


def test_the_planner_picks_names_the_validator_accepts() -> None:
    stored = set(complete_enum("agg_production_country_year", "product_name"))
    for crop in ("Groundnut", "Cassava", "Cowpea", "Maize", "Rice", "Sorghum", "Yam"):
        labels = match_product_samples("agg_production_country_year", f"{crop} production in Nigeria")
        assert labels and set(labels) <= stored, crop


def _row(year: int) -> dict:
    sql = (
        "SELECT f.value FROM (SELECT production_qty AS value FROM "
        "`p.mart_dev.agg_production_country_year` WHERE country_iso3 = 'NGA' AND year = 2024) AS f"
    )
    raw = {"value": 4300000.0, "year": year, "country_iso3": "NGA", "product_name": "Groundnuts, excluding shelled"}
    return {"content": str(raw), "source": "bigquery",
            "metadata": {"sql": sql, "status": "ok", "raw_row": raw, "table_id": "agg_production_country_year"}}


def test_a_row_for_the_year_latest_resolved_to_is_kept() -> None:
    decomposition = {"primary_measures": ["production"], "geography": ["Nigeria"],
                     "time_start": "2026-01-01", "time_end": "2026-11-26"}
    plan = {"bind_contracts": {"agg_production_country_year": {
        "table_id": "agg_production_country_year",
        "time_policy": {"status": "ok", "start_year": 2024, "end_year": 2024, "policy": "relative_latest_common_year"},
    }}}
    kept = enrich_bq_results([_row(2024)], query="latest groundnut production in Nigeria",
                             plan=plan, decomposition=decomposition)
    assert [item["metadata"].get("semantic_row_rejected") for item in kept] == [None]
    assert enrich_bq_results([_row(2024)], query="groundnut production in Nigeria in 2026",
                             plan={}, decomposition=decomposition) == []


def test_a_calendar_date_is_not_the_fruit() -> None:
    pool = ["Dates", "Millet", "Maize (corn)"]
    assert match_product_base_names("pearl millet; cite its issue date", pool) == ["Millet"]
    assert match_product_base_names("planting dates for maize", pool) == ["Maize (corn)"]
    assert match_product_base_names("dates production in Algeria", pool) == ["Dates"]
    assert match_product_base_names("date palm output in Egypt", pool) == ["Dates"]


def test_harvested_area_is_a_production_measure_not_land_use() -> None:
    from ml.rag.chatbot.agri_measure_ontology import explicit_measure_ids

    ids = explicit_measure_ids("How did harvested area in hectares for Sweet potato change in Mauritius?")
    assert ids[0] == "area_harvested"
    assert "land_inputs" not in ids


def _scoped_plan(question: str, measures: list[str]) -> dict:
    from ml.rag.chatbot.evidence_requirements import plan_fact_requirements
    from ml.rag.chatbot.facet_compiler import compile_turn_contract

    facets = {
        "intent": "descriptive", "job": "compare", "geo_scope": "single_country",
        "entities": ["maize"], "geography": ["Ethiopia"], "reference_date": "2026-11-27",
        "time_start": "2018-01-01", "time_end": "2024-12-31", "primary_measures": measures,
        "fact_requirements": [{"measure_id": m, "question": question.split(". ")[1]} for m in measures],
    }
    plan = plan_fact_requirements(compile_turn_contract(question, facets), query=question, facets=facets)
    assert plan is not None
    return plan


def test_each_aggregate_measure_binds_its_own_column_and_the_request_crop() -> None:
    # The crop is named once, outside the clause that asks for the figures.
    plan = _scoped_plan(
        "I am scoping the Maize value chain in Ethiopia. Compare area harvested (hectares) "
        "and yield per hectare (t/ha) in 2018-2020 and 2022-2024.",
        ["area_harvested", "yield"],
    )
    binds = plan["bind_contracts"]
    assert {key: b["measure_columns"] for key, b in binds.items()} == {
        "area_harvested": ["area_harvested"], "yield": ["yield_recomputed"]}
    assert all(b["table_id"] == "agg_production_country_year" for b in binds.values())
    assert all(b["product_literals"] == ["Maize (corn)"] for b in binds.values())


def test_a_continental_scope_is_every_african_country() -> None:
    from ml.rag.chatbot.geo_iso3 import name_to_iso3, resolve_geography_iso3

    countries = resolve_geography_iso3("Which African country produces the most yam?", expanded_regions=["africa"])
    assert len(countries) == 54 and "NGA" in countries
    assert name_to_iso3("Congo - Kinshasa") == "COD" and name_to_iso3("Congo-Brazzaville") == "COG"


def test_no_matcher_reads_a_calendar_date_as_the_fruit() -> None:
    assert "Dates" not in match_product_samples(
        "agg_production_country_year", "Vérifiez si une publication couvre 2027 et citez sa date")
