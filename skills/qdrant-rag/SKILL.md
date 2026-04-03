---
name: qdrant-rag
description: >
  Use this skill whenever writing or editing the Researcher agent (src/agents/researcher.py),
  the document ingestion pipeline (src/ingestion/pipeline.py), or any code that
  reads from or writes to Qdrant. Triggers include: adding new metadata filters,
  changing the embedding model, tuning HNSW retrieval parameters, debugging
  vector upsert failures, or implementing the top-K retrieval logic. Also use
  when verifying that every RetrievedChunk has a non-empty doc_id (Property 6).
  This skill covers local Qdrant only — no cloud Qdrant clusters.
---

# Qdrant Vector Store — Local RAG

## Air-Gap Rule

Qdrant must bind to `127.0.0.1:6333` only. The Docker Compose service must not
publish port 6333 to `0.0.0.0`.

```yaml
# docker-compose.yml
services:
  qdrant:
    image: qdrant/qdrant:latest
    ports:
      - "127.0.0.1:6333:6333"   # ✅ loopback only
    volumes:
      - ./data/qdrant:/qdrant/storage
```

## Collection Setup

Create the collection once at startup (idempotent):

```python
from qdrant_client import QdrantClient
from qdrant_client.models import Distance, VectorParams

COLLECTION_NAME = "financial_docs"
EMBEDDING_DIM = 1024   # BAAI/bge-large-en-v1.5 output dimension

def init_collection(client: QdrantClient) -> None:
    if not client.collection_exists(COLLECTION_NAME):
        client.create_collection(
            collection_name=COLLECTION_NAME,
            vectors_config=VectorParams(
                size=EMBEDDING_DIM,
                distance=Distance.COSINE,
            ),
        )
```

## Embedding Model

Model: `BAAI/bge-large-en-v1.5` — runs locally via `sentence-transformers`.

```python
from sentence_transformers import SentenceTransformer

class EmbeddingService:
    MODEL_NAME = "BAAI/bge-large-en-v1.5"

    def __init__(self) -> None:
        self._model = SentenceTransformer(self.MODEL_NAME)

    def embed(self, text: str) -> list[float]:
        return self._model.encode(text, normalize_embeddings=True).tolist()

    def embed_batch(self, texts: list[str]) -> list[list[float]]:
        return self._model.encode(
            texts, normalize_embeddings=True, batch_size=32
        ).tolist()
```

Always `normalize_embeddings=True` — cosine similarity requires unit vectors.

## Document Ingestion

```python
# src/ingestion/pipeline.py
import hashlib
from pathlib import Path
from qdrant_client.models import PointStruct
from src.models import Document

class IngestionPipeline:
    CHUNK_SIZE = 512        # characters per chunk
    CHUNK_OVERLAP = 64      # overlap between adjacent chunks

    def ingest(self, path: Path) -> list[Document]:
        """
        Parse → chunk → embed → upsert.
        Returns list[Document] with stable doc_id values.
        """
        raw_bytes = path.read_bytes()
        doc_id = hashlib.sha256(raw_bytes).hexdigest()  # stable, deterministic
        ...

    def _upsert(self, doc: Document, embeddings: list[list[float]]) -> None:
        points = [
            PointStruct(
                id=f"{doc.doc_id}_{i}",   # must be unique per chunk
                vector=embedding,
                payload={
                    "doc_id": doc.doc_id,           # REQUIRED — never omit
                    "source_type": doc.source_type,
                    "jurisdiction": doc.metadata.get("jurisdiction", ""),
                    "entity_name": doc.metadata.get("entity_name", ""),
                    "chunk_index": i,
                    "snippet": doc.chunks[i],
                }
            )
            for i, embedding in enumerate(embeddings)
        ]
        self._qdrant.upsert(collection_name=COLLECTION_NAME, points=points)
```

**Critical:** `doc_id` must always be in the payload. A chunk without `doc_id`
in its metadata will violate Property 6 and fail the Researcher's return contract.

## doc_id Stability (Idempotence)

`doc_id` is computed as `SHA-256(raw_bytes)`. The same file ingested twice
produces the same `doc_id`. This satisfies Property 9.

```python
doc_id = hashlib.sha256(path.read_bytes()).hexdigest()
```

Never use `uuid4()`, timestamps, or file paths as `doc_id` — these break idempotence.

## Retrieval (Researcher Agent)

```python
from qdrant_client.models import Filter, FieldCondition, MatchValue
from src.models import RetrievedChunk

class ResearcherAgent:
    TOP_K = 5

    async def retrieve(self, masked_query: str) -> list[RetrievedChunk]:
        query_vector = self._embedder.embed(masked_query)

        results = self._qdrant.search(
            collection_name=COLLECTION_NAME,
            query_vector=query_vector,
            limit=self.TOP_K,
            with_payload=True,
        )

        chunks = []
        for hit in results:
            doc_id = hit.payload.get("doc_id", "")
            if not doc_id:
                raise VectorStoreError(f"Retrieved chunk missing doc_id: {hit.id}")
            chunks.append(RetrievedChunk(
                doc_id=doc_id,
                snippet=hit.payload["snippet"],
                score=hit.score,
                source_type=hit.payload["source_type"],
            ))
        return chunks
```

**Always raise `VectorStoreError`** if `doc_id` is missing — never silently skip.

## Metadata Filters

Filter by jurisdiction or entity when the analysis request specifies document IDs:

```python
results = self._qdrant.search(
    collection_name=COLLECTION_NAME,
    query_vector=query_vector,
    query_filter=Filter(
        must=[
            FieldCondition(
                key="entity_name",
                match=MatchValue(value="Acme Corp")
            )
        ]
    ),
    limit=TOP_K,
)
```

## Error Classes

```python
class VectorStoreError(Exception):
    """Raised when Qdrant is unreachable or returns invalid data."""
    pass
```

Map to HTTP 503 in the FastAPI gateway.

## Common Pitfalls

- **Don't use `uuid4()` for doc_id** — breaks ingestion idempotence (Property 9).
- **Don't skip `doc_id` in payload** — violates Property 6 and breaks attribution.
- **Don't call `embed()` on raw (unmasked) text** — always embed `masked_text`.
- **Don't create collection on every request** — call `init_collection()` once at startup.
- **Don't use `0.0.0.0` for Qdrant host** — air-gap violation.
