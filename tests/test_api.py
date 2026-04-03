import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi.testclient import TestClient
from hypothesis import given, settings
from hypothesis import strategies as st

from src.api.app import app
from src.models import (
    AgentState,
    MaskingResult,
    PIIEvent,
    RiskAssessment,
    RiskLevel,
)


def _make_valid_assessment() -> RiskAssessment:
    return RiskAssessment(
        risk_level=RiskLevel.LOW,
        justification="No significant risk detected.",
        regulatory_citations=[],
        source_doc_ids=[],
        risk_score=5,
    )


def _make_final_state(state: AgentState) -> AgentState:
    state["final_assessment"] = _make_valid_assessment()
    return state


# ---------------------------------------------------------------------------
# 10.3 – PII in query: masked_text (not raw) is forwarded to the graph
# ---------------------------------------------------------------------------

def test_analyze_pii_query_uses_masked_text_not_raw() -> None:
    """Unit test: POST /analyze with PII in query returns 200 and masked text was used (not raw)."""
    raw_ssn = "123-45-6789"
    redacted = "<REDACTED_SSN> is on file"

    mock_masker = MagicMock()
    mock_masker.mask.return_value = MaskingResult(
        anonymized_text=redacted,
        events=[
            PIIEvent(entity_type="US_SSN", start=0, end=11, replacement="<REDACTED_SSN>")
        ],
    )

    captured_state: dict = {}

    async def mock_graph_run(state: AgentState) -> AgentState:
        captured_state.update(state)
        return _make_final_state(state)

    mock_graph = MagicMock()
    mock_graph.run = mock_graph_run

    with (
        patch("src.api.app.masker", mock_masker),
        patch("src.api.app.graph", mock_graph),
    ):
        client = TestClient(app, raise_server_exceptions=False)
        response = client.post(
            "/analyze",
            json={"query": f"My SSN is {raw_ssn}", "document_ids": []},
        )

    assert response.status_code == 200
    assert captured_state.get("masked_text") == redacted
    assert raw_ssn not in captured_state.get("masked_text", "")


# ---------------------------------------------------------------------------
# 10.4 – Orchestrator timeout → 504
# ---------------------------------------------------------------------------

def test_analyze_returns_504_on_orchestrator_timeout() -> None:
    """Unit test: POST /analyze returns 504 when orchestrator times out."""

    async def timeout_run(state: AgentState) -> AgentState:
        raise asyncio.TimeoutError("graph timed out")

    mock_graph = MagicMock()
    mock_graph.run = timeout_run

    mock_masker = MagicMock()
    mock_masker.mask.return_value = MaskingResult(anonymized_text="some query", events=[])

    with (
        patch("src.api.app.masker", mock_masker),
        patch("src.api.app.graph", mock_graph),
    ):
        client = TestClient(app, raise_server_exceptions=False)
        response = client.post(
            "/analyze",
            json={"query": "some query", "document_ids": []},
        )

    assert response.status_code == 504


# ---------------------------------------------------------------------------
# 10.5 – Property 8: PII Masking Always Precedes LLM Invocation
# Feature: air-gapped-financial-risk-analysis, Property 8: PII Masking Always Precedes LLM Invocation
# ---------------------------------------------------------------------------

# **Validates: Requirements FR-3.1**
@settings(max_examples=50)
@given(ssn=st.from_regex(r"\d{3}-\d{2}-\d{4}", fullmatch=True))
def test_agent_state_masked_text_never_contains_raw_ssn(ssn: str) -> None:
    """Property 8: for any request containing PII, AgentState.masked_text does not contain original PII values."""
    query = f"Client SSN is {ssn} please review."
    redacted_query = query.replace(ssn, "<REDACTED_SSN>")

    mock_masker = MagicMock()
    mock_masker.mask.return_value = MaskingResult(
        anonymized_text=redacted_query,
        events=[
            PIIEvent(
                entity_type="US_SSN",
                start=query.index(ssn),
                end=query.index(ssn) + len(ssn),
                replacement="<REDACTED_SSN>",
            )
        ],
    )

    captured_state: dict = {}

    async def mock_graph_run(state: AgentState) -> AgentState:
        captured_state.update(state)
        return _make_final_state(state)

    mock_graph = MagicMock()
    mock_graph.run = mock_graph_run

    with (
        patch("src.api.app.masker", mock_masker),
        patch("src.api.app.graph", mock_graph),
    ):
        client = TestClient(app, raise_server_exceptions=False)
        client.post(
            "/analyze",
            json={"query": query, "document_ids": []},
        )

    assert ssn not in captured_state.get("masked_text", ""), (
        f"Raw SSN {ssn!r} found in masked_text: {captured_state.get('masked_text')!r}"
    )
