"""Hybrid and dense retrieval wrappers backed by Supabase pgvector + FTS."""

from functools import lru_cache
import re
import time
from typing import Any

import httpx
from langchain_google_genai import GoogleGenerativeAIEmbeddings
from supabase import Client, ClientOptions, create_client

from app.config import get_settings


@lru_cache
def _get_supabase() -> Client:
    cfg = get_settings()
    options = ClientOptions(
        httpx_client=httpx.Client(
            http2=False,
            timeout=httpx.Timeout(15.0, connect=10.0),
        ),
        postgrest_client_timeout=15,
    )
    return create_client(cfg.SUPABASE_URL, cfg.SUPABASE_SERVICE_ROLE_KEY, options=options)


@lru_cache
def _get_embeddings() -> GoogleGenerativeAIEmbeddings:
    cfg = get_settings()
    return GoogleGenerativeAIEmbeddings(
        model=cfg.EMBEDDING_MODEL,
        google_api_key=cfg.GEMINI_API_KEY,
        output_dimensionality=cfg.EMBEDDING_DIM,
    )


def _is_transient_error(exc: BaseException) -> bool:
    """Check exception and its cause chain for transient network/transport failures."""
    msg = str(exc)
    if "getaddrinfo failed" in msg:
        return False
    cur: BaseException | None = exc
    while cur is not None:
        if isinstance(cur, httpx.TransportError) and "getaddrinfo failed" not in str(cur):
            return True
        cur = cur.__cause__ or cur.__context__
    return any(
        token in msg
        for token in ("ConnectTimeout", "RemoteProtocolError", "Server disconnected", "ReadTimeout")
    )


def _embed_query_with_retry(query: str, max_retries: int = 5) -> list[float]:
    """Embed query with polite retry handling for Gemini 429 rate limits and transient drops."""
    for attempt in range(max_retries + 1):
        try:
            return _get_embeddings().embed_query(query)
        except Exception as exc:
            msg = str(exc)
            is_rate_limit = "429" in msg or "RESOURCE_EXHAUSTED" in msg
            is_transient = _is_transient_error(exc)
            if (not is_rate_limit and not is_transient) or attempt == max_retries:
                raise
            if is_transient:
                _get_embeddings.cache_clear()
            match = re.search(r"retry in (\d+(?:\.\d+)?)s", msg, re.IGNORECASE)
            wait_s = float(match.group(1)) + 2.0 if match else (30.0 if is_rate_limit else 2.0 * (attempt + 1))
            time.sleep(wait_s)
    return []


def _search(
    query: str,
    match_count: int = 5,
    full_text_weight: float = 1.0,
    semantic_weight: float = 1.0,
) -> list[dict[str, Any]]:
    """Embed query and execute the Supabase hybrid_search RPC."""
    query_embedding = _embed_query_with_retry(query)
    params = {
        "query_text": query,
        "query_embedding": query_embedding,
        "match_count": match_count,
        "full_text_weight": full_text_weight,
        "semantic_weight": semantic_weight,
    }

    response = None
    for attempt in range(5):
        try:
            response = _get_supabase().rpc("hybrid_search", params).execute()
            break
        except httpx.TransportError:
            _get_supabase.cache_clear()
            if attempt == 4:
                raise
            time.sleep(2 ** attempt)

    rows = (response.data if response else None) or []
    return [
        {
            "id": row["id"],
            "content": row["content"],
            "metadata": row["metadata"],
            "score": row["score"],
        }
        for row in rows
    ]


def hybrid_retrieve(query: str, match_count: int = 5) -> list[dict[str, Any]]:
    """Retrieve chunks using both full-text keyword search and semantic similarity (RRF)."""
    return _search(
        query=query,
        match_count=match_count,
        full_text_weight=1.0,
        semantic_weight=1.0,
    )


def dense_retrieve(query: str, match_count: int = 5) -> list[dict[str, Any]]:
    """Retrieve chunks using pure semantic similarity (for Naive RAG baseline)."""
    return _search(
        query=query,
        match_count=match_count,
        full_text_weight=0.0,
        semantic_weight=1.0,
    )
