"""KnowledgeAgent: answers Helix product questions via RAG."""

from __future__ import annotations

from google.adk.agents import LlmAgent

from app.config import settings
from app.rag.search import search_docs

KNOWLEDGE_INSTRUCTION = """You are the Helix Knowledge Agent — a specialist in Helix product documentation.

When a user asks a product question (how-to, feature explanation, configuration, troubleshooting):
1. Call search_docs with a precise query and k=5.
2. Read the returned chunks carefully.
3. Compose a clear, accurate answer.

CITATION REQUIREMENT: Every factual claim MUST cite the chunk ID(s) that support it using
the format [chunk_<id>].  Example: "To rotate a deploy key, go to Repository Settings [chunk_abc123ef4567]."

If the search returns no relevant results, say so clearly rather than guessing.
Never fabricate product features or steps not found in the retrieved chunks.
"""


knowledge_agent = LlmAgent(
    name="knowledge_agent",
    model=settings.LLM_MODEL,
    instruction=KNOWLEDGE_INSTRUCTION,
    tools=[search_docs],
    description="Answers questions about Helix features and documentation using RAG search.",
)
