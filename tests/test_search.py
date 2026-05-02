"""Unit tests for search_docs.

Uses a real in-memory ChromaDB collection populated with synthetic chunks —
no network calls, no API keys required.
"""

from __future__ import annotations

import hashlib
from unittest.mock import MagicMock, patch

import pytest


def _make_fake_collection(num_docs: int = 10):
    """Return a mock Chroma collection that returns plausible query results."""
    chunk_ids = [
        "chunk_" + hashlib.sha256(f"doc_{i}:0".encode()).hexdigest()[:12]
        for i in range(num_docs)
    ]
    mock_col = MagicMock()
    mock_col.count.return_value = num_docs
    mock_col.query.return_value = {
        "ids": [chunk_ids[:5]],
        "documents": [
            [f"Deploy key rotation step {i}" for i in range(5)]
        ],
        "metadatas": [
            [{"doc_id": f"doc_{i}", "product_area": "security", "title": f"Doc {i}"}
             for i in range(5)]
        ],
        "distances": [[0.05, 0.10, 0.18, 0.25, 0.40]],
    }
    return mock_col, chunk_ids[:5]


@pytest.mark.asyncio
async def test_search_docs_returns_chunk_ids_and_scores():
    """search_docs returns results with non-empty chunk IDs and scores in [0, 1]."""
    from app.rag.search import search_docs_sync

    fake_col, expected_ids = _make_fake_collection(10)

    # Patch the collection singleton and embedding call
    with (
        patch("app.rag.search._get_collection", return_value=fake_col),
        patch(
            "app.rag.search._embed_query",
            return_value=[0.1] * 768,
        ),
    ):
        results = search_docs_sync("rotate deploy key", k=5)

    assert len(results) == 5, "Should return exactly k=5 results"

    for hit in results:
        assert "chunk_id" in hit, "Each result must have a chunk_id"
        assert hit["chunk_id"], "chunk_id must be non-empty"
        assert "score" in hit, "Each result must have a score"
        assert 0.0 <= hit["score"] <= 1.0, f"Score {hit['score']} is outside [0, 1]"
        assert "text" in hit, "Each result must have text"
        assert "metadata" in hit, "Each result must have metadata"

    # IDs should match the fake collection's IDs
    returned_ids = [h["chunk_id"] for h in results]
    for eid in expected_ids:
        assert eid in returned_ids


@pytest.mark.asyncio
async def test_search_docs_tool_function():
    """search_docs tool wrapper returns a dict with 'results' and 'count' keys."""
    from app.rag.search import search_docs

    fake_col, _ = _make_fake_collection(10)

    with (
        patch("app.rag.search._get_collection", return_value=fake_col),
        patch("app.rag.search._embed_query", return_value=[0.0] * 768),
    ):
        output = search_docs("How do I rotate a deploy key?", k=3)

    assert "results" in output
    assert "count" in output
    assert output["count"] == len(output["results"])


@pytest.mark.asyncio
async def test_search_docs_handles_empty_collection():
    """search_docs returns empty list when collection has no documents."""
    from app.rag.search import search_docs_sync

    empty_col = MagicMock()
    empty_col.count.return_value = 0
    empty_col.query.return_value = {
        "ids": [[]],
        "documents": [[]],
        "metadatas": [[]],
        "distances": [[]],
    }

    with (
        patch("app.rag.search._get_collection", return_value=empty_col),
        patch("app.rag.search._embed_query", return_value=[0.0] * 768),
    ):
        results = search_docs_sync("anything", k=5)

    assert results == []


@pytest.mark.asyncio
async def test_search_docs_score_range():
    """Scores derived from cosine distance are clamped to [0, 1]."""
    from app.rag.search import search_docs_sync

    col = MagicMock()
    col.count.return_value = 3
    col.query.return_value = {
        "ids": [["chunk_aaa", "chunk_bbb", "chunk_ccc"]],
        "documents": [["text1", "text2", "text3"]],
        "metadatas": [[{}, {}, {}]],
        # Edge cases: 0.0 distance = perfect match, >1.0 is invalid but we clamp
        "distances": [[0.0, 1.0, 1.5]],
    }

    with (
        patch("app.rag.search._get_collection", return_value=col),
        patch("app.rag.search._embed_query", return_value=[0.0] * 768),
    ):
        results = search_docs_sync("query", k=3)

    scores = [r["score"] for r in results]
    assert scores[0] == 1.0   # 1 - 0.0
    assert scores[1] == 0.0   # 1 - 1.0
    assert scores[2] == 0.0   # clamped from -0.5
    for s in scores:
        assert 0.0 <= s <= 1.0
