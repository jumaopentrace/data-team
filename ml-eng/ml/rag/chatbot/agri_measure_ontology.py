"""Canonical agri measure ontology: aliases → slots → candidate BQ tables.

Aids the SQL reasoner (scoped prompts / fallback plans). Does not replace the LLM.
``resolve_measure()`` is a **hint API** for NL2SQL context — not turn authority.
Turn planning uses intent bundles + job compiler + plan enricher (see intent_bundles.py).
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass, field, fields
from datetime import date
from pathlib import Path
from typing import Any, Literal

import yaml

from ml.rag.chatbot.agri_entities import query_has_crop_or_commodity
from ml.rag.chatbot.mart_indicator_classes import class_for_query, facts_for_classes
from ml.rag.chatbot.query_normalize import indicator_query_text, normalize_query_text
from ml.rag.chatbot.time_resolver import resolve_relative_time, utc_today

RecencyTier = Literal["live", "near_term", "historical_ok", "point_in_time"]
TaskModeName = Literal[
    "clarify",
    "analytical",
    "fact_lookup",
    "briefing",
    "data_export_only",
    "research",
    "chat",
]


@dataclass(frozen=True)
class MeasureSpec:
    id: str
    aliases: tuple[str, ...]
    corpus_domains: tuple[str, ...]
    bq_index_domains: tuple[str, ...]
    candidate_tables: tuple[str, ...]
    filter_hints: str = ""
    crop_required: bool = False
    geography_required: bool = True
    country_is_answer: bool = False
    default_task_mode: TaskModeName = "fact_lookup"
    recency_tier: RecencyTier = "historical_ok"
    companions: tuple[str, ...] = ()
    notes: str = ""
    indicator_classes: tuple[str, ...] = ()
    # Units a document figure for this measure is written in (document_evidence.UNIT_FIGURES).
    # Mirrors the permitted units in docs/reasoning-ontology/vocabulary.ttl; empty for panels.
    figure_units: tuple[str, ...] = ()
    # Reference indicator IDs (vocabulary.ttl; the 214 sub-indicators once their workbook exists).
    indicators: tuple[str, ...] = ()
    # What the rows measure; each table maps its sources' rows to it (table YAML measure_bases).
    basis: str = ""
    # Regexes the request must contain / must not contain for this measure to be chosen.
    requires_words: str = ""
    excludes_words: str = ""


@dataclass(frozen=True)
class MeasureHit:
    measure: MeasureSpec
    score: int
    matched_alias: str = ""
    child_measure_id: str | None = None  # for data_export_panel wrapping


_CATALOGUE = Path(__file__).resolve().parents[1] / "helpers" / "measure_catalogue.yaml"
_TUPLE_FIELDS = frozenset(
    f.name for f in fields(MeasureSpec) if f.name in {
        "aliases", "corpus_domains", "bq_index_domains", "candidate_tables", "companions",
        "indicator_classes", "figure_units", "indicators",
    }
)


def _load_catalogue() -> tuple[dict[str, MeasureSpec], tuple[str, ...]]:
    """Measures and alias priority from helpers/measure_catalogue.yaml."""
    raw = yaml.safe_load(_CATALOGUE.read_text(encoding="utf-8")) or {}
    measures = {
        mid: MeasureSpec(id=mid, **{key: tuple(val) if key in _TUPLE_FIELDS else val for key, val in body.items()})
        for mid, body in (raw.get("measures") or {}).items()
    }
    return measures, tuple(raw.get("priority") or ())


MEASURES, _PRIORITY_IDS = _load_catalogue()

_LIVE_RE = re.compile(
    r"\b(right\s+now|currently|today|this\s+week|latest|lately|recent(?:ly)?)\b",
    re.IGNORECASE,
)
_PANEL_RE = re.compile(
    r"\b("
    r"all\s+african\s+countr(?:y|ies)|"
    r"every\s+african\s+countr(?:y|ies)|"
    r"by\s+african\s+countr(?:y|ies)|"
    r"across\s+(?:all\s+)?african\s+countr(?:y|ies)|"
    r"for\s+all\s+african\s+countr(?:y|ies)|"
    r"african\s+countr(?:y|ies)\s+panel"
    r")\b",
    re.IGNORECASE,
)
_COPY_PANEL_RE = re.compile(
    r"\b("
    r"copy|numbers?\s+only|just\s+(the\s+)?(numbers?|data|table)|"
    r"data\s+only|table\s+of|give\s+me\s+(the\s+)?(numbers?|data)"
    r")\b",
    re.IGNORECASE,
)


def wants_africa_panel(query: str) -> bool:
    """Full ~54-country panel (values per country), not which-country ranking."""
    from ml.rag.chatbot.continental_scope import mentions_african_countries_panel

    return bool(_PANEL_RE.search(query or "")) or mentions_african_countries_panel(query)


def wants_data_export_panel(query: str) -> bool:
    q = query or ""
    return bool(_COPY_PANEL_RE.search(q) or wants_africa_panel(q))


def get_measure(measure_id: str) -> MeasureSpec | None:
    return MEASURES.get(measure_id)


_MEASURE_BIND_SKIP_CACHE: frozenset[str] | None = None
_MEASURE_ALIAS_INFLECTION_ROOTS: frozenset[str] | None = None
_ALLOWED_INFLECTION_SUFFIXES = ("ing", "ed", "es", "s", "er", "tion")
_PRODUCTION_VOLUME_RE = re.compile(
    r"\b(total production|tonnes produced|tons produced|production volume|"
    r"how much was produced|output in tonnes)\b",
    re.IGNORECASE,
)
_PRODUCE_CROP_RE = re.compile(r"\b(produc(?:e|es|tion))\b", re.IGNORECASE)


def query_locks_production(query: str, decomposition: dict[str, Any] | None = None) -> bool:
    """True when the user sentence is crop production (produce/produces/production + crop)."""
    q = (query or "").strip()
    if not q or not _PRODUCE_CROP_RE.search(q):
        return False
    return query_has_crop_or_commodity(q, decomposition)


def _build_measure_bind_skip_cache() -> frozenset[str]:
    tokens: set[str] = set()
    for mid, spec in MEASURES.items():
        if mid:
            tokens.add(mid.lower().strip())
        for alias in spec.aliases:
            text = str(alias).strip().lower()
            if text:
                tokens.add(text)
    return frozenset(tokens)


def measure_bind_skip_tokens(
    *,
    primary_measures: list[str] | None = None,
) -> frozenset[str]:
    """Lowercase tokens that must not become product_name filters (measure ids + aliases)."""
    global _MEASURE_BIND_SKIP_CACHE
    if _MEASURE_BIND_SKIP_CACHE is None:
        _MEASURE_BIND_SKIP_CACHE = _build_measure_bind_skip_cache()
    extra = {
        str(m).strip().lower()
        for m in (primary_measures or [])
        if str(m).strip()
    }
    if not extra:
        return _MEASURE_BIND_SKIP_CACHE
    return _MEASURE_BIND_SKIP_CACHE | frozenset(extra)


def _measure_entity_fuzzy_enabled() -> bool:
    return os.environ.get("RAG_MEASURE_ENTITY_FUZZY", "0").strip().lower() in (
        "1",
        "true",
        "yes",
        "on",
    )


def _build_measure_alias_inflection_roots() -> frozenset[str]:
    roots: set[str] = set()
    for spec in MEASURES.values():
        for alias in spec.aliases:
            text = str(alias).strip().lower()
            if text and " " not in text and "/" not in text and len(text) >= 4:
                roots.add(text)
    return frozenset(roots)


def _measure_alias_inflection_roots() -> frozenset[str]:
    global _MEASURE_ALIAS_INFLECTION_ROOTS
    if _MEASURE_ALIAS_INFLECTION_ROOTS is None:
        _MEASURE_ALIAS_INFLECTION_ROOTS = _build_measure_alias_inflection_roots()
    return _MEASURE_ALIAS_INFLECTION_ROOTS


def _entity_grounded_in_query(entity: str, query: str) -> bool:
    q = (query or "").lower()
    v = str(entity or "").strip().lower()
    if not v or not q:
        return False
    if v in q:
        return True
    return bool(re.search(rf"\b{re.escape(v)}\b", q))


def _entity_matches_inflected_alias(entity_low: str) -> bool:
    for root in _measure_alias_inflection_roots():
        for suffix in _ALLOWED_INFLECTION_SUFFIXES:
            if entity_low == root + suffix:
                return True
            if root.endswith("e") and entity_low == root[:-1] + suffix:
                return True
    return False


def measure_own_tokens(measure_id: str) -> frozenset[str]:
    """Lowercase measure id and aliases for one primary measure."""
    mid = str(measure_id or "").strip().lower()
    tokens: set[str] = set()
    if mid:
        tokens.add(mid)
    spec = MEASURES.get(mid)
    if spec:
        for alias in spec.aliases:
            text = str(alias).strip().lower()
            if text:
                tokens.add(text)
    return frozenset(tokens)


def conflicting_entities_for_measure(primary_measure: str) -> frozenset[str]:
    """Measure tokens that conflict with the primary measure (all others in MEASURES)."""
    own = measure_own_tokens(primary_measure)
    return frozenset(t for t in measure_bind_skip_tokens() if t not in own)


def entity_is_measure_noise(
    entity: str,
    *,
    primary_measures: list[str] | None = None,
    skip_tokens: frozenset[str] | None = None,
    query: str | None = None,
) -> bool:
    """True when entity text is a measure id/alias (exact or multi-word phrase)."""
    low = str(entity or "").strip().lower()
    if not low:
        return True
    skip = skip_tokens if skip_tokens is not None else measure_bind_skip_tokens(
        primary_measures=primary_measures
    )
    if low in skip:
        return True
    for token in skip:
        if " " in token and token in low:
            return True
    if (
        _measure_entity_fuzzy_enabled()
        and query
        and _entity_grounded_in_query(entity, query)
        and _entity_matches_inflected_alias(low)
    ):
        return True
    return False


def conflicting_domain_tags_for_measure(primary_measure: str) -> frozenset[str]:
    """Domain/decomposer tags belonging to non-primary measures."""
    tags: set[str] = set()
    primary = str(primary_measure or "").strip().lower()
    for mid, spec in MEASURES.items():
        if mid == primary:
            continue
        tags.add(mid)
        for alias in spec.aliases:
            text = str(alias).strip().lower()
            if text:
                tags.add(text)
        for tag in spec.corpus_domains + spec.bq_index_domains:
            text = str(tag).strip().lower()
            if text:
                tags.add(text)
    return frozenset(tags)


def _alias_score(query_lower: str, alias: str) -> int:
    a = alias.lower().strip()
    if not a:
        return 0
    if " " in a or "/" in a:
        if a in query_lower:
            return 10 + len(a)
        return 0
    if re.search(rf"\b{re.escape(a)}\b", query_lower):
        return 8 + min(len(a), 12)
    return 0


def _words_match(measure: str, text: str) -> bool:
    """The catalogue's requires_words / excludes_words for this measure.

    "How much fertilizer did Kenya import?" never places the two words side by side.
    """
    spec = MEASURES.get(measure)
    if spec is None:
        return True
    if spec.requires_words and not re.search(spec.requires_words, text, re.IGNORECASE):
        return False
    return not (spec.excludes_words and re.search(spec.excludes_words, text, re.IGNORECASE))


def _productivity_matches(measure: str, text: str) -> bool:
    """Resolve land and labour productivity from the words actually requested."""
    if measure not in ("yield", "labour_productivity") or not re.search(r"\bproductivity\b", text, re.I):
        return True
    labour = bool(re.search(r"\b(?:labou?r productivity|(?:added|output) per worker)\b", text, re.I))
    land = bool(re.search(r"\b(?:yields?|hectare|(?:crop|land) productivity)\b|t/ha", text, re.I))
    land = land or (query_has_crop_or_commodity(text) and not labour)
    return (land if measure == "yield" else labour or not land)


def _alias_spans(query_lower: str, alias: str) -> list[tuple[int, int]]:
    """Where ``alias`` occurs, matched as ``_alias_score`` matches it."""
    a = alias.lower().strip()
    if not a:
        return []
    pattern = re.escape(a) if " " in a or "/" in a else rf"\b{re.escape(a)}\b"
    return [match.span() for match in re.finditer(pattern, query_lower)]


def explicit_measure_ids(query: str) -> list[str]:
    """Measure aliases in the request, excluding domain and companion guesses.

    A word inside a longer phrase another measure names ("cattle" in "how many cattle",
    "population" in "cattle population") is part of that request, not a request of its own.
    """
    text = indicator_query_text(query).lower()
    spans = {mid: [span for alias in MEASURES[mid].aliases for span in _alias_spans(text, alias)] for mid in _PRIORITY_IDS}

    def _inside_another(mid: str) -> bool:
        others = [span for other, found in spans.items() if other != mid for span in found]
        return all(
            any(start <= s and e <= end and end - start > e - s for start, end in others) for s, e in spans[mid]
        )

    return [
        mid for mid in _PRIORITY_IDS
        if spans[mid] and not _inside_another(mid)
        and _productivity_matches(mid, text)
        and _words_match(mid, text)
        and mid not in ("data_export_panel", "investor_best_country")
    ]


def measure_alias_named(measure_id: str, query: str) -> bool:
    """True when one of the measure's aliases occurs in the request, even inside a longer phrase."""
    text = indicator_query_text(query).lower()
    return measure_id in MEASURES and any(_alias_spans(text, alias) for alias in MEASURES[measure_id].aliases)


