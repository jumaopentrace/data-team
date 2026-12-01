"""Africa-wide production rankings: which countries produce the most, in total and per crop.

FAOSTAT stores no "food" total, and its aggregate items ("Cereals, primary",
"Roots and Tubers, Total") carry CPC codes beginning with ``F``. Summing every item
would count each crop twice, and livestock items mix units. A total therefore means
primary crop output: products in CPC division 01, in tonnes, for one year.
Totals, shares and leaders are computed within one source: different sources are
separate series and are never added together.
"""
from __future__ import annotations

from typing import Any

from ml.rag.chatbot.bq_mart_sql import mart_table_fqn
from ml.rag.chatbot.bq_table_schema_yaml import match_product_samples
from ml.rag.chatbot.continental_scope import decomposition_has_africa_scope
from ml.rag.chatbot.sql_ast_validate import string_literal
from ml.rag.chatbot.turn_contract import TurnContract

TABLE = "agg_production_country_year"
COUNTRIES_SHOWN = 10
CROPS_SHOWN = 10
TOTAL_DEFINITION = "primary crop production (FAOSTAT, CPC division 01 crops, tonnes)"


def _ranking_year(turn: TurnContract) -> int | None:
    """An explicitly requested single year; otherwise the newest year in the table."""
    windows = [w for w in turn.time_spec.windows if w.strict and not w.forecast]
    if len(windows) == 1 and windows[0].start.year == windows[0].end.year:
        return windows[0].start.year
    return None


def _crop_rows(products: list[str], year: int | None) -> str:
    fact, product, source = mart_table_fqn(TABLE), mart_table_fqn("dim_product"), mart_table_fqn("dim_source")
    year_sql = str(year) if year else f"(SELECT MAX(year) FROM {fact})"
    members = (f"p.product_name IN ({', '.join(string_literal(p) for p in products)})" if products
               else "p.cpcv2 LIKE \"'01%\"")
    return (
        f"crops AS (SELECT f.country_iso3, f.country_name, f.year, p.product_name, f.production_qty, "
        f"f.source_key, s.organisation_name FROM {fact} AS f JOIN {product} AS p ON p.product_key = f.product_key "
        f"LEFT JOIN {source} AS s ON s.source_key = f.source_key "
        f"WHERE {members} AND f.year = {year_sql} AND f.production_qty > 0)"
    )


def total_ranking_sql(year: int | None) -> str:
    return (
        f"WITH {_crop_rows([], year)} SELECT country_iso3, country_name, year, organisation_name, "
        f"{string_literal('Total ' + TOTAL_DEFINITION)} AS indicator, SUM(production_qty) AS value, 't' AS unit, "
        f"COUNT(DISTINCT product_name) AS crop_count FROM crops GROUP BY country_iso3, country_name, year, "
        f"source_key, organisation_name "
        f"ORDER BY value DESC LIMIT {COUNTRIES_SHOWN}"
    )


def crop_leaders_sql(year: int | None) -> str:
    """The leading country for each of the continent's largest crops, with its share of Africa."""
    return (
        f"WITH {_crop_rows([], year)}, top_crops AS (SELECT product_name, source_key, "
        f"SUM(production_qty) AS africa_total FROM crops GROUP BY product_name, source_key "
        f"ORDER BY africa_total DESC LIMIT {CROPS_SHOWN}) "
        f"SELECT c.product_name, c.country_iso3, c.country_name, c.year, c.organisation_name, "
        f"c.production_qty AS value, 't' AS unit, ROUND(c.production_qty / t.africa_total * 100, 1) AS africa_share_pct "
        f"FROM crops AS c JOIN top_crops AS t ON t.product_name = c.product_name AND t.source_key = c.source_key "
        f"QUALIFY ROW_NUMBER() OVER (PARTITION BY c.product_name, c.source_key ORDER BY c.production_qty DESC) = 1 "
        f"ORDER BY t.africa_total DESC"
    )


def named_crop_ranking_sql(products: list[str], year: int | None) -> str:
    """The leading countries for each named crop."""
    return (
        f"WITH {_crop_rows(products, year)} SELECT product_name, country_iso3, country_name, year, "
        f"organisation_name, production_qty AS value, 't' AS unit, "
        f"ROUND(production_qty / SUM(production_qty) OVER (PARTITION BY product_name, source_key) * 100, 1) "
        f"AS africa_share_pct FROM crops "
        f"QUALIFY ROW_NUMBER() OVER (PARTITION BY product_name, source_key ORDER BY production_qty DESC) "
        f"<= {COUNTRIES_SHOWN} ORDER BY product_name, value DESC"
    )


def plan_africa_production_rank(turn: TurnContract, *, query: str, facets: dict[str, Any]) -> dict[str, Any] | None:
    """Rank African countries by production when no country was named."""
    measures = {fact.measure_id for fact in turn.facts} or {turn.measure_id}
    if turn.job != "rank" or measures != {"production"} or turn.geo:
        return None
    if not (turn.geo_grain == "africa" or decomposition_has_africa_scope(facets)):
        return None
    entities = " ".join(str(e) for e in facets.get("entities") or [])
    products = match_product_samples(TABLE, query) or match_product_samples(TABLE, entities)
    year = _ranking_year(turn)
    if products:
        queries = [named_crop_ranking_sql(products, year)]
    else:
        # A general request ("most food", "most crops") is answered both ways.
        queries = [total_ranking_sql(year), crop_leaders_sql(year)]
    return {
        "selected_tables": [TABLE],
        "bq_sql_queries": queries,
        "sql_source": "engine",
        "rationale": "africa_production_rank",
        "ranking_products": products,
        "ranking_definition": "" if products else TOTAL_DEFINITION,
        "max_sql_queries": len(queries),
        "nl2sql_fallback": False,
        "skip_bq": False,
        "query_intents": [],
    }


__all__ = [
    "TOTAL_DEFINITION",
    "crop_leaders_sql",
    "named_crop_ranking_sql",
    "plan_africa_production_rank",
    "total_ranking_sql",
]
