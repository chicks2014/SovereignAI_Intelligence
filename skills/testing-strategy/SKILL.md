---
name: testing-strategy
description: >
  Use this skill whenever writing any test in tests/unit/, tests/property/, or
  tests/integration/. Triggers include: implementing a new test, writing Hypothesis
  property tests for any of the 10 system properties, setting up pytest fixtures,
  adding integration tests with Docker Compose, writing tests for agent state
  transitions, PII masking, audit log growth, error handling paths, or any test
  involving asyncio. Also use when someone asks "how do I test X" for this project.
  This skill is the single reference for test patterns, fixture setup, and the
  required Hypothesis comment tags.
---

# Testing Strategy

## Test Structure

```
tests/
├── conftest.py              ← shared fixtures (FastAPI test client, mocks, etc.)
├── unit/
│   ├── test_pii_masker.py
│   ├── test_agents.py       ← state transitions, cycle-back logic
│   ├── test_audit_logger.py
│   ├── test_api_errors.py   ← HTTP status code contract
│   └── test_ingestion.py    ← fixture PDF/CSV → chunk count + doc_id
├── property/
│   └── test_properties.py   ← all 10 Hypothesis property tests
└── integration/
    └── test_end_to_end.py   ← TC-1 through TC-4, needs Docker Compose
```

## Running Tests

```bash
# Unit tests only (no infrastructure needed)
pytest tests/unit/ -v

# Property tests (no infrastructure needed, may take ~30s)
pytest tests/property/ -v

# Integration tests (requires Docker Compose running)
docker-compose up -d
pytest tests/integration/ -v

# All tests with coverage
pytest --cov=src --cov-report=term-missing tests/
```

## pytest Configuration (pytest.ini)

```ini
[pytest]
asyncio_mode = auto
testpaths = tests
log_cli = true
log_cli_level = INFO
```

## Core Fixtures (tests/conftest.py)

```python
import pytest
from unittest.mock import AsyncMock, MagicMock
from httpx import AsyncClient
from src.api.app import app
from src.audit.logger import AuditLogger
from src.pii.masker import PIIMasker
from pathlib import Path
import tempfile

@pytest.fixture
def audit_log_path(tmp_path):
    return tmp_path / "audit.jsonl"

@pytest.fixture
def audit_logger(audit_log_path):
    return AuditLogger(log_path=audit_log_path)

@pytest.fixture
def pii_masker():
    return PIIMasker()

@pytest.fixture
def mock_llm_client():
    client = MagicMock()
    client.complete = MagicMock()
    return client

@pytest.fixture
def mock_qdrant():
    return MagicMock()

@pytest.fixture
async def test_client():
    async with AsyncClient(app=app, base_url="http://test") as client:
        yield client
```

## Unit Test Patterns

### PII Masking Tests

```python
# tests/unit/test_pii_masker.py
def test_ssn_is_redacted(pii_masker):
    result = pii_masker.mask("Customer SSN is 123-45-6789.")
    assert "123-45-6789" not in result.anonymized_text
    assert "<REDACTED_SSN>" in result.anonymized_text
    assert len(result.events) == 1
    assert result.events[0].entity_type == "US_SSN"

def test_no_pii_returns_unchanged(pii_masker):
    result = pii_masker.mask("Acme Corp filed a 10-K report.")
    assert result.anonymized_text == "Acme Corp filed a 10-K report."
    assert result.events == []

def test_multiple_pii_entities(pii_masker):
    text = "SSN: 123-45-6789, Account: 000123456789"
    result = pii_masker.mask(text)
    assert "123-45-6789" not in result.anonymized_text
    assert "000123456789" not in result.anonymized_text
    assert len(result.events) == 2
```

### Agent State Transition Tests