def _score_measure(
    mid: str,
    *,
    query_lower: str,
    entity_blob: str,
    domain_blob: str,
) -> MeasureHit | None:
    if mid not in MEASURES:
        return None
    if mid in ("data_export_panel", "investor_best_country"):
        return None
    if not _productivity_matches(mid, query_lower):
        return None
    if not _words_match(mid, query_lower):
        return None
    spec = MEASURES[mid]
    score = 0
    matched = ""
    for alias in spec.aliases:
        s = _alias_score(query_lower, alias)
        if s > score:
            score = s
            matched = alias
    for alias in spec.aliases:
        al = alias.lower()
        if al and al in entity_blob:
            score = max(score, 6 + min(len(al), 8))
            matched = matched or alias
    for tag in spec.corpus_domains:
        tl = tag.lower()
        if tl and (tl in domain_blob or tl in query_lower):
            score = max(score, 5)
            matched = matched or tag
        # Partial token overlap for long domain labels — skip for production when only
        # crop-triggered PROD domain would falsely activate production measure.
        if mid == "production":
            continue
        for token in re.findall(r"[a-z]{4,}", tl):
            if token in entity_blob or token in domain_blob or token in query_lower:
                score = max(score, 4)
                matched = matched or tag
                break
    if score <= 0:
        return None
    return MeasureHit(spec, score=score, matched_alias=matched)


