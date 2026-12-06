"""What Ask ADZA answers, judged by the decomposer against the OpenTrace catalogue.

- agriculture: African agriculture and food systems, including every category and
  sub-indicator of the Continental OTA Dashboard. Answered in full, in any format.
- economy: the wider African economy or society without an agricultural subject.
  Answered through its influence on agriculture, since users often start broad.
- out_of_scope: anything outside Africa or outside agriculture and the economy.
  Not answered.
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import yaml

CATALOGUE_PATH = Path(__file__).resolve().parents[1] / "helpers" / "ota_scope_catalogue.yaml"
SCOPE_ALLOWED = ("agriculture", "economy", "out_of_scope")

ECONOMY_ADDENDUM = (
    "\n\nThe question is about the wider economy. Answer it through its influence on African "
    "agriculture and food systems: farm incomes, food prices, input costs, trade and rural livelihoods. "
    "Keep any general economic background brief, and close by suggesting one agricultural follow-up question."
)


@lru_cache(maxsize=1)
def catalogue_categories() -> list[dict]:
    return yaml.safe_load(CATALOGUE_PATH.read_text(encoding="utf-8"))["categories"]


def scope_prompt_block() -> str:
    catalogue = "\n".join(
        f"- {cat['name']}: {'; '.join(cat['indicators'])}" for cat in catalogue_categories()
    )
    return (
        f"topic_scope must be EXACTLY one of: {', '.join(SCOPE_ALLOWED)}\n"
        "  - agriculture: African agriculture and food systems, including anything in the OpenTrace "
        "catalogue below and any crop, livestock, fisheries or forestry value chain. A country's greenhouse "
        "gas emissions (methane, nitrous oxide, CO2 equivalent) are agriculture even when no farming word is "
        "used, since agriculture and land use are their main African source. An agricultural "
        "question asked in a creative format (for example as a poem) is agriculture.\n"
        "  - economy: the African economy, society or governance with no agricultural subject, for example "
        "inflation, exchange rates, GDP, jobs, budgets, elections or national leaders.\n"
        "  - out_of_scope: everything else, including places outside Africa with no African subject; "
        "technology, science, health, entertainment, sport, travel, shopping and personal requests; general "
        "knowledge; and creative writing whose subject is not agriculture.\n"
        "  Judge the subject, not the wording or language. Use the conversation summary for short follow-ups.\n"
        f"OpenTrace catalogue (category: sub-indicators):\n{catalogue}"
    )


def normalize_scope(value: object) -> str:
    scope = str(value or "").strip().lower()
    return scope if scope in SCOPE_ALLOWED else ""


__all__ = [
    "ECONOMY_ADDENDUM",
    "SCOPE_ALLOWED",
    "catalogue_categories",
    "normalize_scope",
    "scope_prompt_block",
]
