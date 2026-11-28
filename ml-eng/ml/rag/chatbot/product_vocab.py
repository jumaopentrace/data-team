"""Every product label each fact stores, checked against COUNT(DISTINCT).

Table YAML keeps a short preview of product names. Product filters and the
closed-world literal check need the whole domain of the table being scanned, so
this writes it into ``value_index/mart_value_index.json``:

``fact_scoped["<table>.product_name"]``: the labels the fact actually holds (its
own ``product_name`` column, or ``dim_product`` names joined on ``product_key``).
A list is written only when its length equals ``COUNT(DISTINCT)``. ``enums`` is left
alone: the image build requires every ``enums`` value to map to an ontology entity.

Build:
  cd ml-eng && python -m ml.rag.chatbot.product_vocab --build
"""
from __future__ import annotations

import argparse
import json
import os
import re
from datetime import UTC, datetime
from pathlib import Path

from google.cloud import bigquery

from ml.rag.chatbot.bq_mart_sql import mart_dataset
from ml.rag.chatbot.bq_table_schema_yaml import columns_for_mart_tables
from ml.rag.chatbot.measure_vocab import INDEX, accept_names, fact_tables
from ml.rag.chatbot.value_index import clear_value_index_cache
from ml.rag.local_env import load_rag_dotenv

_IDENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_BYTES = 2 * 1024 * 1024 * 1024
_LABEL = "IF(TRIM({col}) = '', NULL, TRIM({col}))"


def product_query(project: str, dataset: str, table_id: str, columns: set[str]) -> str | None:
    """Distinct product labels on one fact, or None when it carries no product."""
    fqn = f"`{project}.{dataset}.{table_id}`"
    if "product_name" in columns:
        label, source = _LABEL.format(col="product_name"), fqn
    elif "product_key" in columns:
        label = _LABEL.format(col="p.product_name")
        source = (f"(SELECT DISTINCT product_key FROM {fqn}) AS f "
                  f"JOIN `{project}.{dataset}.dim_product` AS p USING (product_key)")
    else:
        return None
    return f"SELECT ARRAY_AGG(DISTINCT {label} IGNORE NULLS) AS vals, COUNT(DISTINCT {label}) AS n FROM {source}"


def build_product_names(client: bigquery.Client) -> dict[str, list[str]]:
    """Per-fact product lists. A list that fails its count is skipped."""
    project = os.environ.get("BQ_PROJECT", "opentrace-prod-5ga4").strip()
    dataset = mart_dataset()
    job_config = bigquery.QueryJobConfig(maximum_bytes_billed=_BYTES)

    def pull(table_id: str, columns: set[str]) -> list[str] | None:
        sql = product_query(project, dataset, table_id, columns)
        if sql is None or not _IDENT_RE.match(table_id):
            return None
        try:
            rows = list(client.query(sql, job_config=job_config).result(timeout=180))
        except Exception as exc:
            print(f"skip {table_id}: {exc}")
            return None
        values, distinct = list(rows[0]["vals"] or []), int(rows[0]["n"] or 0)
        accepted = accept_names(values, distinct)
        if accepted is None and distinct:
            print(f"refuse {table_id}.product_name: list {len(values)} count {distinct}")
        return accepted

    scoped: dict[str, list[str]] = {}
    for table_id in fact_tables():
        columns = {c.lower() for c in columns_for_mart_tables({table_id}).get(table_id) or set()}
        if names := pull(table_id, columns):
            scoped[f"{table_id}.product_name"] = names
    return scoped


def write_product_names(scoped: dict[str, list[str]], path: Path = INDEX) -> Path:
    """Replace the fact product lists in the value index. Other keys stay."""
    current: dict = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
    current["fact_scoped"] = {
        **{k: v for k, v in (current.get("fact_scoped") or {}).items() if not k.endswith(".product_name")},
        **scoped,
    }
    current["product_names_built_at"] = datetime.now(UTC).isoformat()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(current, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    clear_value_index_cache()
    return path


def main() -> int:
    parser = argparse.ArgumentParser(description="Rebuild product-name lists from live BigQuery")
    parser.add_argument("--build", action="store_true")
    args = parser.parse_args()
    if not args.build:
        parser.print_help()
        return 1
    load_rag_dotenv(Path(__file__).resolve().parents[3])
    client = bigquery.Client(project=os.environ.get("BQ_PROJECT", "opentrace-prod-5ga4"))
    scoped = build_product_names(client)
    if not scoped:
        print("no product names verified; value index left unchanged")
        return 1
    path = write_product_names(scoped)
    print(f"{len(scoped)} fact product lists -> {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


__all__ = ["build_product_names", "product_query", "write_product_names"]
