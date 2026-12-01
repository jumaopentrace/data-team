"""FS engine: food security IPC and household FIES."""
from __future__ import annotations

from typing import Any

from ml.rag.chatbot.class_engines.base import ClassEngine, EngineResult
from ml.rag.chatbot.class_engines.shared import bind_value_hits, build_planned_multi_table_result
from ml.rag.chatbot.class_table_router import select_table_plans
from ml.rag.chatbot.intent_bundles import match_intent_bundles
from ml.rag.chatbot.schema_card import load_schema_card
from ml.rag.chatbot.value_index import resolve_geography_iso3


class FsEngine(ClassEngine):
    class_code = "FS"

    def run_plan(
        self,
        query: str,
        *,
        facets: dict[str, Any],
        card: dict[str, Any] | None = None,
    ) -> EngineResult:
        card = card or load_schema_card("FS") or {}
        bundles = match_intent_bundles(query, facets)
        geography = facets.get("geography") if isinstance(facets.get("geography"), list) else []
        expanded = facets.get("expanded_regions") if isinstance(facets.get("expanded_regions"), list) else None
        iso_list = resolve_geography_iso3(query, geography=geography, expanded_regions=expanded)
        if not iso_list:
            return EngineResult(
                class_code="FS",
                status="planner_error",
                table_id="",
                sql=None,
                caveats=["missing_geography"],
            )

        plans = select_table_plans(
            "FS",
            query=query,
            facets=facets,
            bundles=bundles,
            card=card,
            iso_list=iso_list,
        )
        if not plans:
            return EngineResult(
                class_code="FS",
                status="planner_error",
                table_id=str(card.get("default_table") or "fct_food_security"),
                sql=None,
                caveats=["no_table_plans"],
                value_hits={"country_iso3": iso_list},
            )

        hits = bind_value_hits(card, query=query, facets=facets)
        hits["country_iso3"] = iso_list

        return build_planned_multi_table_result(
            class_code="FS",
            plans=plans,
            query=query,
            facets=facets,
            card=card,
            value_hits=hits,
            iso_list=iso_list,
            measure_id="food_security",
        )


__all__ = ["FsEngine"]