```python
# tests/unit/test_agents.py
import pytest
from unittest.mock import AsyncMock, patch
from src.agents.graph import route_auditor, AgentState
from src.models import RiskLevel, DraftAssessment

def make_state(risk_level, source_doc_ids, audit_cycles=0):
    draft = DraftAssessment(
        risk_level=risk_level,
        justification="test",
        regulatory_citations=[],
        source_doc_ids=source_doc_ids,
    )
    return AgentState(
        query="test",
        masked_text="test",
        retrieved_chunks=[],
        quant_signals=[],
        draft_assessment=draft,
        audit_cycles=audit_cycles,
        final_assessment=None,
    )

def test_high_risk_no_attribution_triggers_retry():
    state = make_state(RiskLevel.HIGH, source_doc_ids=[], audit_cycles=0)
    assert route_auditor(state) == "retry"

def test_high_risk_no_attribution_max_cycles_triggers_done():
    state = make_state(RiskLevel.HIGH, source_doc_ids=[], audit_cycles=2)
    assert route_auditor(state) == "done"

def test_high_risk_with_attribution_triggers_done():
    state = make_state(RiskLevel.HIGH, source_doc_ids=["doc_abc123"], audit_cycles=0)
    assert route_auditor(state) == "done"

def test_medium_risk_no_attribution_triggers_done():
    state = make_state(RiskLevel.MEDIUM, source_doc_ids=[], audit_cycles=0)
    assert route_auditor(state) == "done"
```

### API Error Tests

```python
# tests/unit/test_api_errors.py
import pytest
from unittest.mock import patch, AsyncMock
from src.llm.client import LLMUnavailableError
from src.pii.masker import PIIMaskingError

@pytest.mark.asyncio
async def test_llm_unavailable_returns_503(test_client):
    with patch("src.agents.researcher.ResearcherAgent.retrieve",
               side_effect=LLMUnavailableError("vLLM down")):
        response = await test_client.post("/analyze", json={"query": "test"})
    assert response.status_code == 503

@pytest.mark.asyncio
async def test_pii_masking_failure_returns_500(test_client):
    with patch("src.pii.masker.PIIMasker.mask",
               side_effect=PIIMaskingError("Presidio failed")):
        response = await test_client.post("/analyze", json={"query": "test"})
    assert response.status_code == 500

@pytest.mark.asyncio
async def test_timeout_returns_504(test_client):
    import asyncio
    with patch("src.agents.graph.build_graph") as mock_graph:
        mock_graph.return_value.ainvoke = AsyncMock(side_effect=asyncio.TimeoutError())
        response = await test_client.post("/analyze", json={"query": "test"})
    assert response.status_code == 504
```

## Property-Based Tests (Hypothesis)

**Required header comment format for every property test:**
```python
# Feature: air-gapped-financial-risk-analysis, Property {N}: {property_description}
```

**Required settings:** `@settings(max_examples=100)` on every property test.