def _investor_forced_hit(query_lower: str) -> MeasureHit | None:
    if any(
        phrase in query_lower
        for phrase in (
            "best country for agricultural investment",
            "best african country for agricultural investment",
            "best country for agri investment",
            "agri investment attractiveness",
            "where to invest in agri",
            "where to invest in agriculture",
            "best for agricultural investment",
            "best for agri investment",
        )
    ) or (
        "investment" in query_lower
        and re.search(r"\b(best|which)\b", query_lower)
        and re.search(r"\b(country|countries|african)\b", query_lower)
        and re.search(r"\b(agri|agricultur)", query_lower)
    ):
        return MeasureHit(MEASURES["investor_best_country"], score=100, matched_alias="investment")
    return None


def resolve_measures(
    query: str,
    decomposition: dict[str, Any] | None = None,
    *,
    top_k: int | None = None,
) -> list[MeasureHit]:
    """
    Multi-label measure resolution from query + decomposition entities/domains.

    Returns up to ``top_k`` scored hits (default 3, env ``RAG_MEASURE_TOP_K``).
    Companion measure ids declared on the primary hit are appended when scorable
    or always included at a soft floor score so spines stay multi-domain.
    """
    q = normalize_query_text((query or "").strip())
    if not q:
        return []
    ql = q.lower()
    dec = decomposition if isinstance(decomposition, dict) else {}
    try:
        k = int(top_k) if top_k is not None else int(os.environ.get("RAG_MEASURE_TOP_K", "3") or 3)
    except ValueError:
        k = 3
    k = max(1, min(k, 6))

    forced = _investor_forced_hit(ql)
    if forced is not None:
        return [forced]

    raw_entities = dec.get("entities")
    entities: list[Any] = raw_entities if isinstance(raw_entities, list) else []
    entity_blob = " ".join(str(e).lower() for e in entities)
    raw_domains = dec.get("domains")
    domains: list[Any] = raw_domains if isinstance(raw_domains, list) else []
    domain_blob = " ".join(str(d).lower() for d in domains)

    scored: list[MeasureHit] = []
    for mid in _PRIORITY_IDS:
        hit = _score_measure(mid, query_lower=ql, entity_blob=entity_blob, domain_blob=domain_blob)
        if hit is not None:
            scored.append(hit)
    scored.sort(key=lambda h: (-h.score, _PRIORITY_IDS.index(h.measure.id) if h.measure.id in _PRIORITY_IDS else 99))

    if wants_data_export_panel(q) and scored:
        child = scored[0]
        panel = MEASURES["data_export_panel"]
        return [
            MeasureHit(
                panel,
                score=max(child.score, 20),
                matched_alias="africa panel" if wants_africa_panel(q) else "export panel",
                child_measure_id=child.measure.id,
            )
        ]
    if wants_africa_panel(q) and not scored:
        fallback_id = "yield" if re.search(r"\byields?\b", ql) else "production"
        return [
            MeasureHit(
                MEASURES["data_export_panel"],
                score=15,
                matched_alias="all african countries",
                child_measure_id=fallback_id,
            )
        ]

    primary = scored[:k]
    if not primary:
        return []

    # Attach declared companions of the primary measure (multi-domain spine).
    out: list[MeasureHit] = list(primary)
    seen = {h.measure.id for h in out}
    for companion_id in primary[0].measure.companions:
        if companion_id in seen or companion_id not in MEASURES:
            continue
        c_hit = _score_measure(
            companion_id, query_lower=ql, entity_blob=entity_blob, domain_blob=domain_blob
        )
        if c_hit is None:
            c_hit = MeasureHit(
                MEASURES[companion_id],
                score=3,
                matched_alias=f"companion_of_{primary[0].measure.id}",
            )
        out.append(c_hit)
        seen.add(companion_id)
    if re.search(r"\bhuman development index\b", ql) or re.search(r"\bhdi\b", ql):
        for i, h in enumerate(out):
            if h.measure.id == "hdi":
                boosted = MeasureHit(
                    h.measure,
                    score=max(h.score, 25),
                    matched_alias=h.matched_alias or "human development index",
                )
                out = [boosted] + [x for j, x in enumerate(out) if j != i]
                break
        else:
            hdi_hit = _score_measure(
                "hdi", query_lower=ql, entity_blob=entity_blob, domain_blob=domain_blob
            )
            if hdi_hit is not None:
                out.insert(
                    0,
                    MeasureHit(
                        hdi_hit.measure,
                        score=max(hdi_hit.score, 25),
                        matched_alias="human development index",
                    ),
                )
    return out[: max(k, len(out))]


