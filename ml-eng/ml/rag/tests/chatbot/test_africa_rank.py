"""Africa-wide production rankings: by total primary crop output and per crop."""
from __future__ import annotations

from ml.rag.chatbot.africa_rank import (
    crop_leaders_sql,
    named_crop_ranking_sql,
    plan_africa_production_rank,
    total_ranking_sql,
)
from ml.rag.chatbot.bq_sql_validate import referenced_tables, validate_sql_table_allowlist
from ml.rag.chatbot.sql_ast_validate import parse_select
from ml.rag.chatbot.turn_contract import FactRequirement, TurnContract

_ALLOWED = {"agg_production_country_year", "dim_product", "dim_source"}


def _turn() -> TurnContract:
    return TurnContract(job="rank", geo_grain="africa", measure_id="production",
                        facts=[FactRequirement("production", question="Which African country produces the most food?")])


def test_a_general_request_is_answered_by_total_and_per_crop() -> None:
    plan = plan_africa_production_rank(_turn(), query="Which African country produces the most food?",
                                       facets={"entities": ["agriculture"], "expanded_regions": ["africa"]})
    assert plan is not None and plan["sql_source"] == "engine"
    total, leaders = plan["bq_sql_queries"]
    # Aggregates (CPC F...) and livestock are outside CPC division 01.
    assert "cpcv2 LIKE \"'01%\"" in total and "GROUP BY country_iso3, country_name, year, source_key" in total
    # Shares and leaders are taken within one source.
    assert "PARTITION BY c.product_name, c.source_key" in leaders and "africa_share_pct" in leaders


def test_a_named_crop_ranks_countries_for_that_crop() -> None:
    plan = plan_africa_production_rank(_turn(), query="Which country produces the most yam in Africa?",
                                       facets={"entities": ["yam"], "expanded_regions": ["africa"]})
    assert plan["ranking_products"] == ["Yams"]
    assert plan["bq_sql_queries"] == [named_crop_ranking_sql(["Yams"], None)]


def test_a_named_country_is_not_a_continental_ranking() -> None:
    turn = _turn()
    turn.geo = ["Nigeria"]
    assert plan_africa_production_rank(turn, query="most food in Nigeria", facets={}) is None


def test_ranking_sql_passes_the_gates_and_ctes_are_not_tables() -> None:
    for sql in (total_ranking_sql(None), crop_leaders_sql(2022), named_crop_ranking_sql(["Yams"], None)):
        root, err = parse_select(sql)
        assert root is not None, err
        assert referenced_tables(sql) <= _ALLOWED
        assert validate_sql_table_allowlist(sql, _ALLOWED) is None
    assert "f.year = 2022" in crop_leaders_sql(2022)