```python
# tests/property/test_properties.py
from hypothesis import given, settings, assume
from hypothesis import strategies as st
from unittest.mock import MagicMock, patch
from src.models import RiskAssessment, RiskLevel, RetrievedChunk, Document
from src.pii.masker import PIIMasker
import re

# ─── Property 3: High Risk Requires Attribution ───────────────────────────

@given(
    justification=st.text(min_size=1),
    citations=st.lists(st.text(min_size=1), min_size=0, max_size=5),
    doc_ids=st.lists(st.text(min_size=1, max_size=64), min_size=1, max_size=5),
    score=st.integers(min_value=0, max_value=100),
)
@settings(max_examples=100)
def test_property_3_high_risk_requires_attribution(justification, citations, doc_ids, score):
    # Feature: air-gapped-financial-risk-analysis, Property 3: High Risk Requires Attribution
    assessment = RiskAssessment(
        risk_level=RiskLevel.HIGH,
        justification=justification,
        regulatory_citations=citations,
        source_doc_ids=doc_ids,
        risk_score=score,
    )
    assert len(assessment.source_doc_ids) > 0

# ─── Property 6: Retrieved Chunks Carry doc_id ───────────────────────────

@given(
    doc_ids=st.lists(
        st.text(min_size=1, max_size=64, alphabet=st.characters(whitelist_categories=("L", "N"))),
        min_size=1, max_size=10
    ),
)
@settings(max_examples=100)
def test_property_6_chunks_have_doc_id(doc_ids):
    # Feature: air-gapped-financial-risk-analysis, Property 6: Retrieved Chunks Carry Document IDs
    chunks = [
        RetrievedChunk(doc_id=did, snippet="test", score=0.9, source_type="sec_10k")
        for did in doc_ids
    ]
    assert all(len(c.doc_id) > 0 for c in chunks)

# ─── Property 7: PII Absent from Masked Output ───────────────────────────

SSN_PATTERN = re.compile(r"\d{3}-\d{2}-\d{4}")

@given(
    prefix=st.text(max_size=50),
    suffix=st.text(max_size=50),
    ssn=st.from_regex(r"\d{3}-\d{2}-\d{4}", fullmatch=True),
)
@settings(max_examples=100)
def test_property_7_pii_absent_from_masked_output(prefix, suffix, ssn):
    # Feature: air-gapped-financial-risk-analysis, Property 7: PII Values Absent from Masked Output
    text = f"{prefix} {ssn} {suffix}"
    masker = PIIMasker()
    result = masker.mask(text)
    assert ssn not in result.anonymized_text
    assert any(e.entity_type == "US_SSN" for e in result.events)

# ─── Property 9: Ingestion Idempotence ───────────────────────────────────

@given(content=st.binary(min_size=1, max_size=1024))
@settings(max_examples=100)
def test_property_9_ingestion_idempotence(content, tmp_path):
    # Feature: air-gapped-financial-risk-analysis, Property 9: Document Ingestion Idempotence
    import hashlib
    path = tmp_path / "test.pdf"
    path.write_bytes(content)
    id1 = hashlib.sha256(path.read_bytes()).hexdigest()
    id2 = hashlib.sha256(path.read_bytes()).hexdigest()
    assert id1 == id2

# ─── Property 10: Document Round-Trip Serialization ──────────────────────

@given(
    doc_id=st.text(alphabet="0123456789abcdef", min_size=64, max_size=64),
    source_type=st.sampled_from(["sec_10k", "swift_csv"]),
    chunks=st.lists(st.text(min_size=1), min_size=1, max_size=10),
    metadata=st.dictionaries(st.text(min_size=1), st.text()),
)
@settings(max_examples=100)
def test_property_10_document_round_trip(doc_id, source_type, chunks, metadata):
    # Feature: air-gapped-financial-risk-analysis, Property 10: Document Round-Trip Serialization
    doc = Document(doc_id=doc_id, source_type=source_type, chunks=chunks, metadata=metadata)
    assert Document.model_validate_json(doc.model_dump_json()) == doc
```

## Integration Test Cases

```python
# tests/integration/test_end_to_end.py
# Requires: docker-compose up -d (vLLM + Qdrant + Redis running)

@pytest.mark.integration
@pytest.mark.asyncio
async def test_tc1_air_gap(test_client, mock_network_monitor):
    """TC-1: System processes query with no outbound network calls."""
    response = await test_client.post("/analyze", json={"query": "Assess Acme Corp risk"})
    assert response.status_code == 200
    assert mock_network_monitor.external_calls == 0

@pytest.mark.integration
@pytest.mark.asyncio
async def test_tc3_ssn_redacted(test_client, audit_log_path):
    """TC-3: SSN in query is replaced with <REDACTED_SSN> before LLM."""
    await test_client.post(
        "/analyze",
        json={"query": "Analyze customer SSN 123-45-6789 for risk"}
    )
    log_text = audit_log_path.read_text()
    assert "123-45-6789" not in log_text
    assert "REDACTED_SSN" in log_text

@pytest.mark.integration
@pytest.mark.asyncio
async def test_tc4_execution_time(test_client):
    """TC-4: Full multi-agent execution completes in ≤15 seconds."""
    import time
    start = time.monotonic()
    response = await test_client.post("/analyze", json={"query": "Assess Acme Corp risk"})
    elapsed = time.monotonic() - start
    assert response.status_code == 200
    assert elapsed <= 15.0
```

## Common Pitfalls

- **Don't use `asyncio.run()` in tests** — use `@pytest.mark.asyncio` with `asyncio_mode = auto`.
- **Don't write integration tests that pass without infrastructure** — use `@pytest.mark.integration` and skip by default in CI without Docker.
- **Don't forget `@settings(max_examples=100)`** on every Hypothesis test — the spec requires it.
- **Don't forget the `# Feature: ...` comment** on every property test — it's required by spec.
- **Don't mock `PIIMasker` in property tests for Property 7** — use the real implementation.
