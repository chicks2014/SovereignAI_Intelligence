# CLAUDE.md — Sovereign Finance AI: Air-Gapped Financial Risk Analysis

> **What is this file?**
> `CLAUDE.md` is a special file that Claude Code reads automatically at the start of every session.
> It gives Claude persistent memory about your project — its rules, stack, structure, and standards —
> so you never have to re-explain context. Place this file in the root of your project.

---

## 🧭 Project Purpose

An autonomous, **air-gapped** multi-agent system for detecting high-risk financial anomalies
(AML/KYC compliance) without ever exposing sensitive data to external vendors or APIs.

**Core capabilities:**
- Detect "Smurfing" patterns in SWIFT/ISO20022 transaction logs
- Cross-reference SEC 10-K filings via local RAG (Retrieval-Augmented Generation)
- Run a multi-agent debate (Researcher → Quant → Auditor) to eliminate hallucinations
- Mask all PII before any text touches the LLM

---

## ⚠️ Critical Constraints (Never Violate)

1. **ZERO external network calls.** The LLM (`vLLM`), vector DB (`Qdrant`), and embeddings
   (`HuggingFace`) all run locally. No `openai`, `anthropic`, or any cloud API client may be
   imported or called anywhere in `src/`.
2. **PII masking is mandatory and must happen FIRST.** Raw user input must NEVER reach an LLM
   call. Always pass `AgentState.masked_text`, not the original query.
3. **High Risk requires attribution.** Any `RiskAssessment` with `risk_level == "High Risk"`
   MUST have a non-empty `source_doc_ids` list. If attribution cannot be established after
   2 Auditor retry cycles, downgrade to `"Unverified Risk"`.
4. **All services bind to `127.0.0.1` only.** vLLM: `http://127.0.0.1:8000/v1`.
   Qdrant: `http://127.0.0.1:6333`. Never `0.0.0.0` in production config.

---

## 🏗️ Directory Structure

```
.
├── CLAUDE.md                  ← You are here
├── docker-compose.yml         ← Spins up vLLM + Qdrant + Redis
├── pyproject.toml
├── pytest.ini
│
├── src/
│   ├── api/
│   │   └── app.py             ← FastAPI gateway (POST /analyze)
│   ├── agents/
│   │   ├── graph.py           ← LangGraph state machine & edges
│   │   ├── researcher.py      ← Queries Qdrant, returns RetrievedChunk list
│   │   ├── quant.py           ← Smurfing detection + vLLM signal interpretation
│   │   └── auditor.py         ← Validates attribution, cycles back or finalizes
│   ├── llm/
│   │   └── client.py          ← Thin vLLM wrapper using Instructor
│   ├── pii/
│   │   └── masker.py          ← Microsoft Presidio AnalyzerEngine + AnonymizerEngine
│   ├── ingestion/
│   │   └── pipeline.py        ← Unstructured.io parser → embeddings → Qdrant upsert
│   ├── audit/
│   │   └── logger.py          ← Append-only JSONL audit log
│   └── models.py              ← All Pydantic models (single source of truth)
│
├── data/
│   └── vault/                 ← Local PDFs (SEC 10-K) and CSVs (SWIFT logs)
│
└── tests/
    ├── unit/                  ← Concrete, example-based tests
    ├── property/              ← Hypothesis property-based tests
    └── integration/           ← End-to-end with Docker Compose fixture
```

**Naming conventions:**
- Agent files: `[role]_agent.py` (e.g., `researcher_agent.py`)
- Tool functions: `fetch_[data_source].py`
- Graph files: `[workflow]_workflow.py`

---

## 🧰 Technology Stack

