"""Parsed BigQuery SQL checks: read-only single SELECT, permitted functions, scoped columns.

Every check works on the sqlglot AST, so table aliases, CTE names and derived-table
outputs are resolved by scope instead of being mistaken for column names.
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

import sqlglot
from sqlglot import exp
from sqlglot.errors import ParseError
from sqlglot.optimizer.scope import Scope, traverse_scope

_DIALECT = "bigquery"

_FORBIDDEN_NODES: tuple[type[exp.Expression], ...] = (
    exp.Insert,
    exp.Update,
    exp.Delete,
    exp.Merge,
    exp.Create,
    exp.Drop,
    exp.Alter,
    exp.Command,
    exp.Export,
    exp.Into,
)
_FORBIDDEN_FUNCS: tuple[type[exp.Expression], ...] = (
    exp.Predict,
    exp.SessionUser,
)
# Functions sqlglot does not model for BigQuery and that are safe in read-only analytics.
_ANONYMOUS_ALLOWED = frozenset({"SAFE_OFFSET", "SAFE_ORDINAL", "OFFSET", "ORDINAL"})


@dataclass(frozen=True)
class TableRef:
    project: str
    dataset: str
    name: str


def string_literal(value: str) -> str:
    return exp.Literal.string(value or "").sql(dialect=_DIALECT)


def parse_select(sql: str) -> tuple[exp.Expression | None, str | None]:
    """Parse exactly one read-only query; return (ast, error)."""
    try:
        statements = [s for s in sqlglot.parse(sql or "", read=_DIALECT) if s is not None]
    except ParseError as exc:
        return None, f"sql_parse_failed: {str(exc).splitlines()[0][:200]}"
    if len(statements) != 1:
        return None, "SQL must be exactly one statement"
    root = statements[0]
    if not isinstance(root, exp.Query):
        return None, f"SQL must be a read-only query, not {type(root).__name__.upper()}"
    for node in root.walk():
        if isinstance(node, _FORBIDDEN_NODES):
            return None, f"SQL contains a forbidden {type(node).__name__.upper()} clause"
        if isinstance(node, _FORBIDDEN_FUNCS):
            return None, f"SQL calls a forbidden function {type(node).__name__.upper()}"
        if isinstance(node, exp.Anonymous) and str(node.name).upper() not in _ANONYMOUS_ALLOWED:
            return None, f"SQL calls a function that is not permitted: {node.name}"
    for table in root.find_all(exp.Table):
        if not isinstance(table.this, exp.Identifier):
            return None, "SQL uses a table-valued function, which is not permitted"
        if "information_schema" in f"{table.db}.{table.name}".lower():
            return None, "SQL reads INFORMATION_SCHEMA, which is not permitted"
    return root, None


def physical_tables(root: exp.Expression) -> list[TableRef]:
    """Warehouse tables the statement reads, excluding CTE references."""
    cte_names = {cte.alias_or_name.lower() for cte in root.find_all(exp.CTE)}
    out: list[TableRef] = []
    for table in root.find_all(exp.Table):
        if not table.db and table.name.lower() in cte_names:
            continue
        ref = TableRef(project=table.catalog, dataset=table.db, name=table.name.lower())
        if ref not in out:
            out.append(ref)
    return out


def _scope_source_columns(
    scope: Scope,
    columns_for_table: Callable[[str], set[str] | None],
) -> tuple[dict[str, set[str] | None], set[str] | None]:
    """Columns visible per source alias; ``None`` means unknown (no YAML), so unchecked."""
    by_alias: dict[str, set[str] | None] = {}
    for alias, source in scope.sources.items():
        if isinstance(source, exp.Table):
            known = columns_for_table(source.name.lower())
            by_alias[alias.lower()] = {c.lower() for c in known} if known else None
        elif isinstance(source, Scope):
            selects = source.expression.named_selects if isinstance(source.expression, exp.Query) else []
            if isinstance(source.expression, exp.Query) and source.expression.is_star:
                by_alias[alias.lower()] = None
            else:
                by_alias[alias.lower()] = {s.lower() for s in selects}
        else:
            by_alias[alias.lower()] = None
    if any(v is None for v in by_alias.values()):
        return by_alias, None
    union: set[str] = set()
    for cols in by_alias.values():
        union |= cols or set()
    return by_alias, union


def unknown_columns(
    root: exp.Expression,
    columns_for_table: Callable[[str], set[str] | None],
) -> list[str]:
    """Column references that no source in their scope exposes."""
    bad: list[str] = []
    for scope in traverse_scope(root):
        by_alias, union = _scope_source_columns(scope, columns_for_table)
        projections = {
            sel.alias.lower()
            for sel in getattr(scope.expression, "selects", [])
            if isinstance(sel, exp.Alias)
        }
        own_select = scope.expression if isinstance(scope.expression, exp.Select) else None
        for column in scope.columns:
            if own_select is not None and column.find_ancestor(exp.Select) is not own_select:
                continue
            name = column.name.lower()
            if not name or isinstance(column.this, exp.Star):
                continue
            qualifier = column.table.lower()
            if qualifier:
                if qualifier not in by_alias:
                    bad.append(f"{column.table}.{column.name}")
                    continue
                visible = by_alias[qualifier]
                if visible is not None and name not in visible:
                    bad.append(f"{column.table}.{column.name}")
                continue
            if union is None or name in union or name in projections:
                continue
            bad.append(column.name)
    seen: set[str] = set()
    out: list[str] = []
    for item in bad:
        if item.lower() not in seen:
            seen.add(item.lower())
            out.append(item)
    return out


def combined_ratios(root: exp.Expression, ratio_names: set[str]) -> list[str]:
    """Ratio columns summed or averaged directly, which mixes rows with different denominators."""
    out: list[str] = []
    for agg in root.find_all(exp.Sum, exp.Avg):
        for column in agg.find_all(exp.Column):
            name = column.name.lower()
            if name in ratio_names and name not in out:
                out.append(name)
    return out


def _is_zero(node: exp.Expression) -> bool:
    if isinstance(node, exp.Neg):
        node = node.this
    if not isinstance(node, exp.Literal) or node.is_string:
        return False
    try:
        return float(node.this) == 0
    except ValueError:
        return False


def zero_filled(root: exp.Expression, measure_names: set[str]) -> list[str]:
    """Measure columns whose missing values COALESCE/IFNULL turns into zero."""
    out: list[str] = []
    for node in root.find_all(exp.Coalesce):
        if not any(_is_zero(fallback) for fallback in node.expressions):
            continue
        for column in node.this.find_all(exp.Column):
            name = column.name.lower()
            if name in measure_names and name not in out:
                out.append(name)
    return out


def _filters_one_source(root: exp.Expression, source_names: set[str]) -> bool:
    for eq in root.find_all(exp.EQ):
        sides = (eq.this, eq.expression)
        if any(isinstance(side, exp.Column) and side.name.lower() in source_names for side in sides) and any(
            isinstance(side, exp.Literal) for side in sides
        ):
            return True
    return False


def _filters_value(root: exp.Expression, column: str, value: str) -> bool:
    for eq in root.find_all(exp.EQ):
        sides = (eq.this, eq.expression)
        named = any(isinstance(side, exp.Column) and side.name.lower() == column for side in sides)
        if named and any(isinstance(side, exp.Literal) and side.is_string and side.this == value for side in sides):
            return True
    return False


def unconditioned_aggregates(root: exp.Expression, conditions: dict[str, tuple[str, str]]) -> list[str]:
    """Measures summed or averaged without the filter that makes their rows quantities, not codes."""
    out: list[str] = []
    for agg in root.find_all(exp.Sum, exp.Avg):
        for column in agg.find_all(exp.Column):
            name = column.name.lower()
            if name in conditions and name not in out and not _filters_value(root, *conditions[name]):
                out.append(name)
    return out


def _key_names(keys: list[exp.Expression], select: exp.Select | None) -> set[str]:
    """Column and output names a GROUP BY or PARTITION BY list keys on, resolving ordinals."""
    names: set[str] = set()
    projections = select.expressions if select is not None else []
    for key in keys:
        if isinstance(key, exp.Literal) and not key.is_string and str(key.this).isdigit():
            position = int(key.this) - 1
            key = projections[position] if 0 <= position < len(projections) else key
        names.add(key.alias_or_name.lower())
        names |= {column.name.lower() for column in key.find_all(exp.Column)}
    return names


def cross_source_sums(root: exp.Expression, additive_names: set[str], source_names: set[str]) -> list[str]:
    """Additive measures summed without grouping or partitioning by source, or filtering to one."""
    if _filters_one_source(root, source_names):
        return []
    out: list[str] = []
    for agg in root.find_all(exp.Sum):
        measured = [c.name.lower() for c in agg.find_all(exp.Column) if c.name.lower() in additive_names]
        if not measured:
            continue
        select = agg.find_ancestor(exp.Select)
        if isinstance(agg.parent, exp.Window):
            keys = list(agg.parent.args.get("partition_by") or [])
        else:
            group = select.args.get("group") if select is not None else None
            keys = list(group.expressions) if group is not None else []
        if not _key_names(keys, select) & source_names:
            out.extend(name for name in measured if name not in out)
    return out


__all__ = [
    "TableRef",
    "combined_ratios",
    "cross_source_sums",
    "parse_select",
    "physical_tables",
    "unconditioned_aggregates",
    "unknown_columns",
    "zero_filled",
]