def measures_are_confusable(a: str, b: str) -> bool:
    """True when two measures share a crop spine or mart do_not_mix tables."""
    left = str(a or "").strip().lower()
    right = str(b or "").strip().lower()
    if not left or not right or left == right:
        return False
    spec_a = MEASURES.get(left)
    spec_b = MEASURES.get(right)
    if not spec_a or not spec_b:
        return False
    if spec_a.crop_required and spec_b.crop_required:
        if set(spec_a.indicator_classes) & set(spec_b.indicator_classes):
            return True
    from ml.rag.chatbot.mart_indicator_classes import do_not_mix_tables

    for table_a in spec_a.candidate_tables:
        for table_b in spec_b.candidate_tables:
            if do_not_mix_tables(table_a, table_b):
                return True
    return False


def disambiguate_primary_measures(
    query: str,
    primary_measures: list[str],
    decomposition: dict[str, Any] | None = None,
) -> list[str]:
    """Promote resolver top measure when it conflicts with declared primary_measures."""
    pm = [str(m).strip().lower() for m in primary_measures if str(m).strip()]
    if not pm:
        return pm
    declared = pm[0]
    dec = decomposition if isinstance(decomposition, dict) else {}
    entity_blob = " ".join(
        str(e) for e in (dec.get("entities") or []) if str(e).strip()
    ).lower()
    query_blob = " ".join(
        str(x)
        for x in (
            dec.get("query"),
            dec.get("original_query"),
            query,
        )
        if str(x).strip()
    ).lower()
    blob = f"{query_blob} {entity_blob}".strip()

    hits = resolve_measures(query or query_blob, dec)
    if not hits:
        return pm
    top = hits[0]
    if top.measure.id == declared:
        return pm
    if top.score < 10:
        return pm
    if not measures_are_confusable(declared, top.measure.id):
        return pm
    if declared in ("production", "prod") and _PRODUCTION_VOLUME_RE.search(blob):
        return pm
    return [top.measure.id] + [m for m in pm[1:] if m != top.measure.id]


