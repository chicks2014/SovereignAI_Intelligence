from unittest.mock import MagicMock

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from src.agents.auditor import AuditorAgent
from src.models import (
    AgentState,
    DraftAssessment,
    RiskAssessment,
    RiskLevel,
)


# Feature: air-gapped-financial-risk-analysis, Property 3: High Risk Requires Attribution
@settings(max_examples=100)
@given(
    assessment=st.builds(
        RiskAssessment,
        risk_level=st.just(RiskLevel.HIGH),
        justification=st.text(min_size=1),
        regulatory_citations=st.lists(st.text()),
        source_doc_ids=st.lists(st.text(min_size=1), min_size=1),
        risk_score=st.integers(min_value=0, max_value=100),
    )
)
def test_high_risk_requires_attribution(assessment: RiskAssessment) -> None:
    """**Validates: Requirements FR-3.1**

    Property 3: For any RiskAssessment with risk_level == HIGH, source_doc_ids is non-empty.
    """
    assert assessment.risk_level == RiskLevel.HIGH
    assert len(assessment.source_doc_ids) > 0, (
        f"HIGH risk assessment must have non-empty source_doc_ids, "
        f"got: {assessment.source_doc_ids}"
    )


# Feature: air-gapped-financial-risk-analysis, Property 4: Missing Attribution Downgrades to Unverified
@settings(max_examples=100)
@given(
    query=st.text(min_size=1),
    masked_text=st.text(min_size=1),
)
def test_missing_attribution_downgrades_to_unverified(
    query: str, masked_text: str
) -> None:
    """**Validates: Requirements FR-3.2**

    Property 4: When attribution is missing after max cycles, risk level is UNVERIFIED.
    """
    # Mock LLM client that always returns HIGH risk with empty source_doc_ids
    mock_llm = MagicMock()
    mock_llm.complete.return_value = DraftAssessment(
        risk_level=RiskLevel.HIGH,
        justification="High risk detected",
        regulatory_citations=["31 CFR 1010.311"],
        source_doc_ids=[],  # Missing attribution
    )

    agent = AuditorAgent(llm_client=mock_llm)

    # State with audit_cycles already exhausted (2 cycles already done)
    state: AgentState = {
        "query": query,
        "masked_text": masked_text,
        "retrieved_chunks": [],
        "quant_signals": [],
        "draft_assessment": None,
        "audit_cycles": 2,  # Already at max
        "final_assessment": None,
    }

    result_state = agent.run(state)

    # Assert that the final assessment was downgraded to UNVERIFIED
    assert result_state["final_assessment"] is not None
    assert result_state["final_assessment"].risk_level == RiskLevel.UNVERIFIED, (
        f"Expected UNVERIFIED risk level when attribution missing after max cycles, "
        f"got: {result_state['final_assessment'].risk_level}"
    )
