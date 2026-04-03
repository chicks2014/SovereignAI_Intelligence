---
name: document-ingestion
description: >
  Use this skill whenever writing or editing src/ingestion/pipeline.py or any
  code that parses SEC 10-K PDFs or SWIFT transaction CSVs. Triggers include:
  adding support for a new document format, debugging Unstructured.io parsing
  failures, changing chunk size or overlap, verifying doc_id stability across
  duplicate ingestions, or writing ingestion-related tests. Also use when the
  Document Pydantic model needs updating or when checking ingestion idempotence
  (Property 9) and round-trip serialization (Property 10).
---

# Document Ingestion Pipeline

## Supported Formats

| Format | Parser | `source_type` value |
|---|---|---|
| SEC 10-K filings (PDF) | `unstructured.io` | `"sec_10k"` |
| SWIFT transaction logs (CSV) | `pandas` / stdlib csv | `"swift_csv"` |

Any other format raises `UnsupportedDocumentError` → HTTP 415.

## Document Model

```python
# src/models.py
class Document(BaseModel):
    doc_id: str               # SHA-256 of raw file bytes — stable, deterministic
    source_type: Literal["sec_10k", "swift_csv"]
    chunks: list[str]         # text segments, each ~512 characters
    metadata: dict            # jurisdiction, entity_name, filing_date, etc.
```

## IngestionPipeline Interface

```python
# src/ingestion/pipeline.py
from pathlib import Path
from src.models import Document

class IngestionPipeline:
    CHUNK_SIZE = 512      # target characters per chunk
    CHUNK_OVERLAP = 64    # overlap to preserve sentence boundaries

    def ingest(self, path: Path) -> list[Document]:
        """
        Parses, chunks, embeds, and upserts a single file.
        Returns list[Document] (usually one, unless multi-entity CSV).
        Raises UnsupportedDocumentError for unknown file types.
        """
        ...
```

## doc_id Computation (Idempotence)

`doc_id` MUST be `SHA-256(raw_bytes)`. No other scheme is acceptable.

```python
import hashlib

def compute_doc_id(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()
```

**Why SHA-256?** Ingesting the same file twice produces the same `doc_id`,
so Qdrant upserts are idempotent — no duplicate vectors. This satisfies Property 9.

Never use: `uuid4()`, `path.name`, `time.time()`, or any non-deterministic value.

## SEC 10-K PDF Parsing

```python
from unstructured.partition.pdf import partition_pdf
from unstructured.chunking.title import chunk_by_title

def parse_sec_10k(path: Path) -> tuple[list[str], dict]:
    """Returns (chunks, metadata)."""
    elements = partition_pdf(str(path), strategy="hi_res")
    chunks_elements = chunk_by_title(
        elements,
        max_characters=512,
        overlap=64,
    )
    chunks = [str(el) for el in chunks_elements if str(el).strip()]

    metadata = {
        "source_type": "sec_10k",
        "jurisdiction": extract_jurisdiction(elements),   # custom extractor
        "entity_name": extract_entity_name(elements),
        "filing_date": extract_filing_date(elements),
    }
    return chunks, metadata
```

Use `strategy="hi_res"` for accurate table and header extraction from complex PDFs.
For faster processing at lower accuracy: `strategy="fast"`.

## SWIFT CSV Parsing

```python
import csv
from io import StringIO

SWIFT_REQUIRED_COLUMNS = {
    "transaction_id", "entity_name", "amount_usd",
    "timestamp", "account_number", "jurisdiction"
}

def parse_swift_csv(path: Path) -> tuple[list[str], dict]:
    """Returns (chunks, metadata). One chunk per transaction row."""
    raw_text = path.read_text(encoding="utf-8")
    reader = csv.DictReader(StringIO(raw_text))

    # Validate columns
    columns = set(reader.fieldnames or [])
    missing = SWIFT_REQUIRED_COLUMNS - columns
    if missing:
        raise UnsupportedDocumentError(f"SWIFT CSV missing columns: {missing}")

    chunks = []
    for row in reader:
        # Represent each transaction as a readable text chunk for the LLM
        chunk = (
            f"Transaction {row['transaction_id']}: "
            f"{row['entity_name']} transferred ${row['amount_usd']} "
            f"on {row['timestamp']} "
            f"(account: {row['account_number']}, jurisdiction: {row['jurisdiction']})"
        )
        chunks.append(chunk)

    metadata = {
        "source_type": "swift_csv",
        "entity_name": "mixed",    # CSV may contain multiple entities
        "jurisdiction": "mixed",
    }
    return chunks, metadata
```

**Note:** `account_number` in SWIFT CSV is PII. The PII masking layer handles
the final query text, but if account numbers appear in chunk text, they should
also be masked before chunks are stored in Qdrant. Add a post-processing step
to run `PIIMasker.mask()` on each chunk during ingestion.

## Chunking Strategy

For PDFs, prefer `chunk_by_title` (Unstructured's semantic chunker) over
fixed-size splitting — it respects section boundaries.

For CSVs, one row = one chunk. Do not merge rows.

## Error Classes

```python
class UnsupportedDocumentError(Exception):
    """Raised when file extension or content type is not sec_10k or swift_csv."""
    pass
```

## Round-Trip Serialization (Property 10)

`Document` must serialize and deserialize cleanly:

```python
# This must always hold:
doc = pipeline.ingest(path)[0]
assert Document.model_validate_json(doc.model_dump_json()) == doc
```

Avoid storing non-serializable objects (e.g., numpy arrays, file handles) in
`metadata`. Store only JSON-safe primitives.

## Bulk Ingestion

```python
def ingest_vault(vault_dir: Path) -> list[Document]:
    pipeline = IngestionPipeline(qdrant_client, embedder)
    docs = []
    for path in vault_dir.iterdir():
        if path.suffix == ".pdf":
            docs.extend(pipeline.ingest(path))
        elif path.suffix == ".csv":
            docs.extend(pipeline.ingest(path))
        else:
            structlog.get_logger().warning("skipped_file", path=str(path))
    return docs
```

## Common Pitfalls

- **Don't use `uuid4()` for `doc_id`** — breaks idempotence (Property 9).
- **Don't store numpy arrays in `metadata`** — breaks round-trip JSON (Property 10).
- **Don't skip PII masking on CSV chunks** — account numbers in chunk text reach Qdrant.
- **Don't use `strategy="ocr_only"` for 10-K PDFs** — loses structured table data.
- **Don't merge SWIFT CSV rows into single chunks** — loses individual transaction granularity needed for smurfing detection.
