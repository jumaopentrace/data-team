"""Application rates (doses) verify only against a passage with the same number and unit.

docs/plans/reasoning-ontology-coverage.md, slice C2. A dose is a number or range with a
mass or volume unit applied per area, plant or litre: "50 kg/ha", "100-150 kg of DAP per
hectare", "2 L per acre", "5 ml per litre of water".
"""
from __future__ import annotations

import re

_NUM = r"\d+(?:[.,]\d+)*"
_AMOUNT_UNITS: dict[str, str] = {
    "kg": "kg", "kgs": "kg", "kilogram": "kg", "kilograms": "kg",
    "g": "g", "gram": "g", "grams": "g",
    "t": "t", "tonne": "t", "tonnes": "t", "ton": "t", "tons": "t",
    "l": "l", "litre": "l", "litres": "l", "liter": "l", "liters": "l",
    "ml": "ml", "millilitre": "ml", "millilitres": "ml", "milliliter": "ml", "milliliters": "ml",
    "bag": "bag", "bags": "bag",
}
_BASES: dict[str, str] = {
    "ha": "ha", "hectare": "ha", "hectares": "ha",
    "acre": "acre", "acres": "acre",
    "plant": "plant", "plants": "plant", "hill": "plant", "hills": "plant",
    "stand": "plant", "stands": "plant", "tree": "plant", "trees": "plant",
    "m2": "m2", "m²": "m2",
    "l": "l", "litre": "l", "litres": "l", "liter": "l", "liters": "l",
}


def _alternation(words: dict[str, str]) -> str:
    return "|".join(sorted((re.escape(w) for w in words), key=len, reverse=True))


_DOSE_RE = re.compile(
    rf"(?P<low>{_NUM})(?:\s*(?:-|–|—|to)\s*(?P<high>{_NUM}))?\s*"
    rf"(?P<unit>{_alternation(_AMOUNT_UNITS)})\b"
    r"(?:\s+(?:of\s+)?[A-Za-z][\w-]*){0,3}?"
    r"\s*(?:/|\bper\b|\ban?\b|\beach\b)\s*"
    rf"(?P<base>{_alternation(_BASES)})(?![\w²])",
    re.IGNORECASE,
)


def _value(raw: str) -> tuple[float, int]:
    """The number and how many decimals it was written with."""
    if re.fullmatch(r"\d{1,3}(?:,\d{3})+(?:\.\d+)?", raw):
        raw = raw.replace(",", "")
    raw = raw.replace(",", ".")
    return float(raw), len(raw.split(".")[1]) if "." in raw else 0


def doses(text: str) -> list[tuple[str, tuple[tuple[float, int], ...]]]:
    """Each dose in ``text`` as (unit per base, its numbers with their written decimals)."""
    out: list[tuple[str, tuple[tuple[float, int], ...]]] = []
    for m in _DOSE_RE.finditer(text or ""):
        unit = f"{_AMOUNT_UNITS[m['unit'].lower()]}/{_BASES[m['base'].lower()]}"
        values = tuple(_value(v) for v in (m["low"], m["high"]) if v)
        out.append((unit, values))
    return out


def dose_grounded(statement: str, passages: list[str]) -> bool:
    """True when every dose in the statement appears, same unit and number, in a passage.

    A statement may round a passage's number to the decimals it writes ("1.8" for "1.83").
    """
    found: dict[str, list[float]] = {}
    for passage in passages:
        for unit, values in doses(passage):
            found.setdefault(unit, []).extend(value for value, _ in values)
    return all(
        any(round(seen, decimals) == value for seen in found.get(unit, []))
        for unit, values in doses(statement)
        for value, decimals in values
    )


__all__ = ["dose_grounded", "doses"]
