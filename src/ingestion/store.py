import uuid
from typing import Optional

from qdrant_client import QdrantClient
from qdrant_client.http import models as qmodels
from qdrant_client.http.exceptions import UnexpectedResponse

from ..models import Document, RetrievedChunk, VectorStoreError


class VectorStore:
    def __init__(
        self,
        host: str = "127.0.0.1",
        port: int = 6333,
        collection_name: str = "documents",
    ) -> None:
        self._client = QdrantClient(host=host, port=port)
        self._collection = collection_name
        # QdrantClient is lazy — probe now so callers get a clean VectorStoreError
        # rather than a raw httpx.ConnectError / DNS exception later.
        try:
            self._client.get_collections()
        except Exception as exc:
            raise VectorStoreError(
                f"Cannot reach Qdrant at {host}:{port}. "
                "Is Qdrant running? (docker-compose up -d qdrant)"
            ) from exc

    def _ensure_collection(self, vector_size: int) -> None:
        existing = {c.name for c in self._client.get_collections().collections}
        if self._collection not in existing:
            self._client.create_collection(
                collection_name=self._collection,
                vectors_config=qmodels.VectorParams(
                    size=vector_size,
                    distance=qmodels.Distance.COSINE,
                ),
            )

    def upsert(self, doc: Document, embeddings: list[list[float]]) -> None:
        if not embeddings:
            return
        try:
            self._ensure_collection(len(embeddings[0]))
            points = [
                qmodels.PointStruct(
                    id=str(uuid.uuid5(uuid.NAMESPACE_DNS, f"{doc.doc_id}:{i}")),
                    vector=embedding,
                    payload={
                        "doc_id": doc.doc_id,
                        "snippet": chunk,
                        "source_type": doc.source_type,
                    },
                )
                for i, (chunk, embedding) in enumerate(zip(doc.chunks, embeddings))
            ]
            self._client.upsert(collection_name=self._collection, points=points)
        except VectorStoreError:
            raise
        except Exception as exc:
            raise VectorStoreError(f"Upsert failed for doc {doc.doc_id}") from exc

    def search(self, query_embedding: list[float], top_k: int) -> list[RetrievedChunk]:
        try:
            results = self._client.search(
                collection_name=self._collection,
                query_vector=query_embedding,
                limit=top_k,
            )
            return [
                RetrievedChunk(
                    doc_id=hit.payload["doc_id"],
                    snippet=hit.payload["snippet"],
                    score=hit.score,
                    source_type=hit.payload["source_type"],
                )
                for hit in results
            ]
        except Exception as exc:
            raise VectorStoreError("Search failed") from exc
