"""Verified price report: price series plus the staple production that came back with them."""

from __future__ import annotations

from typing import Any

from ml.rag.chatbot.generator import drop_contradicted_growth, drop_restated_figures
from ml.rag.chatbot.price_list_answer import (
    production_comparison,
    production_growth_leader,
    render_verified_price_report,
)


def _price(source_id: int) -> tuple[int, dict[str, Any]]:
    row = {
        "country_iso3": "NGA", "requested_product": "Maize", "product_name": "Maize (white)",
        "currency": "NGN", "unit": "KG", "annual_prices": "2015: 100.00; 2016: 150.00",
        "first_year": 2015, "year": 2016, "change_pct": 50.0, "latest_date": "2016-12-01",
    }
    return source_id, {"metadata": {"price_report": True, "raw_row": row}}


def _production(source_id: int, product: str, year: int, value: float) -> tuple[int, dict[str, Any]]:
    return source_id, {"metadata": {
        "table_id": "agg_production_country_year",
        "raw_row": {"value": value, "year": year, "product_name": product, "country_name": "Nigeria"},
        "value_semantics": {"measure_label": "production qty", "unit": "t"},
    }}


def test_report_without_production_is_unchanged() -> None:
    report = render_verified_price_report([_price(1)], start="2015-01-01", end="2016-12-31")
    assert report.startswith("Food-price changes, 2015–2016")
    assert "Staple production" not in report


def test_report_renders_production_beside_prices() -> None:
    sources = [
        _price(1),
        _production(2, "Maize (corn)", 2015, 10_000_000),
        _production(3, "Maize (corn)", 2016, 11_000_000),
        _production(4, "Yams", 2016, 50_000_000),
    ]
    report = render_verified_price_report(sources, start="2015-01-01", end="2016-12-31")
    assert report.startswith("Food prices and production, 2015–2016")
    assert "| Maize (corn) [2] | t | 10,000,000 | 11,000,000 | +10.00% (2015–2016) |" in report
    assert "| Yams [4] | t | — | 50,000,000 | — |" in report


def test_narrative_drops_restated_table_figures_and_keeps_analysis() -> None:
    tables = "| Yam [1] | NGN KG | 298.13 | 3,167.98 | +962.62% (2015–2026) |\n| Yams [2] | t | 44,103,900 | 65,322,032 | +48.11% |"
    prose = "\n".join([
        "## Staple Food Prices",
        "- Yam prices changed by +962.62% (2015–2026) [1].",
        "",
        "## Production",
        "Yam output rose 48.11% [2]. Prices rose about 20 times faster than output [1][2].",
        "",
        "## Drivers",
        "- A weaker naira raised import costs [69].",
        "Rice cost 82,000 naira per bag in 2026, up from 55,000 [69].",
    ])
    out = drop_restated_figures(prose, tables, document_ids={69})
    assert "962.62" not in out and "48.11" not in out
    assert "## Staple Food Prices" not in out
    assert "## Production\nPrices rose about 20 times faster than output [1][2]." in out
    assert "- A weaker naira raised import costs [69]." in out
    assert "82,000 naira" in out


def test_narrative_filter_keeps_abbreviations_bold_text_and_tables_whole() -> None:
    tables = "| Rice [17] | t | 641,492 | 1,721,200 | +168.31% (2015–2024) |"
    prose = "\n".join([
        "**Production vs. Prices:** Rice output rose 168.31% [17]. Prices still rose, e.g. after the cedi fell [137].",
        "Rice output rose 168.31% (2015–2024) [17].",
        "| Metric | Nigeria | Ghana |",
        "|---|---|---|",
        "| Rice output change | 20.55% | 168.31% |",
    ])
    out = drop_restated_figures(prose, tables, document_ids={137})
    assert out.splitlines()[0] == "**Production vs. Prices:** Prices still rose, e.g. after the cedi fell [137]."
    assert "Rice output rose 168.31% (2015–2024) [17]." not in out
    assert "| Rice output change | 20.55% | 168.31% |" in out


