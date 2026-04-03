from unittest.mock import MagicMock

import pytest

from src.agents.quant import QuantAgent


@pytest.fixture
def agent():
    return QuantAgent(llm_client=MagicMock())


# Task 7.2 — 3 qualifying deposits within 24h should be flagged
def test_smurfing_detected_with_three_deposits(agent):
    chunk = (
        "entity=ACME,amount=9500,timestamp=2024-01-01T10:00:00\n"
        "entity=ACME,amount=9000,timestamp=2024-01-01T14:00:00\n"
        "entity=ACME,amount=8500,timestamp=2024-01-01T20:00:00\n"
    )
    result = agent._detect_smurfing([chunk])
    assert len(result) > 0
    assert any(hit["entity_name"] == "ACME" for hit in result)


# Task 7.3 — only 2 qualifying deposits should not be flagged
def test_smurfing_not_detected_with_two_deposits(agent):
    chunk = (
        "entity=ACME,amount=9500,timestamp=2024-01-01T10:00:00\n"
        "entity=ACME,amount=9000,timestamp=2024-01-01T14:00:00\n"
    )
    result = agent._detect_smurfing([chunk])
    assert result == []
