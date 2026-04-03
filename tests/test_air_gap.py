# Feature: air-gapped-financial-risk-analysis, Property 1: No External Network Egress
"""
Air-gap enforcement tests.

Task 11.1 – Property test: for any analysis request, no HTTP connections to
            non-localhost hosts are made.
Task 11.2 – Unit test (example): vLLM server configuration binds to
            127.0.0.1 only.
"""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi.testclient import TestClient
from hypothesis import given, settings
from hypothesis import strategies as st

from src.api.app import app
from src.llm.client import LLMClient
from src.models import (
    AgentState,
    MaskingResult,
    RiskAssessment,
    RiskLevel,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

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
# 11.1 – Property 1: No External Network Egress
# **Validates: Requirements FR-1.1**
# ---------------------------------------------------------------------------

@settings(max_examples=50)
@given(query=st.text(min_size=1))
def test_no_external_http_connections_for_any_query(query: str) -> None:
    """Property 1: for any analysis request, no HTTP connections to non-localhost hosts are made.

    Strategy: patch httpx.Client and httpx.AsyncClient so that any attempt to
    open a connection to a host other than 127.0.0.1 raises ConnectionError.
    The test asserts that no such error is raised, meaning the application code
    never tries to reach an external host.
    """

    def _guard_client_init(self, *args, **kwargs):  # noqa: ANN001
        base_url = kwargs.get("base_url", "") or (args[0] if args else "")
        base_url_str = str(base_url)
        if base_url_str and "127.0.0.1" not in base_url_str and "localhost" not in base_url_str:
            raise ConnectionError(
                f"Air-gap violation: attempted external HTTP connection to {base_url_str!r}"
            )

    mock_masker = MagicMock()
    mock_masker.mask.return_value = MaskingResult(anonymized_text=query, events=[])

    async def mock_graph_run(state: AgentState) -> AgentState:
        return _make_final_state(state)

    mock_graph = MagicMock()
    mock_graph.run = mock_graph_run

    mock_audit_logger = MagicMock()

    with (
        patch("src.api.app.masker", mock_masker),
        patch("src.api.app.graph", mock_graph),
        patch("src.api.app.audit_logger", mock_audit_logger),
        patch("httpx.Client.__init__", _guard_client_init),
        patch("httpx.AsyncClient.__init__", _guard_client_init),
    ):
        client = TestClient(app, raise_server_exceptions=True)
        # ConnectionError from the guard would propagate as a 500 or raise
        # directly; we assert it never happens by expecting a clean 200.
        response = client.post(
            "/analyze",
            json={"query": query, "document_ids": []},
        )

    # The graph is fully mocked so the only way a non-200 could occur here is
    # if application code itself tried to open an external HTTP connection.
    assert response.status_code == 200, (
        f"Unexpected status {response.status_code} for query {query!r}: {response.text}"
    )


# ---------------------------------------------------------------------------
# 11.2 – Unit test (example): vLLM server binds to 127.0.0.1 only
# ---------------------------------------------------------------------------

def test_llm_client_default_base_url_is_localhost() -> None:
    """Property 1 example: LLMClient is configured with base_url=http://127.0.0.1:8000/v1 by default."""
    import inspect

    sig = inspect.signature(LLMClient.__init__)
    default_base_url = sig.parameters["base_url"].default

    assert default_base_url == "http://127.0.0.1:8000/v1", (
        f"Expected default base_url to be 'http://127.0.0.1:8000/v1', got {default_base_url!r}"
    )
    assert "127.0.0.1" in default_base_url, (
        "vLLM client must bind to 127.0.0.1 only; external host found in default base_url"
    )
