---
name: pydantic-schemas
description: >
  Use this skill whenever writing or editing src/models.py, adding new Pydantic
  models, changing field definitions, or ensuring the output schema contract is
  correctly enforced. Triggers include: adding a new field to RiskAssessment,
  modifying AgentState, writing schema validation tests, debugging Instructor
  output failures, or ensuring the attribution invariant (High Risk requires
  non-empty source_doc_ids) is encoded in the model. All models must live in
  src/models.py — never define models elsewhere.
---

# Pydantic Schemas — Single Source of Truth

## Core Principle

All data models live in `src/models.py`. Never define a Pydantic model in an
agent file, API file, or test file. Import from `src.models` everywhere.

## Complete Model Reference

```python
# src/models.py
from pydantic import BaseModel, Field, model_validator
from enum import Enum
from typing import Literal, Annotated

# ── Enums ──────────────────────────────────────────────────────────────────

class RiskLevel(str, Enum):
    HIGH       = "High Risk"
    MEDIUM     = "Medium Risk"
    LOW        = "Low Risk"
    UNVERIFIED = "Unverified Risk"

# ── PII Masking ────────────────────────────────────────────────────────────

class PIIEvent(BaseModel):
    entity_type: str    # "US_SSN" or "US_BANK_NUMBER"
    start: int          # char offset in ORIGINAL text
    end: int            # char offset in ORIGINAL text
    replacement: str    # "<REDACTED_SSN>" or "<REDACTED_BANK_ACCT>"

class MaskingResult(BaseModel):
    anonymized_text: str
    events: list[PIIEvent]

# ── Retrieval ──────────────────────────────────────────────────────────────

class RetrievedChunk(BaseModel):
    doc_id: str = Field(min_length=1)   # enforces non-empty at model level
    snippet: str
    score: float = Field(ge=0.0, le=1.0)
    source_type: Literal["sec_10k", "swift_csv"]

# ── Quant Analysis ────────────────────────────────────────────────────────

class QuantSignal(BaseModel):
    signal_type: str    # e.g. "smurfing", "round_tripping", "layering"
    entity_name: str
    evidence: str       # human-readable description of the detected pattern

# ── Risk Assessment ───────────────────────────────────────────────────────

class DraftAssessment(BaseModel):
    """Intermediate result produced by the Auditor before source validation."""
    risk_level: RiskLevel
    justification: str
    regulatory_citations: list[str]
    source_doc_ids: list[str]

class RiskAssessment(BaseModel):
    """Final validated output. Attribution invariant is enforced here."""
    risk_level: RiskLevel
    justification: str
    regulatory_citations: list[str]
    source_doc_ids: list[str]
    risk_score: int = Field(ge=0, le=100)

    @model_validator(mode="after")
    def check_attribution_invariant(self) -> "RiskAssessment":
        """High Risk MUST have source attribution."""
        if self.risk_level == RiskLevel.HIGH and not self.source_doc_ids:
            raise ValueError(
                "RiskAssessment with risk_level='High Risk' must have "
                "non-empty source_doc_ids. Use 'Unverified Risk' if "
                "attribution cannot be established."
            )
        return self

# ── Documents ────────────────────────────────────────────────────────────

class Document(BaseModel):
    doc_id: str = Field(min_length=64, max_length=64)  # SHA-256 hex = 64 chars
    source_type: Literal["sec_10k", "swift_csv"]
    chunks: list[str] = Field(min_length=1)
    metadata: dict

# ── API ───────────────────────────────────────────────────────────────────

class AnalysisRequest(BaseModel):
    query: str = Field(min_length=1, max_length=4096)
    document_ids: list[str] = Field(default_factory=list)

# ── Audit ─────────────────────────────────────────────────────────────────

class AuditEntry(BaseModel):
    timestamp: str
    event_type: Literal["pii_mask", "risk_flag", "agent_cycle", "final_result", "error"]
    payload: dict
```

## Attribution Invariant

The `@model_validator` on `RiskAssessment` encodes the invariant from the spec:

> When `risk_level == "High Risk"`, `source_doc_ids` MUST be non-empty.

This means trying to construct a `RiskAssessment(risk_level=RiskLevel.HIGH, source_doc_ids=[])`
will raise a `ValidationError` at runtime. The Auditor agent must catch this and
downgrade to `UNVERIFIED` instead.

```python
# In AuditorAgent.evaluate():
try:
    assessment = RiskAssessment(**llm_output)
except ValidationError as e:
    if "source_doc_ids" in str(e):
        # Downgrade — don't raise
        assessment = RiskAssessment(
            **{**llm_output, "risk_level": RiskLevel.UNVERIFIED, "source_doc_ids": []}
        )
    else:
        raise
```

## Field Constraints Summary

| Model | Field | Constraint |
|---|---|---|
| `RetrievedChunk` | `doc_id` | `min_length=1` |
| `RetrievedChunk` | `score` | `ge=0.0, le=1.0` |
| `RiskAssessment` | `risk_score` | `ge=0, le=100` |
| `RiskAssessment` | `source_doc_ids` | non-empty when `HIGH` (validator) |
| `Document` | `doc_id` | `min_length=64, max_length=64` (SHA-256) |
| `Document` | `chunks` | `min_length=1` |
| `AnalysisRequest` | `query` | `min_length=1, max_length=4096` |

## Instructor Schema Enforcement

`Instructor` uses the Pydantic model to validate LLM JSON output. If the LLM
produces a `RiskAssessment` with `risk_level="High Risk"` and empty `source_doc_ids`,
the `model_validator` fires during Instructor's deserialization — Instructor retries.

This is intentional. Let Instructor retry first (up to 3 times); only downgrade
to `UNVERIFIED` in the Auditor logic after retries are exhausted.

## Adding New Models

1. Add the class to `src/models.py` only.
2. Add field constraints (`Field(...)`) immediately — don't add them later.
3. Add a `@model_validator` for any cross-field invariants.
4. Update the import in every file that needs it.
5. Add a round-trip serialization test: `assert Model.model_validate_json(m.model_dump_json()) == m`.

## Round-Trip Test Pattern (Property 10)

```python
from hypothesis import given, settings
from hypothesis import strategies as st
from src.models import Document

@given(
    doc_id=st.text(alphabet="0123456789abcdef", min_size=64, max_size=64),
    source_type=st.sampled_from(["sec_10k", "swift_csv"]),
    chunks=st.lists(st.text(min_size=1), min_size=1, max_size=20),
    metadata=st.dictionaries(st.text(), st.text()),
)
@settings(max_examples=100)
def test_document_round_trip(doc_id, source_type, chunks, metadata):
    # Feature: air-gapped-financial-risk-analysis, Property 10: Document round-trip serialization
    doc = Document(doc_id=doc_id, source_type=source_type, chunks=chunks, metadata=metadata)
    assert Document.model_validate_json(doc.model_dump_json()) == doc
```

## Common Pitfalls

- **Don't define models outside `src/models.py`** — duplication causes drift.
- **Don't use `dict` as a return type** where a Pydantic model exists — always return typed models.
- **Don't skip `Field(min_length=1)` on `doc_id`** — empty string `doc_id` violates Property 6.
- **Don't use `model.dict()`** — use `model.model_dump()` (Pydantic v2 API).
- **Don't use `Model.parse_obj()`** — use `Model.model_validate()` (Pydantic v2 API).
