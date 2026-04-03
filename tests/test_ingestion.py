"""Unit tests for IngestionPipeline.ingest()"""
import os
import tempfile
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from src.ingestion.pipeline import IngestionPipeline
from src.models import Document

_pipeline = IngestionPipeline()


@pytest.fixture
def pipeline():
    return IngestionPipeline()


def test_ingest_pdf_doc_id_and_chunks_non_empty(tmp_path, pipeline):
    pdf_file: Path = tmp_path / "test_filing.pdf"
    pdf_file.write_bytes(b"%PDF-1.4 fake pdf content")

    fake_element = MagicMock()
    fake_element.__str__ = lambda self: "SEC 10-K chunk text"

    with patch("src.ingestion.pipeline.partition", return_value=[fake_element]):
        docs = pipeline.ingest(pdf_file)

    assert len(docs) == 1
    doc = docs[0]
    assert isinstance(doc.doc_id, str) and len(doc.doc_id) > 0
    assert len(doc.chunks) > 0


def test_ingest_csv_doc_id_and_chunks_non_empty(tmp_path, pipeline):
    csv_file: Path = tmp_path / "transactions.csv"
    csv_file.write_text("account,amount,currency\nACC001,9999,USD\nACC002,8888,EUR")

    fake_element = MagicMock()
    fake_element.__str__ = lambda self: "SWIFT transaction row"

    with patch("src.ingestion.pipeline.partition", return_value=[fake_element]):
        docs = pipeline.ingest(csv_file)

    assert len(docs) == 1
    doc = docs[0]
    assert isinstance(doc.doc_id, str) and len(doc.doc_id) > 0
    assert len(doc.chunks) > 0


# Feature: air-gapped-financial-risk-analysis, Property 9: Document Ingestion Idempotence
@settings(max_examples=100)
@given(file_bytes=st.binary(min_size=1))
def test_ingest_same_bytes_produces_identical_doc_id(file_bytes):
    """**Validates: Requirements 4.5** - ingesting the same file bytes twice produces identical doc_id."""
    fake_element = MagicMock()
    fake_element.__str__ = lambda self: "fake chunk"

    fd, tmp_path = tempfile.mkstemp(suffix=".pdf")
    try:
        os.write(fd, file_bytes)
        os.close(fd)
        path = Path(tmp_path)

        with patch("src.ingestion.pipeline.partition", return_value=[fake_element]):
            docs_first = _pipeline.ingest(path)

        with patch("src.ingestion.pipeline.partition", return_value=[fake_element]):
            docs_second = _pipeline.ingest(path)

        assert docs_first[0].doc_id == docs_second[0].doc_id
    finally:
        os.unlink(tmp_path)


# Feature: air-gapped-financial-risk-analysis, Property 10: Document Round-Trip Serialization
@settings(max_examples=100)
@given(
    doc=st.builds(
        Document,
        doc_id=st.text(min_size=1, alphabet=st.characters(whitelist_categories=("Lu", "Ll", "Nd"))),
        source_type=st.sampled_from(["sec_10k", "swift_csv"]),
        chunks=st.lists(st.text(min_size=1), min_size=1, max_size=5),
        metadata=st.dictionaries(st.text(min_size=1), st.text()),
    )
)
def test_document_serialization_round_trip(doc):
    """**Validates: Requirements 4.6** - Document serializes and deserializes back to an equal object."""
    serialized = doc.model_dump_json()
    deserialized = Document.model_validate_json(serialized)
    assert deserialized == doc
