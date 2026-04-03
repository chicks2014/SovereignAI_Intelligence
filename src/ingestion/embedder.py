from sentence_transformers import SentenceTransformer


class Embedder:
    def __init__(self) -> None:
        self.model = SentenceTransformer("BAAI/bge-large-en-v1.5")

    def embed(self, chunks: list[str]) -> list[list[float]]:
        return self.model.encode(chunks).tolist()
