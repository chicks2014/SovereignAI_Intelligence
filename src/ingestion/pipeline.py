import hashlib
from pathlib import Path

from unstructured.partition.auto import partition

from ..models import Document, UnsupportedDocumentError


class IngestionPipeline:
    def ingest(self, path: Path) -> list[Document]:
        suffix = path.suffix.lower()

        if suffix == ".pdf":
            source_type = "sec_10k"
        elif suffix == ".csv":
            source_type = "swift_csv"
        else:
            raise UnsupportedDocumentError(f"Unsupported file type: {suffix!r}")

        doc_id = hashlib.sha256(path.read_bytes()).hexdigest()
        elements = partition(filename=str(path))
        chunks = [str(el) for el in elements if str(el).strip()]

        return [
            Document(
                doc_id=doc_id,
                source_type=source_type,
                chunks=chunks,
                metadata={"filename": path.name},
            )
        ]
