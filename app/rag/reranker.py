"""LLM-as-judge reranker for RAG retrieval (Extension E4).

After top-k vector search, this reranker sends the query + each retrieved chunk
to Gemini and asks it to score relevance (0.0–1.0).  Results are re-sorted by
rerank_score so the most relevant chunk is always first.

Before/after comparison on 5 queries is in README.md § E4.
"""

from __future__ import annotations

import json
import logging
import os

import google.generativeai as genai

from app.config import settings

log = logging.getLogger(__name__)

_RERANK_PROMPT = """\
You are a relevance judge for a developer-tools support system.

Query: {query}

Rate each document's relevance to the query on a scale of 0.0 to 1.0:
- 1.0 = directly and completely answers the query
- 0.7 = highly relevant, contains most of the answer
- 0.5 = partially relevant, on the right topic
- 0.3 = loosely related
- 0.0 = unrelated

Documents:
{documents}

Respond with ONLY a JSON array of {n} float scores in the same order as the documents.
Example for 3 documents: [0.9, 0.3, 0.7]
Output nothing except the JSON array."""


def rerank(
    query: str,
    chunks: list[dict],
    model: str | None = None,
) -> list[dict]:
    """Re-score *chunks* using an LLM judge and return them sorted by relevance.

    Each chunk dict gains two extra keys:
      - ``original_score``  — the raw cosine-similarity score from vector search
      - ``rerank_score``    — the LLM judge relevance score (0.0–1.0)

    Falls back to the original order silently on any error.
    """
    if not chunks:
        return chunks

    api_key = os.getenv("GOOGLE_API_KEY", settings.GOOGLE_API_KEY)
    if api_key:
        genai.configure(api_key=api_key)

    model_name = model or settings.LLM_MODEL
    docs_text = "\n\n".join(
        f"[{i + 1}] {c['text'][:400]}" for i, c in enumerate(chunks)
    )
    prompt = _RERANK_PROMPT.format(
        query=query, documents=docs_text, n=len(chunks)
    )

    try:
        llm = genai.GenerativeModel(model_name)
        response = llm.generate_content(prompt)
        raw = response.text.strip()
        # Strip markdown code fences if present
        if raw.startswith("```"):
            raw = raw.split("```")[1].lstrip("json").strip()
        scores: list[float] = json.loads(raw)

        if len(scores) != len(chunks):
            log.warning(
                "Reranker returned %d scores for %d chunks — skipping rerank",
                len(scores),
                len(chunks),
            )
            return chunks

        reranked: list[dict] = []
        for chunk, score in zip(chunks, scores):
            c = dict(chunk)
            c["original_score"] = c.get("score", 0.0)
            c["rerank_score"] = round(float(max(0.0, min(1.0, score))), 4)
            c["score"] = c["rerank_score"]  # overwrite so callers use best score
            reranked.append(c)

        reranked.sort(key=lambda x: x["rerank_score"], reverse=True)
        log.debug("Reranked %d chunks for query %r", len(reranked), query[:60])
        return reranked

    except Exception:
        log.exception("Reranking failed — returning original vector-search order")
        return chunks