def test_bold_label_goes_when_all_its_sentences_restate_the_tables() -> None:
    tables = "| Rice [17] | t | 641,492 | 1,721,200 | +168.31% (2015–2024) |"
    out = drop_restated_figures("**Ghana:** Rice output rose 168.31% [17].\nOutput grew [137].", tables, {137})
    assert out == "Output grew [137]."


def test_back_reference_goes_with_the_sentence_it_points_to() -> None:
    tables = "| Rice [17] | t | 641,492 | 1,721,200 | +168.31% (2015–2024) |"
    prose = "Rice output rose 168.31% [17]. This suggests supply gains were not enough.\nIt was cited by FAO [137]."
    assert drop_restated_figures(prose, tables, {137}) == "It was cited by FAO [137]."


def _two_country_production() -> list[tuple[int, dict[str, Any]]]:
    rows = [("Nigeria", "Maize (corn)", 100, 117), ("Ghana", "Maize (corn)", 100, 224),
            ("Nigeria", "Rice", 100, 121), ("Ghana", "Rice", 100, 268)]
    sources = []
    for index, (country, product, first, last) in enumerate(rows):
        for year, value in ((2015, first), (2024, last)):
            source_id, item = _production(len(sources) + 10, product, year, value)
            item["metadata"]["raw_row"]["country_name"] = country
            sources.append((source_id, item))
    return sources


def test_production_comparison_names_the_faster_country_per_staple() -> None:
    sources = _two_country_production()
    assert production_growth_leader(sources) == "Ghana"
    assert production_comparison(sources) == (
        "Production grew faster in Ghana for 2 of 2 staples: "
        "Maize (corn), 2015–2024 (Ghana +124% vs Nigeria +17%); Rice, 2015–2024 (Ghana +168% vs Nigeria +21%)."
    )


def test_countries_are_compared_over_the_same_years() -> None:
    # Ghana's series starts in 2020; Nigeria's longer 2015 baseline must not enter the comparison.
    sources = []
    for country, values in (("Nigeria", {2015: 100, 2020: 200, 2024: 220}), ("Ghana", {2020: 100, 2024: 150})):
        for year, value in values.items():
            source_id, item = _production(len(sources) + 10, "Rice", year, value)
            item["metadata"]["raw_row"]["country_name"] = country
            sources.append((source_id, item))
    assert production_comparison(sources) == (
        "Production grew faster in Ghana for 1 of 1 staples: Rice, 2020–2024 (Ghana +50% vs Nigeria +10%)."
    )


def test_countries_without_a_shared_window_name_no_leader() -> None:
    sources = []
    for country, values in (("Nigeria", {2015: 100, 2018: 120}), ("Ghana", {2020: 100, 2024: 150})):
        for year, value in values.items():
            source_id, item = _production(len(sources) + 10, "Rice", year, value)
            item["metadata"]["raw_row"]["country_name"] = country
            sources.append((source_id, item))
    assert production_growth_leader(sources) == ""
    assert production_comparison(sources) == ""


def test_growth_is_compared_within_one_source() -> None:
    sources = []
    for country, source, values in (
        ("Nigeria", "FAOSTAT", {2015: 100, 2024: 120}),
        ("Ghana", "FEWS NET", {2015: 100, 2024: 300}),
    ):
        for year, value in values.items():
            source_id, item = _production(len(sources) + 10, "Rice", year, value)
            item["metadata"]["raw_row"].update(country_name=country, organisation_name=source)
            sources.append((source_id, item))
    # Each source covers one country, so no like-for-like comparison exists.
    assert production_growth_leader(sources) == ""


def test_growth_claims_that_contradict_the_tables_are_dropped() -> None:
    prose = "\n".join([
        "**Implications:** Despite higher production growth in Nigeria, prices rose. Ghana's programs helped [137].",
        "Nigeria's output grew faster than Ghana's.",
        "Despite Ghana's output growing faster, prices still rose.",
        "Ghana recorded stronger production growth [19].",
    ])
    out = drop_contradicted_growth(prose, "Ghana", {"Ghana", "Nigeria"})
    assert out.splitlines() == [
        "**Implications:** Ghana's programs helped [137].",
        "Despite Ghana's output growing faster, prices still rose.",
        "Ghana recorded stronger production growth [19].",
    ]