| Layer | Technology | Notes |
|---|---|---|
| **LLM Inference** | `vLLM` | Binds to `127.0.0.1:8000` only |
| **Primary Model** | `Llama-3.1-70B-Instruct` | 4-bit or 8-bit GGUF/EXL2 quantized |
| **Reasoning Model** | `DeepSeek-R1-Distill` | Used for Auditor agent |
| **Orchestration** | `LangGraph` | Stateful, cyclic graphs only |
| **Vector DB** | `Qdrant` | HNSW indexing, local Docker |
| **Embeddings** | `BAAI/bge-large-en-v1.5` | Runs locally via HuggingFace |
| **Output Validation** | `Pydantic` + `Instructor` | Strict JSON schema enforcement |
| **PII Masking** | `Microsoft Presidio` | Must run before any LLM call |
| **Doc Parsing** | `Unstructured.io` | SEC 10-K PDFs + SWIFT CSVs |
| **Short-term Memory** | `Redis` | Agent state persistence |
| **Logging** | `structlog` | Machine-readable JSON logs |
| **Testing** | `pytest` + `pytest-asyncio` + `Hypothesis` | TDD approach |
| **API Layer** | `FastAPI` | Single endpoint: POST /analyze |

---

## 🤖 Agent Architecture

The pipeline is a **LangGraph state machine** with three agents run in strict order:

```
Researcher → Quant → Auditor
                        ↓ (if attribution missing, max 2 retries)
                     Researcher (retry)
```

### AgentState (src/models.py)
```python
class AgentState(TypedDict):
    query: str
    masked_text: str                        # PII-scrubbed version of query
    retrieved_chunks: list[RetrievedChunk]  # From Researcher
    quant_signals: list[QuantSignal]        # From Quant
    draft_assessment: DraftAssessment | None
    audit_cycles: int                       # Max = 2
    final_assessment: RiskAssessment | None
```

### Agent Responsibilities

**Researcher** — `src/agents/researcher.py`
- Embeds the masked query using `BAAI/bge-large-en-v1.5`
- Queries Qdrant for top-5 relevant chunks
- Returns `list[RetrievedChunk]` — every chunk MUST have a non-empty `doc_id`

**Quant** — `src/agents/quant.py`
- Rule-based smurfing detection: ≥3 deposits < $10,000 within 24h from same entity
- Calls vLLM to interpret signals in context
- Returns `list[QuantSignal]`

**Auditor** — `src/agents/auditor.py`
- Validates that High Risk flags have source attribution
- If attribution is missing: increments `audit_cycles`, routes back to Researcher
- After 2 failed cycles: downgrades risk to `UNVERIFIED`
- On success: produces final `RiskAssessment`

---

## 📦 Core Data Models (src/models.py)

All models live in one file. **Never duplicate model definitions.**

```python
class RiskLevel(str, Enum):
    HIGH = "High Risk"
    MEDIUM = "Medium Risk"
    LOW = "Low Risk"
    UNVERIFIED = "Unverified Risk"

class RiskAssessment(BaseModel):
    risk_level: RiskLevel
    justification: str
    regulatory_citations: list[str]
    source_doc_ids: list[str]   # MUST be non-empty when risk_level == HIGH
    risk_score: int = Field(ge=0, le=100)

class AnalysisRequest(BaseModel):
    query: str
    document_ids: list[str] = Field(default_factory=list)

class PIIEvent(BaseModel):
    entity_type: str        # e.g. "US_SSN", "US_BANK_NUMBER"
    start: int
    end: int
    replacement: str        # e.g. "<REDACTED_SSN>"

class MaskingResult(BaseModel):
    anonymized_text: str
    events: list[PIIEvent]
```

---

## 🔒 PII Masking Rules

Handled by `Microsoft Presidio` in `src/pii/masker.py`.

- **Supported entities:** `US_SSN`, `US_BANK_NUMBER` (extensible via recognizer registry)
- **Output:** `MaskingResult` with `anonymized_text` and a `list[PIIEvent]`
- **Audit requirement:** Every `PIIEvent` must be written to the audit log
- **Enforcement:** `PIIMaskingError` must be raised (HTTP 500) if masking fails — never forward raw text

