"""Measures live in a catalogue, select rows by basis across sources, and sources are compared, never merged.

docs/reasoning-ontology/reasoning-contracts.yaml: principles.sources, operations.compare.different_sources.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml

from ml.rag.chatbot import bq_table_schema_yaml
from ml.rag.chatbot.agri_measure_ontology import _PRIORITY_IDS, MEASURES
from ml.rag.chatbot.bq_context_enrich import _source_comparison_items
from ml.rag.chatbot.bq_table_schema_yaml import measure_basis_predicates

_ROOT = Path(__file__).resolve().parents[2]
_VOCABULARY = Path(__file__).resolve().parents[5] / "docs" / "reasoning-ontology" / "vocabulary.ttl"


def test_the_catalogue_is_consistent() -> None:
    assert set(_PRIORITY_IDS) <= set(MEASURES)
    defined = set(re.findall(r"^(ind:[a-z0-9_]+) a ot:Indicator", _VOCABULARY.read_text(encoding="utf-8"), re.M))
    for spec in MEASURES.values():
        assert set(spec.indicators) <= defined, spec.id
        for pattern in (spec.requires_words, spec.excludes_words):
            if pattern:
                re.compile(pattern)


def test_every_measure_basis_is_declared_by_a_candidate_table() -> None:
    for spec in MEASURES.values():
        if not spec.basis:
            continue
        declared = [
            table for table in spec.candidate_tables
            if spec.basis in (yaml.safe_load((_ROOT / "bq_mart_tables_yaml_files" / f"{table}.yml").read_text(encoding="utf-8")).get("measure_bases") or {})
        ]
        assert declared, spec.id


def _with_bases(monkeypatch: pytest.MonkeyPatch, bases: dict) -> None:
    monkeypatch.setattr(bq_table_schema_yaml, "load_mart_table_schema", lambda _t: {"measure_bases": bases})


def test_a_basis_keeps_every_source_that_measures_it(monkeypatch: pytest.MonkeyPatch) -> None:
    _with_bases(monkeypatch, {"fertilizer_nutrient_use": {"sources": [
        {"source_natural_key": "faostat_nutrient", "metric": "agricultural_use", "unit": "t"},
        {"source_natural_key": "afo_nutrient", "metric": "consumption", "unit": "t"},
    ]}})
    assert measure_basis_predicates("fct_land_inputs", ["fertilizer_use"]) == [
        "source_natural_key IN ('faostat_nutrient', 'afo_nutrient')",
        "(source_natural_key = 'faostat_nutrient' AND metric = 'agricultural_use' "
        "OR source_natural_key = 'afo_nutrient' AND metric = 'consumption')",
        "unit = 't'",
    ]


def test_a_measure_without_a_basis_compiles_none() -> None:
    assert measure_basis_predicates("fct_land_inputs", ["land_inputs"]) == []
    assert bq_table_schema_yaml.measure_basis_labels("fct_land_inputs", ["land_inputs"]) == {}


def test_an_item_outside_the_basis_is_never_bound() -> None:
    """The decomposer rewrote "How much fertilizer did Kenya use?" to "... use in agriculture?";
    the land-use item Agriculture emptied the nutrient rows."""
    from ml.rag.chatbot.bq_table_schema_yaml import compile_table_bind_contract

    question = "How much fertilizer did Kenya use in agriculture?"
    facets = {"geography": ["Kenya"], "primary_measures": ["fertilizer_use"], "entity_roles": {"land_use": ["agriculture"]}}
    contract = compile_table_bind_contract("fct_land_inputs", facets=facets, query=question, project_id="p", dataset="d")
    assert "Agriculture" not in contract.required_filters_sql
    assert not contract.spine_entity_filters
    npk = compile_table_bind_contract(
        "fct_land_inputs", facets={"geography": ["Kenya"], "primary_measures": ["fertilizer_product_use"]},
        query="NPK fertilizers use in Kenya", project_id="p", dataset="d",
    )
    assert ("item_key", "NPK fertilizers") in npk.spine_entity_filters


def _row(source: str, label: str, value: float, **cell: str) -> dict:
    row = {"metric": "use", "product_name": "Nitrogen", "country_name": "Kenya", "year": "2020", "unit": "t",
           "source_natural_key": source, "organisation_name": label, "value": value, **cell}
    return {"content": "", "source": "bigquery", "metadata": {"raw_row": row}}


def test_two_sources_for_one_cell_are_compared_side_by_side() -> None:
    items = _source_comparison_items([_row("fao", "FAOSTAT", 194857), _row("afo", "AfricaFertilizer", 170000)])
    assert len(items) == 1
    text = items[0]["content"]
    assert "- FAOSTAT: 194,857 t" in text and "- AfricaFertilizer: 170,000 t" in text
    assert "differ by 13%" in text and "Do not average them" in text


def test_different_cells_and_one_publishers_repeated_value_are_not_compared() -> None:
    assert _source_comparison_items([_row("fao", "FAOSTAT", 1.0), _row("afo", "AFO", 2.0, year="2021")]) == []
    assert _source_comparison_items([_row("fao_a", "FAOSTAT", 5.0), _row("fao_b", "FAOSTAT", 5.0)]) == []


@pytest.mark.parametrize(("question", "measure"), [
    ("How much urea did Kenya import in 2020?", "fertilizer_product_imports"),
    ("How much urea fertilizer did Kenya import?", "fertilizer_product_imports"),
    ("How much DAP did Kenya export?", "fertilizer_product_exports"),
    ("How much fertilizer did Kenya import in 2020?", "fertilizer_imports"),
    ("How much maize did Kenya import in 2021?", "trade"),
    ("What are Kenya's methane emissions?", "methane_emissions"),
    ("What are livestock methane emissions in Kenya?", "methane_emissions"),
    ("How do livestock emissions compare across countries in East Africa?", "emissions"),
    ("What are Kenya's agricultural emissions?", "emissions"),
])
def test_a_named_measure_is_the_only_one_asked(question: str, measure: str) -> None:
    """fct_trade holds no fertilizer; a gas-specific question is not answered in CO2 equivalent;
    "livestock" in "livestock emissions" names the emitter, not a herd count."""
    from ml.rag.chatbot.agri_measure_ontology import explicit_measure_ids

    assert explicit_measure_ids(question) == [measure]


@pytest.mark.parametrize(("table", "measure", "metric", "unit"), [
    ("fct_land_inputs", "fertilizer_product_imports", "use_or_cover_import_quantity", "t"),
    ("fct_land_inputs", "fertilizer_product_exports", "use_or_cover_export_quantity", "t"),
    ("fct_emissions", "methane_emissions", "emissions_emissions_(ch4)", "kt"),
])
def test_new_measures_read_their_own_basis(table: str, measure: str, metric: str, unit: str) -> None:
    from ml.rag.chatbot.capability_registry import resolve_capability
    from ml.rag.chatbot.turn_contract import TurnContract

    predicates = measure_basis_predicates(table, [measure])
    assert f"metric = '{metric}'" in predicates and f"unit = '{unit}'" in predicates
    contract = resolve_capability(TurnContract(job="fact", measure_id=measure, geo_grain="country"))
    assert contract.serve_status == "served" and not contract.skip_bq
    assert "ind:methane_emissions" in MEASURES["methane_emissions"].indicators
