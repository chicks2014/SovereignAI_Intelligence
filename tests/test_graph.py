import asyncio
from unittest.mock import MagicMock

import pytest
import pytest_asyncio
from hypothesis import given, settings
from hypothesis import strategies as st

from src.agents.graph import RiskGraph
from src.models import AgentState, RiskAssessment, RiskLevel


def _make_state(query: str, masked_text: str) -> AgentState:
    return {
        "query": query,
        "masked_text": masked_text,
        "retrieved_chunks": [],
        "quant_signals": [],
        "draft_assessment": None,
        "audit_cycles": 0,
        "final_assessment": None,
    }


def _make_valid_assessment() -> RiskAssessment:
    return RiskAssessment(
        risk_level=RiskLevel.LOW,
        justification="No significant risk detected.",
        regulatory_citations=[],
        source_doc_ids=[],
        risk_score=5,
    )


# Feature: air-gapped-financial-risk-analysis, Property 2: Agent Execution Order
@settings(max_examples=50)
@given(query=st.text(min_size=1), masked_text=st.text(min_size=1))
def test_agent_invocation_order_is_researcher_quant_auditor(
    query: str, masked_text: str
) -> None:
    """**Validates: Requirements FR-2.1**

    Property 2: For any request, agent invocation order is always
    Researcher → Quant → Auditor.
    """
    order: list[str] = []

    def make_run(name: str, set_final: bool = False):
        def run(state: AgentState) -> AgentState:
            order.append(name)
            if set_final:
                state["final_assessment"] = _make_valid_assessment()
            return state

        return run

    researcher = MagicMock()
    quant = MagicMock()
    auditor = MagicMock()

    researcher.run = MagicMock(side_effect=make_run("researcher"))
    quant.run = MagicMock(side_effect=make_run("quant"))
    auditor.run = MagicMock(side_effect=make_run("auditor", set_final=True))

    graph = RiskGraph(researcher=researcher, quant=quant, auditor=auditor)
    state = _make_state(query, masked_text)

    # hypothesis doesn't support async tests directly; use asyncio.run
    asyncio.run(graph.run(state))

    assert order == ["researcher", "quant", "auditor"], (
        f"Expected ['researcher', 'quant', 'auditor'], got {order}"
    )


@pytest.mark.asyncio
async def test_graph_raises_timeout_when_execution_exceeds_15_seconds() -> None:
    """Unit test: graph raises asyncio.TimeoutError when total execution exceeds 15s."""

    async def slow_run(state: AgentState) -> AgentState:
        await asyncio.sleep(20)
        return state

    researcher = MagicMock()
    quant = MagicMock()
    auditor = MagicMock()

    researcher.run = MagicMock(side_effect=slow_run)
    quant.run = MagicMock(side_effect=slow_run)
    auditor.run = MagicMock(side_effect=slow_run)

    graph = RiskGraph(researcher=researcher, quant=quant, auditor=auditor)
    state = _make_state("test query", "masked test query")

    with pytest.raises(asyncio.TimeoutError):
        await graph.run(state)