```python
class PIIMasker:
    def mask(self, text: str) -> MaskingResult: ...
```

---

## 📋 API Contract

**Single endpoint:**
```
POST /analyze
Content-Type: application/json
Body: AnalysisRequest
Response: RiskAssessment
```

**Error responses:**

| Scenario | HTTP Code |
|---|---|
| vLLM unreachable | 503 |
| Qdrant unreachable | 503 |
| LLM output schema failure (after 3 Instructor retries) | 422 |
| Total timeout exceeded (15s wall-clock) | 504 |
| PII masking failure | 500 |
| Unsupported document type | 415 |
| Malformed request body | 422 |

All errors must be logged to the audit log with `event_type = "error"` before responding.

---

## 🧪 Testing Standards

### Philosophy: TDD First
Write the test before the implementation. Every new function needs a test.

### Three-Layer Test Strategy

**1. Unit Tests** (`tests/unit/`)
- PII redaction with known SSN/account formats
- Agent state transitions (Auditor cycle-back logic)
- Audit log entry format and append behavior
- All error paths (timeout, schema failure, masking failure)
- HTTP status codes for each error scenario
- Document ingestion of fixture PDF/CSV: verify chunk count and `doc_id`

**2. Property-Based Tests** (`tests/property/`) — minimum 100 examples each

Use `Hypothesis`. Every property test must include this comment header:
```python
# Feature: air-gapped-financial-risk-analysis, Property {N}: {description}
```

| Property | What to test |
|---|---|
| P1: No External Egress | Random queries → mock network layer → assert zero external calls |
| P2: Agent Order | Random requests → capture invocation log → assert Researcher < Quant < Auditor |
| P3: High Risk Attribution | Random High Risk assessments → assert `source_doc_ids` non-empty |
| P4: Unverified Downgrade | Simulate attribution failure → assert final level is UNVERIFIED |
| P5: Audit Log Grows | Random requests → assert log length increases by ≥1 |
| P6: Chunks Have doc_id | Random retrieval results → assert all chunks have non-empty `doc_id` |
| P7: PII Absent from Output | Random text with SSNs → assert none appear in `anonymized_text` |
| P8: Masked Text Used | Random PII-containing requests → assert `masked_text` ≠ raw query |
| P9: Ingestion Idempotence | Same file ingested twice → assert identical `doc_id` values |
| P10: Document Round-Trip | Random `Document` objects → serialize → deserialize → assert equality |

**3. Integration Tests** (`tests/integration/`)
- End-to-end with vLLM + Qdrant running via Docker Compose fixture
- TC-1: Disconnect internet → query succeeds (air-gap)
- TC-2: Conflicting document → Auditor flags "REJECTED"
- TC-3: Input with SSN → log shows `<REDACTED_SSN>` before LLM
- TC-4: Full multi-agent run completes in ≤15 seconds

### Running Tests
```bash
pytest tests/unit/             # Fast, no infrastructure needed
pytest tests/property/         # Hypothesis, no infrastructure needed
pytest tests/integration/      # Requires Docker Compose running
pytest --cov=src tests/        # With coverage report
```

---

## 📝 Audit Log

Append-only JSONL at `logs/audit.jsonl`. Never truncate or overwrite.

```python
class AuditEntry(BaseModel):
    timestamp: str   # ISO 8601
    event_type: Literal["pii_mask", "risk_flag", "agent_cycle", "final_result", "error"]
    payload: dict
```

Every completed analysis request must append at least one `final_result` entry.

---

## 🔁 LLM Client Pattern

`src/llm/client.py` wraps the vLLM local endpoint. Always use `Instructor` for structured output.

```python
class LLMClient:
    base_url = "http://127.0.0.1:8000/v1"   # NEVER change to external URL

    def complete(self, prompt: str, response_model: type[T]) -> T:
        # Uses Instructor to enforce Pydantic schema
        # Retries up to 3 times on schema validation failure
        ...
```

