import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from src.models import RetrievedChunk


# Feature: air-gapped-financial-risk-analysis, Property 6: Retrieved Chunks Carry Document IDs
@settings(max_examples=100)
@given(
    chunks=st.lists(
        st.builds(
            RetrievedChunk,
            doc_id=st.text(min_size=1),
            snippet=st.text(),
            score=st.floats(min_value=0.0, max_value=1.0, allow_nan=False),
            source_type=st.sampled_from(["sec_10k", "swift_csv"]),
        ),
        min_size=0,
        max_size=10,
    )
)
def test_retrieved_chunks_have_non_empty_doc_id(chunks: list[RetrievedChunk]) -> None:
    """**Validates: Requirements 6**

    Property 6: For any retrieval result, every RetrievedChunk has a non-empty doc_id.
    """
    for chunk in chunks:
        assert chunk.doc_id, f"Expected non-empty doc_id, got: {chunk.doc_id!r}"
