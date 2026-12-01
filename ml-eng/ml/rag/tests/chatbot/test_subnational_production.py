"""State-level production and yield questions read FEWS NET rows, with every measure named."""
from __future__ import annotations

from ml.rag.chatbot.bq_context_enrich import _result_coverage_item, format_row_prose, resolve_row_semantics
from ml.rag.chatbot.bq_table_schema_yaml import compile_measure_filters, compile_table_bind_contract
from ml.rag.chatbot.class_table_router import select_table_plans
from ml.rag.chatbot.compile_sql_from_bind import requested_operation
from ml.rag.chatbot.facet_compiler import compile_geo_grain
from ml.rag.chatbot.turn_contract import TurnContract
from ml.rag.chatbot.typed_pack import typed_context_pack

_NIGERIA = {"geography": ["Nigeria"], "geo_scope": "country"}
_YIELD_SQL = "SELECT f.value, f.production_qty FROM (SELECT yield_value AS value, production_qty FROM `p.mart_dev.fct_yield`) AS f"


def test_states_of_one_country_are_asked_at_state_grain() -> None:
    assert compile_geo_grain("all the crops produced by all the regions in nigeria in 2020", _NIGERIA) == "admin1"
    assert compile_geo_grain("maize yield by state in Nigeria in 2020", _NIGERIA) == "admin1"
    # "State" alone is not a request for states.
    assert compile_geo_grain("the state of maize production in Nigeria", _NIGERIA) == "country"
    assert compile_geo_grain("maize yield in Nigeria", _NIGERIA) == "country"


def test_state_questions_read_the_subnational_table_only() -> None:
    def tables(query: str) -> list[str]:
        facets = {**_NIGERIA, "geo_grain": compile_geo_grain(query, _NIGERIA)}
        plans = select_table_plans("PROD", query=query, facets=facets, bundles=(), card={}, iso_list=["NGA"])
        return [plan.table_id for plan in plans]

    assert tables("maize yield by state in Nigeria in 2020") == ["fct_yield"]
    assert "fct_yield" not in tables("maize yield in Nigeria in 2020")


def test_the_grain_comes_from_the_users_question_not_its_rewrite() -> None:
    from ml.rag.chatbot.facet_compiler import compile_turn_contract

    rewrite = "Provide a table of crop production in Nigeria for 2020 for each crop and region where available."
    turn = compile_turn_contract(rewrite, _NIGERIA, original_question="crop production in nigeria in 2020")
    assert turn.geo_grain == "country"


def test_every_requested_measure_is_fetched() -> None:
    contract = compile_table_bind_contract(
        "agg_production_country_year",
        facets={
            **_NIGERIA,
            "primary_measures": ["production"],
            "fact_requirements": [{"measure_id": "yield"}],
            "time_start": "2020-01-01",
            "time_end": "2020-12-31",
        },
        query="crops and their yields in Nigeria in 2020",
    )
    assert contract.measure_columns == ["production_qty", "yield_recomputed"]


def test_a_metric_that_restates_the_crop_is_not_a_filter() -> None:
    # fct_yield's metric is production_<crop>_yield: filtering on it would keep one crop.
    assert compile_measure_filters("fct_yield", measure_blob_text="crop yields", primary_measures=["yield"]) == []


def test_a_comparative_list_returns_rows_unaggregated() -> None:
    assert requested_operation("give me the comparative list of all the crops") == "compare"


def test_each_measure_in_a_row_keeps_its_own_unit() -> None:
    row = {
        "value": 3.249, "production_qty": 1483730.0, "year": 2020, "country_name": "Nigeria",
        "admin_1_name": "Kwara", "admin_2_name": "none", "product_name": "Cassava",
    }
    prose = format_row_prose(resolve_row_semantics(row, table_id="fct_yield", sql=_YIELD_SQL))
    assert "Value: 3.25 t/ha" in prose
    assert "Same row, production: 1,483,730 t" in prose
    assert "Place: Kwara, Nigeria" in prose
    assert "Product: Cassava" in prose


def _row(state: str, crop: str) -> dict:
    raw = {"value": 1.0, "country_name": "Nigeria", "admin_1_name": state, "product_name": crop, "year": 2020}
    return {"content": f"{crop} {state}", "source": "bigquery", "metadata": {"sql": _YIELD_SQL, "raw_row": raw, **raw}}


