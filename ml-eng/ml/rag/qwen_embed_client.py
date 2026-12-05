"""HTTP client for the standalone Qwen3-Embedding-0.6B service.

Keeps rag-api itself torch-free (see Dockerfile.railway): the model runs in its
own Railway service (Dockerfile.qwen-embed / ml.rag.qwen_embed_service.app) and
this module just calls it over HTTP for query-time dense embeddings.
"""
from __future__ import annotations

import logging
import os

import requests

logger = logging.getLogger(__name__)

_DEFAULT_TIMEOUT_S = 30.0


def qwen_embed_url() -> str:
    return os.environ.get("RAG_QWEN_EMBED_URL", "").strip().rstrip("/")


def qwen_embed_configured() -> bool:
    return bool(qwen_embed_url())


def _api_key() -> str:
    return os.environ.get("RAG_QWEN_EMBED_API_KEY", "").strip()


def _timeout_s() -> float:
    return float(os.environ.get("RAG_QWEN_EMBED_TIMEOUT_S", str(_DEFAULT_TIMEOUT_S)) or _DEFAULT_TIMEOUT_S)


def embed_dense_texts_qwen(texts: list[str], *, is_query: bool = True) -> list[list[float]]:
    """L2-normalized 768-dim vectors from the Qwen3-Embedding-0.6B sidecar service."""
    if not texts:
        return []
    url = qwen_embed_url()
    if not url:
        raise RuntimeError(
            "Qwen embedding service is not configured. Set RAG_QWEN_EMBED_URL to the "
            "deployed qwen-embed service's internal Railway URL."
        )
    headers = {"Content-Type": "application/json"}
    api_key = _api_key()
    if api_key:
        headers["X-API-Key"] = api_key
    resp = requests.post(
        f"{url}/embed",
        headers=headers,
        json={"texts": texts, "is_query": is_query},
        timeout=_timeout_s(),
    )
    resp.raise_for_status()
    data = resp.json()
    vectors = data.get("vectors")
    if not isinstance(vectors, list):
        raise RuntimeError(f"qwen-embed service returned unexpected payload: {data!r}")
    return [[float(x) for x in row] for row in vectors]
