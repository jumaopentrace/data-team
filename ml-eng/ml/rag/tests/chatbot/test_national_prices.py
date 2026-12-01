"""National prices come from fct_prices, grouped by unit and currency, never from the rollup.

docs/plans/reasoning-ontology-coverage.md, slice A4 step 1 (MKT). agg_prices_country_month
averages fct_prices.value across units and currencies and counts rows as markets, so it
cannot state the basket, unit or currency the price rule requires.
"""
from __future__ import annotations

import pytest

from ml.rag.chatbot.agri_measure_ontology import MEASURES
from ml.rag.chatbot.bq_context_enrich import _price_measure_label
from ml.rag.chatbot.class_table_router import select_table_plans
from ml.rag.chatbot.mart_indicator_classes import companion_facts_for_class, facts_for_class
from ml.rag.chatbot.retrieval_contract import choose_agg_vs_fact
from ml.rag.chatbot.schema_card import load_schema_card

ROLLUP = "agg_prices_country_month"


@pytest.mark.parametrize(
    "query",
    [
        "What was the national average price of maize in Kenya in 2023?",
        "National retail maize prices by month in Nigeria",
        "Compare maize prices in Kenya and Uganda",
    ],
)
def test_national_price_questions_plan_fct_prices(query: str) -> None:
    plans = select_table_plans(
        "PRC", query=query, facets={"geography": ["Kenya"]}, bundles=(),
        card=load_schema_card("PRC") or {}, iso_list=["KEN"],
    )
    assert [plan.table_id for plan in plans][:1] == ["fct_prices"]
    assert ROLLUP not in {plan.table_id for plan in plans}
    routed = choose_agg_vs_fact("fct_prices", query=query, multi_country=False, year_hint="2023", single_country=True)
    assert routed == "fct_prices"


def test_no_measure_or_class_routes_to_the_rollup() -> None:
    assert all(ROLLUP not in spec.candidate_tables for spec in MEASURES.values())
    card = load_schema_card("PRC") or {}
    assert ROLLUP not in (card.get("tables") or [])
    assert ROLLUP not in facts_for_class("PRC") + companion_facts_for_class("PRC")


@pytest.mark.parametrize(
    ("row", "label"),
    [
        ({"price_type": "Retail", "product_name": "Maize", "market_count": 14},
         "Retail market price for Maize (unweighted mean of 14 markets)"),
        ({"price_type": "Retail", "product_name": "Maize", "market_count": 1},
         "Retail market price for Maize (1 market)"),
        ({"price_type": "Retail", "product_name": "Maize", "market_name": "Nairobi", "market_count": 1},
         "Retail market price for Maize at Nairobi"),
        ({"price_type": "Wholesale", "product_name": "Maize"}, "Wholesale market price for Maize"),
    ],
)
def test_an_averaged_price_states_its_market_basis(row: dict, label: str) -> None:
    assert _price_measure_label(row) == label