def resolve_measure(
    query: str,
    decomposition: dict[str, Any] | None = None,
) -> MeasureHit | None:
    """Best single measure (compatibility wrapper around ``resolve_measures``)."""
    hits = resolve_measures(query, decomposition, top_k=1)
    return hits[0] if hits else None


def effective_tables(hit: MeasureHit) -> list[str]:
    if hit.child_measure_id and hit.child_measure_id in MEASURES:
        return list(MEASURES[hit.child_measure_id].candidate_tables)
    return list(hit.measure.candidate_tables)


def effective_filter_hints(hit: MeasureHit) -> str:
    parts: list[str] = []
    if hit.child_measure_id and hit.child_measure_id in MEASURES:
        child = MEASURES[hit.child_measure_id]
        parts.append(child.filter_hints)
        parts.append(f"child_measure={child.id}")
    parts.append(hit.measure.filter_hints)
    return "; ".join(p for p in parts if p)


def effective_crop_required(hit: MeasureHit) -> bool:
    if hit.child_measure_id and hit.child_measure_id in MEASURES:
        return MEASURES[hit.child_measure_id].crop_required
    return hit.measure.crop_required


def resolve_recency_tier(
    query: str,
    hit: MeasureHit | None,
    *,
    reference_date: date | None = None,
) -> RecencyTier:
    base: RecencyTier = hit.measure.recency_tier if hit else "historical_ok"
    ref = reference_date or utc_today()
    windows = resolve_relative_time(query or "", ref)
    live = bool(windows and not windows[0].strict) or bool(_LIVE_RE.search(query or ""))
    if live:
        if base in ("historical_ok", "point_in_time"):
            return "near_term"
        return "live" if base == "live" else "near_term"
    return base


