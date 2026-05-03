"""Vector store search utilities and the search_docs ADK tool function."""

from __future__ import annotations

import logging
import os
from functools import lru_cache
from typing import Any

import chromadb
import google.generativeai as genai
from chromadb.config import Settings

log = logging.getLogger(__name__)

COLLECTION_NAME = "helix_docs"


# ── ChromaDB singleton ─────────────────────────────────────────────────────────

@lru_cache(maxsize=1)
def _get_collection(chroma_path: str) -> chromadb.Collection:
    client = chromadb.PersistentClient(
        path=chroma_path,
        settings=Settings(anonymized_telemetry=False),
    )
    return client.get_or_create_collection(
        name=COLLECTION_NAME,
        metadata={"hnsw:space": "cosine"},
    )


def _embed_query(text: str, model: str) -> list[float]:
    result = genai.embed_content(
        model=model,
        content=text,
        task_type="retrieval_query",
    )
    emb = result.get("embedding") or result.get("embeddings") or []
    # Flatten if returned as list-of-list
    if emb and isinstance(emb[0], list):
        emb = emb[0]
    return emb  # type: ignore[return-value]


# ── Core search function ───────────────────────────────────────────────────────

def search_docs_sync(
    query: str,
    k: int = 5,
    *,
    chroma_path: str | None = None,
    embedding_model: str | None = None,
) -> list[dict[str, Any]]:
    """Return top-k chunks from the vector store matching *query*.

    Each result has: chunk_id, text, score (0–1), metadata.
    """
    from app.config import settings

    chroma_path = chroma_path or settings.CHROMA_PATH
    embedding_model = embedding_model or settings.EMBEDDING_MODEL
    api_key = os.getenv("GOOGLE_API_KEY", settings.GOOGLE_API_KEY)

    if api_key:
        genai.configure(api_key=api_key)

    collection = _get_collection(chroma_path)

    try:
        query_embedding = _embed_query(query, embedding_model)
    except Exception:
        log.exception("Embedding query failed; returning empty results")
        return []

    results = collection.query(
        query_embeddings=[query_embedding],
        n_results=min(k, collection.count() or 1),
        include=["documents", "metadatas", "distances"],
    )

    hits: list[dict[str, Any]] = []
    ids = results.get("ids", [[]])[0]
    docs = results.get("documents", [[]])[0]
    metas = results.get("metadatas", [[]])[0]
    distances = results.get("distances", [[]])[0]

    for chunk_id, text, meta, dist in zip(ids, docs, metas, distances):
        score = max(0.0, min(1.0, 1.0 - float(dist)))
        hits.append(
            {
                "chunk_id": chunk_id,
                "text": text,
                "score": round(score, 4),
                "metadata": meta,
            }
        )

    return hits


# ── ADK tool function ──────────────────────────────────────────────────────────

def search_docs(query: str, k: int = 5) -> dict[str, Any]:
    """Search the Helix product knowledge base for relevant documentation.

    Retrieves top-k chunks via cosine similarity, then applies an LLM-as-judge
    reranker (E4) to re-order results by true relevance before returning.

    Args:
        query: Natural-language search query.
        k: Number of results to return (default 5, max 10).

    Returns:
        A dict with a 'results' list.  Each item has chunk_id, text, score,
        rerank_score (when reranking succeeds), original_score, and metadata.
    """
    k = max(1, min(int(k), 10))
    # Retrieve more candidates than needed so reranking has room to re-order
    fetch_k = min(k * 2, 10)
    hits = search_docs_sync(query, k=fetch_k)

    # Apply LLM-as-judge reranker (E4) and return top-k after reranking
    try:
        from app.rag.reranker import rerank
        hits = rerank(query, hits)
    except Exception:
        log.debug("Reranker unavailable; using raw vector-search order")

    return {"results": hits[:k], "count": min(len(hits), k)}
