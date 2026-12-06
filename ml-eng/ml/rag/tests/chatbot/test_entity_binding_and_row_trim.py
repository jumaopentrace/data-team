"""Entity filters bind only labels a table holds and the question names; trimmed rows keep their value.

Plan slice A4 step 6, live probes: "How much fertilizer did Kenya use in 2020?" bound the
machinery element "In Use" to fct_land_inputs and found nothing; "How much maize did Kenya
import in 2021?" returned the rows, but the RARR reviser saw each row cut before its value.
"""
from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from ml.rag.chatbot.bq_context_enrich import format_row_prose
from ml.rag.chatbot.bq_table_schema_yaml import bind_spine_labels, compile_spine_entity_filters
from ml.rag.chatbot.generator import _build_context_block

_YAML = Path(__file__).resolve().parents[2] / "bq_mart_tables_yaml_files"
_SHARED_DIMS = ("dim_item.", "dim_element.")


def _bound(table: str, question: str) -> dict[str, str]:
    return {fk: label for fk, label, _ in compile_spine_entity_filters(table, blob=question, project_id="p", dataset="d")}


def test_a_label_from_another_domain_or_a_partial_name_is_not_bound() -> None:
    bound = _bound("fct_land_inputs", "How much fertilizer did Kenya use in 2020?")
    assert bound == {}, bound


def test_a_residual_category_is_never_bound_from_a_general_word() -> None:
    assert "Fertilizers n.e.c." in bind_spine_labels("fct_land_inputs")["item_key"]
    assert "item_key" not in _bound("fct_land_inputs", "How much fertilizer did Kenya use?")


@pytest.mark.parametrize(("table", "question", "expected"), [
    ("fct_land_inputs", "NPK fertilizers agricultural use in Kenya", {"element_key": "Agricultural Use", "item_key": "NPK fertilizers"}),
    ("fct_trade", "How much maize did Kenya import in 2021?", {"item_key": "Maize (corn)"}),
])
def test_a_named_label_the_table_holds_is_bound(table: str, question: str, expected: dict[str, str]) -> None:
    assert _bound(table, question) == expected


def test_every_served_table_on_a_shared_dimension_lists_the_labels_it_holds() -> None:
    from ml.rag.chatbot.agri_measure_ontology import MEASURES

    served = {t for spec in MEASURES.values() for t in spec.candidate_tables}
    for path in sorted(_YAML.glob("*.yml")):
        if path.stem not in served:
            continue
        doc = yaml.safe_load(path.read_text(encoding="utf-8"))
        columns = {c["name"] for c in doc.get("columns") or []}
        for fk, ref in (doc.get("bind_spine") or {}).items():
            if str(ref).startswith(_SHARED_DIMS) and fk in columns and fk.removesuffix("_key") not in columns:
                assert (doc.get("bind_spine_labels") or {}).get(fk), f"{path.stem}.{fk}"


def _row(element: str, value: float) -> str:
    return format_row_prose({
        "table_id": "fct_trade",
        "measure_label": f"FAOSTAT measure ({element})",
        "unit": "t",
        "time": "2021",
        "geo": "Kenya",
        "product": "Maize (corn)",
        "measure_value": value,
        "table_description": "Crop/livestock trade and FEWS cross-border flows.",
        "grain": "faostat_country_year | fews_border_month",
        "not_this": ["GDP", "food security IPC phase"],
    })


def test_a_row_states_its_value_before_its_source_description() -> None:
    lines = _row("Import quantity", 483367.68).splitlines()
    value = next(i for i, line in enumerate(lines) if line.startswith("Value:"))
    assert lines[value] == "Value: 483,367.68 t"
    assert value < next(i for i, line in enumerate(lines) if line.startswith("Source:"))


def test_fourteen_rows_in_the_reviser_budget_each_keep_their_value() -> None:
    items = [
        {"content": _row(f"Element {i}", 1000.0 + i), "source": "bigquery", "metadata": {"table_id": "fct_trade"}}
        for i in range(14)
    ]
    block, registry = _build_context_block(items, 6000, 3000)
    assert len(registry) == 14
    for i in range(14):
        assert f"Value: {1000 + i:,} t" in block, i


def test_the_reviser_never_talks_about_the_draft() -> None:
    from ml.rag.chatbot.rarr import drop_draft_references

    revised = (
        "Kenya imported about 483,368 tonnes of maize in 2021 [Source 7]. That is well below the "
        "0.5 to 1 million tonne range in the draft, so the range should be replaced by this figure."
        "\n\nThe import value was about 123.77 million USD [Source 10]."
    )
    assert drop_draft_references(revised) == (
        "Kenya imported about 483,368 tonnes of maize in 2021 [Source 7].\n\n"
        "The import value was about 123.77 million USD [Source 10]."
    )
    assert drop_draft_references("Farmers hire the draft oxen for ploughing.") == "Farmers hire the draft oxen for ploughing."


_FAO_INPUTS = "Unpivoted_FAOstat_africa_Land_Inputs_and_Sustainability_Inputs_"


