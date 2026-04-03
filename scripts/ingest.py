"""
Data ingestion script — loads documents from data/ into Qdrant.

Usage (inside Docker):
    docker-compose --profile tools run --rm ingest

Usage (local, with venv active):
    python scripts/ingest.py
"""
import hashlib
import json
import os
import sys
import time
import uuid
from pathlib import Path

# Allow running from project root without installing the package
sys.path.insert(0, str(Path(__file__).parent.parent))

from qdrant_client import QdrantClient
from qdrant_client.http import models as qmodels
from sentence_transformers import SentenceTransformer

QDRANT_HOST = os.getenv("QDRANT_HOST", "127.0.0.1")
QDRANT_PORT = int(os.getenv("QDRANT_PORT", "6333"))
COLLECTION = "documents"
MODEL_NAME = "BAAI/bge-large-en-v1.5"
CHUNK_SIZE = 500  # characters per chunk
DATA_DIR = Path(__file__).parent.parent / "data"

_RETRY_ATTEMPTS = 10
_RETRY_DELAY_S = 3


# ─── Qdrant readiness wait ────────────────────────────────────────────────────

def wait_for_qdrant(client: QdrantClient) -> None:
    """Retry connecting to Qdrant until it is ready or retries are exhausted."""
    for attempt in range(1, _RETRY_ATTEMPTS + 1):
        try:
            client.get_collections()
            print(f"Qdrant ready (attempt {attempt})")
            return
        except Exception as exc:
            if attempt == _RETRY_ATTEMPTS:
                raise RuntimeError(
                    f"Cannot reach Qdrant at {QDRANT_HOST}:{QDRANT_PORT} after "
                    f"{_RETRY_ATTEMPTS} attempts.\n"
                    "Make sure Qdrant is running:\n"
                    "  docker-compose up -d qdrant\n"
                    "Or inside Docker Compose profiles:\n"
                    "  docker-compose --profile tools run --rm ingest"
                ) from exc
            print(
                f"  Qdrant not ready (attempt {attempt}/{_RETRY_ATTEMPTS}): {exc}. "
                f"Retrying in {_RETRY_DELAY_S}s..."
            )
            time.sleep(_RETRY_DELAY_S)


# ─── Text chunking ────────────────────────────────────────────────────────────

def chunk_text(text: str, size: int = CHUNK_SIZE) -> list[str]:
    """Split text into overlapping word-boundary chunks."""
    words = text.split()
    chunks, current = [], []
    length = 0
    for word in words:
        current.append(word)
        length += len(word) + 1
        if length >= size:
            chunks.append(" ".join(current))
            current = current[-20:]  # 20-word overlap
            length = sum(len(w) + 1 for w in current)
    if current:
        chunks.append(" ".join(current))
    return chunks


def doc_id_from_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


# ─── File-type parsers ────────────────────────────────────────────────────────

def ingest_txt(path: Path) -> tuple[str, list[str], dict]:
    raw = path.read_bytes()
    text = raw.decode("utf-8", errors="replace")
    chunks = chunk_text(text)
    return doc_id_from_bytes(raw), chunks, {"filename": path.name, "source_type": "sec_10k"}


def ingest_csv(path: Path) -> tuple[str, list[str], dict]:
    raw = path.read_bytes()
    lines = raw.decode("utf-8", errors="replace").splitlines()
    header = lines[0] if lines else ""
    # Each data row becomes its own chunk for granular retrieval
    chunks = [f"{header}\n{line}" for line in lines[1:] if line.strip()]
    return doc_id_from_bytes(raw), chunks, {"filename": path.name, "source_type": "swift_csv"}


def _flatten_json(obj, prefix: str = "") -> list[str]:
    """Recursively flatten a JSON object into 'key: value' lines."""
    lines = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            full_key = f"{prefix}.{k}" if prefix else k
            if isinstance(v, (dict, list)):
                lines.extend(_flatten_json(v, full_key))
            else:
                lines.append(f"{full_key}: {v}")
    elif isinstance(obj, list):
        for i, item in enumerate(obj):
            lines.extend(_flatten_json(item, f"{prefix}[{i}]"))
    else:
        lines.append(f"{prefix}: {obj}")
    return lines


