---
product_area: reference
title: RAG Implementation Guide
---

# RAG Implementation Guide

Reference for building retrieval-augmented generation pipelines with ChromaDB.

## Concepts

**Chunking**: Split documents into overlapping segments small enough to embed meaningfully. Typical sizes: 256–512 tokens with 64-token overlap.

**Embeddings**: Dense vector representations of text produced by an embedding model. Similar texts have high cosine similarity.

**Vector store**: A database optimised for approximate nearest-neighbour search over embedding vectors.

**Retrieval**: Given a query, embed it, then find the top-k most similar chunks in the vector store.

## Chunking Code

```python
import hashlib, re
from pathlib import Path

def chunk_document(
    text: str,
    doc_id: str,
    chunk_size: int = 512,
    overlap: int = 64,
) -> list[dict]:
    tokens = text.split()  # word-level for simplicity; use tiktoken for token-level
    chunks = []
    step = chunk_size - overlap
    for i, start in enumerate(range(0, len(tokens), step)):
        window = tokens[start : start + chunk_size]
        if not window:
            break
        body = " ".join(window)
        # Stable deterministic ID: hash of doc_id + position
        chunk_id = "chunk_" + hashlib.sha256(f"{doc_id}:{i}".encode()).hexdigest()[:12]
        chunks.append({"id": chunk_id, "text": body, "doc_id": doc_id, "index": i})
    return chunks
```

## Extracting Frontmatter

```python
import re

def extract_frontmatter(content: str) -> tuple[dict, str]:
    """Return (metadata_dict, body_without_frontmatter)."""
    match = re.match(r"^---\n(.*?)\n---\n", content, re.DOTALL)
    if not match:
        return {}, content
    meta = {}
    for line in match.group(1).splitlines():
        if ":" in line:
            k, _, v = line.partition(":")
            meta[k.strip()] = v.strip()
    body = content[match.end():]
    return meta, body
```

## ChromaDB Setup

```python
import chromadb
from chromadb.config import Settings

def get_chroma_client(path: str) -> chromadb.ClientAPI:
    return chromadb.PersistentClient(
        path=path,
        settings=Settings(anonymized_telemetry=False),
    )

def get_or_create_collection(client, name: str = "helix_docs"):
    return client.get_or_create_collection(
        name=name,
        metadata={"hnsw:space": "cosine"},
    )
```

## Upserting Chunks

```python
def upsert_chunks(
    collection,
    chunks: list[dict],
    embeddings: list[list[float]],
    metadatas: list[dict],
) -> None:
    collection.upsert(
        ids=[c["id"] for c in chunks],
        embeddings=embeddings,
        documents=[c["text"] for c in chunks],
        metadatas=metadatas,
    )
```

## Embedding with Google AI

```python
import google.generativeai as genai

def embed_texts(texts: list[str], model: str = "models/text-embedding-004") -> list[list[float]]:
    result = genai.embed_content(
        model=model,
        content=texts,
        task_type="retrieval_document",
    )
    return result["embedding"] if len(texts) == 1 else [r for r in result["embedding"]]
```

## Searching the Vector Store

```python
def search(
    collection,
    query: str,
    k: int = 5,
    embed_fn=embed_texts,
) -> list[dict]:
    query_embedding = embed_fn([query])[0]
    results = collection.query(
        query_embeddings=[query_embedding],
        n_results=k,
        include=["documents", "metadatas", "distances"],
    )
    hits = []
    for i in range(len(results["ids"][0])):
        distance = results["distances"][0][i]
        score = 1.0 - distance  # cosine distance → similarity
        hits.append({
            "chunk_id": results["ids"][0][i],
            "text": results["documents"][0][i],
            "score": round(score, 4),
            "metadata": results["metadatas"][0][i],
        })
    return hits
```

## Stable Chunk IDs

Use deterministic IDs so re-ingesting the same document does not create duplicates:
```python
chunk_id = "chunk_" + hashlib.sha256(f"{doc_path}:{chunk_index}".encode()).hexdigest()[:12]
```

ChromaDB's `upsert` is idempotent: if the ID exists and the content is the same, nothing changes.