**Model to use:** `claude-sonnet-4-20250514` → **No.** This is an air-gapped system.
Always use the locally-served `Llama-3.1-70B-Instruct` via vLLM.

---

## 🧩 Import Conventions

- Always use **relative imports** for internal modules:
  ```python
  # ✅ Correct
  from ..models import RiskAssessment, AgentState
  from ..llm.client import LLMClient

  # ❌ Wrong
  from src.models import RiskAssessment
  ```
- Use `from typing import Annotated` for LangGraph state definitions
- Never import `openai`, `anthropic`, `boto3`, or any cloud SDK in `src/`

---

## 🚀 Local Development Setup

```bash
# 1. Start infrastructure (vLLM, Qdrant, Redis)
docker-compose up -d

# 2. Install Python dependencies
pip install -e ".[dev]"

# 3. Ingest sample documents into Qdrant
python -m src.ingestion.pipeline --input data/vault/

# 4. Start the FastAPI server
uvicorn src.api.app:app --host 127.0.0.1 --port 8080 --reload

# 5. Test the endpoint
curl -X POST http://127.0.0.1:8080/analyze \
  -H "Content-Type: application/json" \
  -d '{"query": "Does Acme Corp show signs of layered transactions?"}'
```

---

## ✅ Definition of Done Checklist

Before marking any task complete, verify:

- [ ] No external HTTP calls anywhere in `src/` (grep for `openai`, `anthropic`, `requests.get` targeting non-localhost)
- [ ] PII masking runs before every LLM call (unit test covering this path)
- [ ] High Risk assessments have non-empty `source_doc_ids`
- [ ] Audit log entry written for every completed request
- [ ] `structlog` used for all logging (no bare `print()` statements)
- [ ] All new code has corresponding unit tests
- [ ] Property tests pass at 100 examples
- [ ] End-to-end completes in ≤15 seconds (TC-4)

---

## 📚 Skills Files

This project includes skill files that Claude Code reads automatically when working on specific
areas. They contain detailed patterns, interfaces, and pitfalls for each subsystem.

| Skill | File | When Claude uses it |
|---|---|---|
| **PII Masking** | `skills/pii-masking/SKILL.md` | Any work in `src/pii/` |
| **LangGraph Agents** | `skills/langgraph-agents/SKILL.md` | Any work in `src/agents/` |
| **vLLM Client** | `skills/vllm-client/SKILL.md` | Any work in `src/llm/` |
| **Qdrant RAG** | `skills/qdrant-rag/SKILL.md` | Retrieval, embeddings, vector upserts |
| **Document Ingestion** | `skills/document-ingestion/SKILL.md` | Any work in `src/ingestion/` |
| **Audit Logging** | `skills/audit-logging/SKILL.md` | Any work in `src/audit/` |
| **Pydantic Schemas** | `skills/pydantic-schemas/SKILL.md` | Any work in `src/models.py` |
| **Testing Strategy** | `skills/testing-strategy/SKILL.md` | Any work in `tests/` |

Place the `skills/` directory in the project root alongside `CLAUDE.md`.

---

## 💡 Claude Code Tips (For New Users)

Claude Code reads this file automatically — you don't need to paste it into chat.

**Useful commands to try:**
```bash
claude "implement the PIIMasker class following the spec in CLAUDE.md"
claude "write property test P7 for PII masking using Hypothesis"
claude "add smurfing detection to the Quant agent"
claude "why is my Auditor agent not cycling back correctly?"
```

**Claude Code will:**
- Follow the file structure, naming conventions, and import patterns defined here
- Refuse to add external API calls (it knows this is an air-gapped system)
- Write tests alongside implementation automatically
- Use the correct Pydantic models from `src/models.py`

For Claude Code documentation: https://docs.claude.com/en/docs/claude-code/overview