def test_a_large_result_states_its_full_coverage_and_survives_packing() -> None:
    rows = [_row(state, crop) for state in ("Kano", "Ogun", "Niger", "Edo") for crop in ("Maize", "Rice", "Yams", "Cassava")]
    coverage = _result_coverage_item(rows, table_id="fct_yield")
    assert coverage is not None
    # Niger is a Nigerian state here, so the country is named.
    assert "for Nigeria returned 16 rows" in coverage["content"]
    assert "4 places (Edo, Kano, Niger, Ogun)" in coverage["content"]
    assert "value" not in coverage["metadata"]
    assert _result_coverage_item(rows[:5], table_id="fct_yield") is None

    contract = TurnContract(measure_id="yield", geo=["Nigeria"], geo_grain="admin1", job="list")
    packed = typed_context_pack([*rows, coverage], contract, top_k=3).items
    assert packed[0] is coverage


def test_a_large_result_shows_many_crops_before_more_states_of_one() -> None:
    from ml.rag.chatbot.bq_context_enrich import enrich_bq_results

    states = ("Kano", "Ogun", "Edo", "Oyo", "Benue", "Kebbi")
    rows = [_row(state, "Cassava") for state in states] + [_row(state, crop) for state in states[:3] for crop in ("Maize", "Rice", "Yams")]
    for item, value in zip(rows, range(len(rows))):
        item["metadata"]["raw_row"]["value"] = float(value)
    enriched = enrich_bq_results(rows, query="all crops by state in Nigeria in 2020")
    assert enriched[0]["metadata"]["bq_enrichment"] == "result_coverage"
    crops = [item["metadata"]["product_name"] for item in enriched[1:5]]
    # Cassava is grown in the most states, so it leads; each round names every crop once.
    assert crops[0] == "Cassava" and sorted(crops) == ["Cassava", "Maize", "Rice", "Yams"]
    # Within a crop the highest value comes first.
    assert enriched[1]["metadata"]["admin_1_name"] == "Kebbi"


def test_registry_serving_tables_admit_state_production_on_fct_yield():
    from ml.rag.chatbot.capability_registry import measure_serving_tables

    # The fact-lookup gate in the BQ retriever keeps a selected table only when it
    # serves the single measure; state production lives on fct_yield.
    assert "fct_yield" in measure_serving_tables("production")
    assert "fct_yield" in measure_serving_tables("area_harvested")
    assert "agg_production_country_year" in measure_serving_tables("production")
    assert "fct_employment" not in measure_serving_tables("production")


def test_unstated_time_on_partitioned_fact_binds_newest_covered_year():
    from ml.rag.chatbot.bind_planning import apply_time_policy

    facets = {"time_windows": [], "time_start": None, "time_end": None, "geography": ["Nigeria"]}
    bound, record = apply_time_policy("fct_yield", facets, query="Which states in Nigeria produce the most maize?", country_labels=["Nigeria"])
    assert record["policy"] == "relative_latest_common_year"
    assert bound["time_start"] == bound["time_end"].replace("12-31", "01-01")
    assert record["disclosure"].startswith("No year was given")


def test_unstated_time_on_aggregate_stays_unbounded():
    from ml.rag.chatbot.bind_planning import apply_time_policy

    facets = {"time_windows": [], "time_start": None, "time_end": None}
    bound, record = apply_time_policy("agg_production_country_year", facets, query="maize in Nigeria", country_labels=["Nigeria"])
    assert record == {} and bound is facets


def test_production_rows_on_fct_yield_survive_the_measure_coherence_check():
    from ml.rag.chatbot.bq_context_enrich import _row_coherent_with_decomposition

    raw = {"value": 1250000.0, "year": 2023, "country_iso3": "NGA", "metric": "production_maize_yield", "admin_1_name": "Kaduna"}
    scope = {"primary_measures": ["production"], "geography": ["Nigeria"], "time_start": "2023-01-01", "time_end": "2023-12-31"}
    assert _row_coherent_with_decomposition(raw, scope, "fct_yield")
    # Without the table, the metric label still reads as a yield row.
    assert not _row_coherent_with_decomposition(raw, scope)


def test_state_ranking_is_labelled_by_state_not_country():
    from ml.rag.chatbot.bq_context_enrich import _rank_label

    assert _rank_label({"country_iso3": "NGA", "admin_1_name": "Kaduna"}) == "Kaduna"
    assert _rank_label({"country_iso3": "NGA", "admin_1_name": "none"}) == "NGA"