def reasoner_scope(hit: MeasureHit) -> dict[str, Any]:
    """Shrink reasoner prompt: candidate tables, domains, filters, slot policy."""
    spec = hit.measure
    child = MEASURES.get(hit.child_measure_id or "")
    tables = effective_tables(hit)
    domains = list(spec.bq_index_domains)
    if child:
        domains = list(dict.fromkeys([*child.bq_index_domains, *domains]))
    iclasses = list(spec.indicator_classes)
    if child and child.indicator_classes:
        iclasses = list(dict.fromkeys([*child.indicator_classes, *iclasses]))
    class_tables = facts_for_classes(iclasses) if iclasses else []
    if class_tables:
        tables = list(dict.fromkeys([*tables, *[t for t in class_tables if t.startswith("fct_") or t.startswith("agg_")]]))[:8]
    return {
        "measure_id": spec.id,
        "child_measure_id": hit.child_measure_id,
        "candidate_tables": tables,
        "index_domains": domains,
        "indicator_classes": iclasses,
        "filter_hints": effective_filter_hints(hit),
        "crop_required": effective_crop_required(hit),
        "geography_required": spec.geography_required,
        "country_is_answer": spec.country_is_answer,
        "task_mode": spec.default_task_mode if spec.id != "data_export_panel" else "data_export_only",
        "recency_tier": spec.recency_tier,
        "companions": list(spec.companions),
        "notes": spec.notes or (child.notes if child else ""),
    }


