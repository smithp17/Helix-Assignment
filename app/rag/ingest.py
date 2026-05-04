"""CLI: python -m app.rag.ingest --path docs/

Chunks all .md files, embeds them with Google gemini-embedding-001,
and upserts into ChromaDB.  Re-running is idempotent (stable chunk IDs).
"""

from __future__ import annotations

import argparse
import hashlib
import logging
import os
import re
import sys
from pathlib import Path

import chromadb
from chromadb.config import Settings
from google import genai

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
log = logging.getLogger(__name__)

# ── Configuration ─────────────────────────────────────────────────────────────
CHUNK_SIZE = 400   # words per chunk
OVERLAP = 60       # word overlap between consecutive chunks
BATCH_SIZE = 50    # max chunks per embed API call
COLLECTION_NAME = "helix_docs"


# ── Helpers ───────────────────────────────────────────────────────────────────

def _extract_frontmatter(content: str) -> tuple[dict[str, str], str]:
    """Return (metadata, body_without_frontmatter)."""
    match = re.match(r"^---\n(.*?)\n---\n?", content, re.DOTALL)
    if not match:
        return {}, content
    meta: dict[str, str] = {}
    for line in match.group(1).splitlines():
        if ":" in line:
            k, _, v = line.partition(":")
            meta[k.strip()] = v.strip()
    return meta, content[match.end():]


def _chunk_text(
    text: str,
    doc_id: str,
    chunk_size: int = CHUNK_SIZE,
    overlap: int = OVERLAP,
) -> list[dict[str, str]]:
    """Split *text* into overlapping word-window chunks."""
    words = text.split()
    if not words:
        return []
    step = max(1, chunk_size - overlap)
    chunks: list[dict[str, str]] = []
    for idx, start in enumerate(range(0, len(words), step)):
        window = words[start : start + chunk_size]
        if not window:
            break
        body = " ".join(window)
        chunk_id = "chunk_" + hashlib.sha256(f"{doc_id}:{idx}".encode()).hexdigest()[:12]
        chunks.append({"id": chunk_id, "text": body, "doc_id": doc_id, "index": str(idx)})
    return chunks


def _embed_batch(texts: list[str], model: str, client: genai.Client) -> list[list[float]]:
    result = client.models.embed_content(
        model=model,
        contents=texts,
        config={"task_type": "RETRIEVAL_DOCUMENT"},
    )
    return [e.values for e in result.embeddings]


def _get_collection(chroma_path: str) -> chromadb.Collection:
    chroma_client = chromadb.PersistentClient(
        path=chroma_path,
        settings=Settings(anonymized_telemetry=False),
    )
    return chroma_client.get_or_create_collection(
        name=COLLECTION_NAME,
        metadata={"hnsw:space": "cosine"},
    )


# ── Main ingestion logic ───────────────────────────────────────────────────────

def ingest(docs_path: str, chroma_path: str, embedding_model: str) -> int:
    """Ingest all .md files under *docs_path* into ChromaDB."""
    api_key = os.getenv("GOOGLE_API_KEY", "")
    if not api_key:
        log.error("GOOGLE_API_KEY is not set")
        sys.exit(1)

    client = genai.Client(api_key=api_key)
    collection = _get_collection(chroma_path)
    md_files = list(Path(docs_path).rglob("*.md"))
    if not md_files:
        log.warning("No .md files found in %s", docs_path)
        return 0

    total = 0
    for md_path in sorted(md_files):
        raw = md_path.read_text(encoding="utf-8")
        meta, body = _extract_frontmatter(raw)
        doc_id = str(md_path.relative_to(docs_path)).replace("\\", "/")

        chunks = _chunk_text(body, doc_id)
        if not chunks:
            log.debug("Skipping empty file %s", md_path)
            continue

        log.info("Ingesting %s → %d chunks", md_path.name, len(chunks))

        for batch_start in range(0, len(chunks), BATCH_SIZE):
            batch = chunks[batch_start : batch_start + BATCH_SIZE]
            texts = [c["text"] for c in batch]
            embeddings = _embed_batch(texts, embedding_model, client)

            metadatas = [
                {
                    "doc_id": c["doc_id"],
                    "chunk_index": c["index"],
                    "product_area": meta.get("product_area", ""),
                    "title": meta.get("title", md_path.stem),
                }
                for c in batch
            ]

            collection.upsert(
                ids=[c["id"] for c in batch],
                embeddings=embeddings,
                documents=texts,
                metadatas=metadatas,
            )
            total += len(batch)

    log.info("Ingest complete: %d chunks across %d files", total, len(md_files))
    return total


# ── CLI entry point ────────────────────────────────────────────────────────────

def main() -> None:
    from app.config import settings

    parser = argparse.ArgumentParser(description="Ingest Helix docs into ChromaDB")
    parser.add_argument("--path", default="docs/", help="Directory containing .md files")
    parser.add_argument("--chroma-path", default=settings.CHROMA_PATH)
    parser.add_argument("--model", default=settings.EMBEDDING_MODEL)
    args = parser.parse_args()

    ingest(args.path, args.chroma_path, args.model)


if __name__ == "__main__":
    main()