@pytest.mark.parametrize(("question", "measure", "dataset"), [
    ("How much fertilizer did Kenya use in 2020?", "fertilizer_use", "Fertilizers_by_Nutrient"),
    ("nitrogen fertilizer use in Ethiopia", "fertilizer_use", "Fertilizers_by_Nutrient"),
    ("How much urea did Kenya use in 2020?", "fertilizer_product_use", "Fertilizers_by_Product"),
    ("How much urea fertilizer did Kenya use?", "fertilizer_product_use", "Fertilizers_by_Product"),
    ("How much pesticide did Kenya use in 2020?", "pesticide_use", "Pesticides_Use"),
])
def test_each_input_use_question_reads_one_basis(question: str, measure: str, dataset: str) -> None:
    """Nutrient totals, product tonnages and pesticide classes are separate bases; FAOSTAT serves each."""
    from ml.rag.chatbot.agri_measure_ontology import resolve_measures
    from ml.rag.chatbot.bq_table_schema_yaml import measure_basis_predicates

    assert resolve_measures(question)[0].measure.id == measure
    assert measure_basis_predicates("fct_land_inputs", [measure]) == [
        f"source_natural_key = '{_FAO_INPUTS}{dataset}'", "metric = 'use_or_cover_agricultural_use'", "unit = 't'",
    ]


@pytest.mark.parametrize(("question", "measure", "metric"), [
    ("How much fertilizer did Kenya import in 2020?", "fertilizer_imports", "use_or_cover_import_quantity"),
    ("fertilizer imports Kenya 2020", "fertilizer_imports", "use_or_cover_import_quantity"),
    ("How much fertilizer did Kenya export in 2020?", "fertilizer_exports", "use_or_cover_export_quantity"),
])
def test_fertilizer_trade_reads_national_nutrient_flows(question: str, measure: str, metric: str) -> None:
    """The flow word need not sit beside "fertilizer"; use is never answered for a trade question."""
    from ml.rag.chatbot.agri_measure_ontology import resolve_measures
    from ml.rag.chatbot.bq_table_schema_yaml import measure_basis_predicates

    measures = [hit.measure.id for hit in resolve_measures(question)]
    assert measures[0] == measure and "fertilizer_use" not in measures
    assert measure_basis_predicates("fct_land_inputs", [measure]) == [
        f"source_natural_key = '{_FAO_INPUTS}Fertilizers_by_Nutrient'", f"metric = '{metric}'", "unit = 't'",
    ]


def test_emissions_read_observed_co2eq_totals_from_the_partitioned_fact() -> None:
    """FAOSTAT emissions carry 2030 and 2050 projections; the unpartitioned rollup scans 448 MB."""
    from datetime import date

    from ml.rag.chatbot.bind_planning import apply_time_policy
    from ml.rag.chatbot.bq_sql_validate import requires_time_bound
    from ml.rag.chatbot.bq_table_schema_yaml import measure_basis_predicates
    from ml.rag.chatbot.retrieval_contract import _COUNTRY_ROLLUP

    assert requires_time_bound("fct_emissions") and "fct_emissions" not in _COUNTRY_ROLLUP
    facets = {"time_windows": [], "time_start": None, "time_end": None, "geography": ["Kenya"], "job": "fact"}
    _, record = apply_time_policy("fct_emissions", facets, query="What are Kenya's agricultural emissions?", country_labels=["Kenya"])
    assert record["members"]["KEN"][1] > date.today().year >= record["end_year"]
    assert "metric = 'emissions_emissions_(co2eq)_(ar5)'" in measure_basis_predicates("fct_emissions", ["emissions"])


def test_land_area_questions_stay_on_land_inputs() -> None:
    from ml.rag.chatbot.agri_measure_ontology import resolve_measures

    assert resolve_measures("How much cropland does Kenya have?")[0].measure.id == "land_inputs"


@pytest.mark.parametrize("measure", [
    "land_inputs", "fertilizer_use", "fertilizer_product_use", "pesticide_use",
    "fertilizer_imports", "fertilizer_exports", "emissions",
])
def test_national_input_measures_are_served_without_a_year(measure: str) -> None:
    """With no registry row the turn was marked unsupported and the warehouse was skipped."""
    from ml.rag.chatbot.capability_registry import resolve_capability
    from ml.rag.chatbot.turn_contract import TurnContract

    contract = resolve_capability(TurnContract(job="fact", measure_id=measure, geo_grain="country"))
    assert contract.serve_status == "served", contract.serve_reason
    assert not contract.skip_bq


def test_an_unstated_point_lookup_reads_the_latest_years_and_a_ranking_one_year() -> None:
    """Coverage is per table and country: Kenya's forest rows reach a later year than cropland."""
    from ml.rag.chatbot.bind_planning import apply_time_policy
    from ml.rag.chatbot.bq_sql_validate import requires_time_bound

    assert requires_time_bound("fct_land_inputs") and requires_time_bound("fct_food_balance")
    facets = {"time_windows": [], "time_start": None, "time_end": None, "geography": ["Kenya"], "job": "fact"}
    bound, record = apply_time_policy("fct_land_inputs", facets, query="How much cropland does Kenya have?", country_labels=["Kenya"])
    assert record["start_year"] < record["end_year"]
    assert record["disclosure"].startswith("No year was given")
    assert bound["time_start"] == f"{record['start_year']}-01-01"
    ranking = {**facets, "job": "rank"}
    _, record = apply_time_policy("fct_land_inputs", ranking, query="Which inputs does Kenya use most?", country_labels=["Kenya"])
    assert record["start_year"] == record["end_year"]

