"""Standalone Qwen3-Embedding-0.6B embedding microservice.

Runs as its own Railway service so rag-api (Dockerfile.railway) stays torch-free.
rag-api calls this over HTTP via ml.rag.qwen_embed_client.

Recipe must match the ingestion side exactly (left-pad, last-token pool, cut to
QWEN_EMBED_DIM, L2-normalize) or query vectors won't line up with the documents
already embedded into the *_main Qdrant collections.
"""
from __future__ import annotations

import logging
import os
from functools import lru_cache

import torch
import torch.nn.functional as F
from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel

logger = logging.getLogger(__name__)

MODEL_ID = os.environ.get("QWEN_EMBED_MODEL_ID", "Qwen/Qwen3-Embedding-0.6B").strip()
MODEL_REVISION = os.environ.get(
    "QWEN_EMBED_MODEL_REVISION", "97b0c614be4d77ee51c0cef4e5f07c00f9eb65b3"
).strip()
OUTPUT_DIM = int(os.environ.get("QWEN_EMBED_DIM", "768") or 768)
MAX_LENGTH = int(os.environ.get("QWEN_EMBED_MAX_LENGTH", "8192") or 8192)
API_KEY = os.environ.get("QWEN_EMBED_API_KEY", "").strip()

# Matches the instruction prefix used by the ingestion pipeline's query embedding.
QUERY_INSTRUCT_PREFIX = (
    "Instruct: Given a search query, retrieve relevant passages that answer the query\nQuery: "
)

app = FastAPI()


class EmbedRequest(BaseModel):
    texts: list[str]
    is_query: bool = True


class EmbedResponse(BaseModel):
    vectors: list[list[float]]
    model: str
    dim: int


@lru_cache(maxsize=1)
def _load():
    from transformers import AutoModel, AutoTokenizer

    device = "cuda" if torch.cuda.is_available() else "cpu"
    logger.info("Loading %s@%s on %s (one-time)", MODEL_ID, MODEL_REVISION, device)
    tokenizer = AutoTokenizer.from_pretrained(MODEL_ID, revision=MODEL_REVISION, padding_side="left")
    model = AutoModel.from_pretrained(
        MODEL_ID,
        revision=MODEL_REVISION,
        torch_dtype=torch.float16 if device == "cuda" else torch.float32,
    ).to(device)
    model.eval()
    return tokenizer, model, device


def _last_token_pool(last_hidden_state: torch.Tensor) -> torch.Tensor:
    # Left-padded inputs put every sequence's final real token at index -1.
    return last_hidden_state[:, -1]


@torch.no_grad()
def _embed(texts: list[str], *, is_query: bool) -> list[list[float]]:
    tokenizer, model, device = _load()
    prepared = [QUERY_INSTRUCT_PREFIX + (t or "") if is_query else (t or "") for t in texts]
    batch = tokenizer(
        prepared,
        padding=True,
        truncation=True,
        max_length=MAX_LENGTH,
        return_tensors="pt",
    ).to(device)
    outputs = model(**batch)
    pooled = _last_token_pool(outputs.last_hidden_state)
    pooled = pooled[:, :OUTPUT_DIM]
    pooled = F.normalize(pooled, p=2, dim=1)
    return pooled.to(torch.float32).cpu().tolist()


def _check_auth(x_api_key: str | None) -> None:
    if API_KEY and x_api_key != API_KEY:
        raise HTTPException(status_code=401, detail="invalid api key")


@app.on_event("startup")
def _warmup() -> None:
    try:
        _load()
        _embed(["warmup"], is_query=True)
    except Exception:
        logger.exception("Qwen embed warmup failed")


@app.get("/health")
def health() -> dict:
    return {"ok": True, "model": MODEL_ID, "revision": MODEL_REVISION, "dim": OUTPUT_DIM}


@app.post("/embed", response_model=EmbedResponse)
def embed(req: EmbedRequest, x_api_key: str | None = Header(default=None)) -> EmbedResponse:
    _check_auth(x_api_key)
    if not req.texts:
        return EmbedResponse(vectors=[], model=MODEL_ID, dim=OUTPUT_DIM)
    vectors = _embed(req.texts, is_query=req.is_query)
    return EmbedResponse(vectors=vectors, model=MODEL_ID, dim=OUTPUT_DIM)
