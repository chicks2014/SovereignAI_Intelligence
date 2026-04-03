import asyncio

from ..ingestion.embedder import Embedder
from ..ingestion.store import VectorStore
from ..models import AgentState


class ResearcherAgent:
    def __init__(self, embedder: Embedder, vector_store: VectorStore) -> None:
        self.embedder = embedder
        self.vector_store = vector_store

    async def run(self, state: AgentState) -> AgentState:
        loop = asyncio.get_event_loop()
        # Embedding is CPU-bound; run in thread pool to avoid blocking the event loop
        query_embedding = await loop.run_in_executor(
            None, lambda: self.embedder.embed([state["masked_text"]])[0]
        )
        chunks = self.vector_store.search(query_embedding, top_k=5)
        return {**state, "retrieved_chunks": chunks}