def fallback_plan(
    hit: MeasureHit,
    *,
    query: str,
    decomposition: dict[str, Any],
    known_tables: set[str],
    task_mode: str = "fact_lookup",
) -> dict[str, Any] | None:
    """Last-resort forced plan from MeasureSpec after reasoner retries fail."""
    from ml.rag.chatbot.bq_table_schema_yaml import compile_intent_for_table, pack_mart_table_hints

    tables = [t for t in effective_tables(hit) if t in known_tables]
    if not tables and hit.measure.candidate_tables:
        return None
    if not tables:
        # Corpus-only measures: skip BQ honestly.
        return {
            "selected_tables": [],
            "query_intents": [],
            "skip_bq": True,
            "rationale": f"ontology_fallback_corpus_only_{hit.measure.id}",
            "measure_id": hit.measure.id,
            "task_mode": task_mode,
        }

    raw_geo = decomposition.get("geography")
    geo: list[Any] = raw_geo if isinstance(raw_geo, list) else []
    countries = [str(g).strip() for g in geo if str(g).strip()]
    africa_panel = bool(decomposition.get("africa_panel")) or wants_africa_panel(query)
    africa_default = bool(decomposition.get("africa_default"))
    if africa_panel or (hit.measure.country_is_answer and not countries):
        geo_filter = "Africa continental panel GROUP BY country_iso3 (~54 countries)"
    elif countries:
        geo_filter = f"country_iso3 in ({', '.join(countries[:16])})"
    else:
        geo_filter = "geography from question"

    ts = str(decomposition.get("time_start") or "")[:10]
    te = str(decomposition.get("time_end") or "")[:10]
    year_hint = (te or ts or "")[:4] or "year from question"
    raw_entities = decomposition.get("entities")
    entities: list[Any] = raw_entities if isinstance(raw_entities, list) else []
    item_hint = ", ".join(str(e).strip() for e in entities[:4] if str(e).strip()) or "entity from question"
    hints = effective_filter_hints(hit)
    primary = tables[0]

    multi_country = africa_panel or africa_default or hit.measure.country_is_answer or len(countries) != 1

    intents: list[dict[str, Any]] = [
        compile_intent_for_table(
            primary,
            measure_id=hit.measure.id,
            query=query,
            geo_labels=countries,
            year_hint=year_hint,
            multi_country=multi_country,
            africa_panel=africa_panel or africa_default,
            time_start=ts,
            time_end=te,
            extra_filters=hints,
        )
    ]
    intents[0]["goal"] = f"{hit.measure.id} fact/rank for asked scope"
    intents[0]["notes"] = f"ontology_fallback_{hit.measure.id}"
    intents[0]["filters"] = f"{hints}; {intents[0]['filters']}"

    # Multi-signal investor / analytical composite.
    if hit.measure.id == "investor_best_country":
        intents = []
        for tid in tables[:6]:
            extra = hints
            intent = compile_intent_for_table(
                tid,
                measure_id=hit.measure.id,
                query=query,
                geo_labels=countries,
                year_hint=year_hint,
                multi_country=True,
                africa_panel=africa_panel or africa_default,
                time_start=ts,
                time_end=te,
                extra_filters=extra,
            )
            intent["goal"] = f"Investment signal from {tid}"
            intent["notes"] = f"ontology_fallback_investor_{tid}"
            intent["filters"] = f"{extra}; recent years; {intent['filters']}"
            intents.append(intent)

    # FEWS / IPC food security — spine + cross-domain companions (not production-only pad).
    if hit.measure.id == "food_security_ipc":
        ordered = [
            "fct_food_security",
            "fct_prices",
            "fct_production",
            "fct_household",
        ]
        ordered_present = [t for t in ordered if t in tables] or tables[:6]
        intents = []
        for tid in ordered_present:
            extra = hints
            if tid == "fct_prices":
                extra = f"{hints}; price_source='fews'"
            elif tid == "fct_production":
                extra = f"{hints}; production_grain='physical'"
            elif tid == "fct_food_security":
                extra = f"{hints}; measure_type='population'"
            intent = compile_intent_for_table(
                tid,
                measure_id=hit.measure.id,
                query=query,
                geo_labels=countries,
                year_hint=year_hint,
                multi_country=africa_default or africa_panel or len(countries) != 1,
                africa_panel=africa_panel or africa_default,
                time_start=ts,
                time_end=te,
                extra_filters=extra,
            )
            intent["goal"] = f"Food security signal from {tid}"
            intent["notes"] = f"ontology_fallback_food_security_{tid}"
            intents.append(intent)
        tables = ordered_present

    if task_mode == "data_export_only" or hit.measure.id == "data_export_panel":
        export_intent = compile_intent_for_table(
            primary,
            measure_id=hit.measure.id,
            query=query,
            geo_labels=countries,
            year_hint=year_hint,
            multi_country=multi_country,
            africa_panel=africa_panel or africa_default,
            time_start=ts,
            time_end=te,
            extra_filters=hints,
        )
        export_intent["goal"] = "Tabular multi-row export / full panel"
        export_intent["notes"] = "ontology_fallback_export"
        export_intent["pattern"] = "time_series"
        export_intent["order_by"] = "year ASC"
        export_intent["filters"] = f"{hints}; {export_intent['filters']}"
        intents.append(export_intent)

    selected = tables[:6]
    plan: dict[str, Any] = {
        "selected_tables": selected,
        "query_intents": intents,
        "skip_bq": False,
        "rationale": f"ontology_fallback_{hit.measure.id}",
        "measure_id": hit.measure.id,
        "child_measure_id": hit.child_measure_id,
        "task_mode": task_mode,
        "max_sql_queries": max(3, len(intents)),
    }
    terms = [query[:80], item_hint, *countries[:5], hit.measure.id]
    packed, hints_truncated = pack_mart_table_hints(selected, query_terms=terms)
    plan["table_hints"] = packed
    plan["index_truncated"] = False
    plan["hints_truncated"] = hints_truncated
    return plan


