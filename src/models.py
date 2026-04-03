from pydantic import BaseModel, Field
from enum import Enum
from typing import Literal, TypedDict


class RiskLevel(str, Enum):
    HIGH = "High Risk"
    MEDIUM = "Medium Risk"
    LOW = "Low Risk"
    UNVERIFIED = "Unverified Risk"


class RetrievedChunk(BaseModel):
    doc_id: str
    snippet: str
    score: float
    source_type: Literal["sec_10k", "swift_csv"]


class QuantSignal(BaseModel):
    signal_type: str          # e.g. "smurfing"
    entity_name: str
    evidence: str


class PIIEvent(BaseModel):
    entity_type: str          # e.g. "US_SSN"
    start: int
    end: int
    replacement: str          # e.g. "<REDACTED_SSN>"


class MaskingResult(BaseModel):
    anonymized_text: str
    events: list[PIIEvent]


class DraftAssessment(BaseModel):
    risk_level: RiskLevel
    justification: str
    regulatory_citations: list[str]
    source_doc_ids: list[str]


class RiskAssessment(BaseModel):
    risk_level: RiskLevel
    justification: str
    regulatory_citations: list[str]
    source_doc_ids: list[str]   # mandatory when risk_level == HIGH
    risk_score: int = Field(ge=0, le=100)


class Document(BaseModel):
    doc_id: str               # SHA-256 of raw bytes
    source_type: Literal["sec_10k", "swift_csv"]
    chunks: list[str]
    metadata: dict


class AnalysisRequest(BaseModel):
    query: str
    document_ids: list[str] = Field(default_factory=list)


class AuditEntry(BaseModel):
    timestamp: str
    event_type: Literal["pii_mask", "risk_flag", "agent_cycle", "final_result", "error", "ingest"]
    payload: dict


class IngestResponse(BaseModel):
    doc_id: str
    source_type: Literal["sec_10k", "swift_csv"]
    chunk_count: int


class AgentState(TypedDict):
    query: str
    masked_text: str
    retrieved_chunks: list[RetrievedChunk]
    quant_signals: list[QuantSignal]
    draft_assessment: DraftAssessment | None
    audit_cycles: int
    final_assessment: RiskAssessment | None


# Custom exceptions

class LLMUnavailableError(Exception):
    """Raised when the vLLM server is unreachable."""

class SchemaValidationError(Exception):
    """Raised when LLM output fails Pydantic schema validation after retries."""

class PIIMaskingError(Exception):
    """Raised when PII masking fails; raw text is never forwarded."""

class VectorStoreError(Exception):
    """Raised when Qdrant is unreachable or returns an error."""

class UnsupportedDocumentError(Exception):
    """Raised when an unsupported document type is submitted for ingestion."""