def ingest_json(path: Path) -> tuple[str, list[str], dict]:
    """
    Parse an AML/transaction JSON log into text chunks suitable for semantic search.

    Top-level keys each become a separate chunk so the Researcher can retrieve
    specific sections (wire_details, structuring_pattern, risk_scores, etc.)
    without noise from unrelated fields.
    """
    raw = path.read_bytes()
    data = json.loads(raw.decode("utf-8", errors="replace"))

    chunks: list[str] = []

    if isinstance(data, dict):
        for section_key, section_value in data.items():
            lines = _flatten_json(section_value, section_key)
            text = "\n".join(lines)
            # Split large sections further if needed
            if len(text) > CHUNK_SIZE * 2:
                chunks.extend(chunk_text(text))
            else:
                chunks.append(text)
    else:
        # JSON array — treat the whole thing as text
        chunks = chunk_text(json.dumps(data, indent=2))

    return doc_id_from_bytes(raw), chunks, {"filename": path.name, "source_type": "swift_csv"}


# ─── Main ─────────────────────────────────────────────────────────────────────

def main() -> None:
    print(f"Connecting to Qdrant at {QDRANT_HOST}:{QDRANT_PORT}...")
    client = QdrantClient(host=QDRANT_HOST, port=QDRANT_PORT)
    wait_for_qdrant(client)

    print(f"Loading embedding model: {MODEL_NAME}")
    model = SentenceTransformer(MODEL_NAME)
    vector_size = model.get_sentence_embedding_dimension()

    # Create collection if needed
    existing = {c.name for c in client.get_collections().collections}
    if COLLECTION not in existing:
        print(f"Creating collection '{COLLECTION}' (dim={vector_size})")
        client.create_collection(
            collection_name=COLLECTION,
            vectors_config=qmodels.VectorParams(
                size=vector_size,
                distance=qmodels.Distance.COSINE,
            ),
        )
    else:
        print(f"Collection '{COLLECTION}' already exists")

    # Find all supported files in data/
    files = (
        list(DATA_DIR.glob("*.txt"))
        + list(DATA_DIR.glob("*.csv"))
        + list(DATA_DIR.glob("*.json"))
    )
    if not files:
        print(f"No .txt, .csv, or .json files found in {DATA_DIR}")
        return

    total_points = 0
    for path in sorted(files):
        print(f"\nIngesting: {path.name}  ({path.suffix})")
        if path.suffix == ".txt":
            doc_id, chunks, meta = ingest_txt(path)
        elif path.suffix == ".csv":
            doc_id, chunks, meta = ingest_csv(path)
        elif path.suffix == ".json":
            doc_id, chunks, meta = ingest_json(path)
        else:
            continue

        print(f"  doc_id      : {doc_id[:16]}...")
        print(f"  source_type : {meta['source_type']}")
        print(f"  chunks      : {len(chunks)}")

        embeddings = model.encode(chunks, show_progress_bar=True).tolist()

        points = [
            qmodels.PointStruct(
                id=str(uuid.uuid5(uuid.NAMESPACE_DNS, f"{doc_id}:{i}")),
                vector=emb,
                payload={
                    "doc_id": doc_id,
                    "snippet": chunk,
                    "source_type": meta["source_type"],
                    "filename": meta["filename"],
                },
            )
            for i, (chunk, emb) in enumerate(zip(chunks, embeddings))
        ]

        client.upsert(collection_name=COLLECTION, points=points)
        total_points += len(points)
        print(f"  upserted {len(points)} vectors")

    print(f"\nDone. Total vectors upserted: {total_points}")
    info = client.get_collection(COLLECTION)
    print(f"Collection '{COLLECTION}' now has {info.points_count} points")


if __name__ == "__main__":
    main()