def decompose_measure_vocabulary(*, max_measures: int = 16) -> str:
    """Compact measure id + alias list for decompose LLM prompts."""
    # Include production in the capped prompt without changing alias match priority.
    prompt_ids = ("production", *(mid for mid in _PRIORITY_IDS if mid != "production"))
    lines: list[str] = []
    count = 0
    for mid in prompt_ids:
        if count >= max_measures:
            break
        spec = MEASURES.get(mid)
        if spec is None:
            continue
        aliases = [str(a).strip() for a in spec.aliases[:4] if str(a).strip()]
        alias_csv = ", ".join(aliases) if aliases else mid
        lines.append(f"- {mid}: {alias_csv}")
        count += 1
    return "\n".join(lines) if lines else "- production: production, output"


__all__ = [
    "MEASURES",
    "MeasureHit",
    "MeasureSpec",
    "decompose_measure_vocabulary",
    "effective_crop_required",
    "effective_filter_hints",
    "effective_tables",
    "fallback_plan",
    "get_measure",
    "conflicting_domain_tags_for_measure",
    "conflicting_entities_for_measure",
    "disambiguate_primary_measures",
    "entity_is_measure_noise",
    "query_locks_production",
    "measure_bind_skip_tokens",
    "measure_own_tokens",
    "measures_are_confusable",
    "reasoner_scope",
    "resolve_measure",
    "resolve_measures",
    "resolve_recency_tier",
    "wants_africa_panel",
    "wants_data_export_panel",
]
