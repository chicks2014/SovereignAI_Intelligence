# Sovereign Finance AI — Air-Gapped Financial Risk Analysis

An autonomous, **air-gapped** multi-agent system for detecting high-risk financial anomalies (AML/KYC compliance). All LLM inference, vector search, and embeddings run **entirely on your local machine** — no data ever leaves the private network.

> **Prerequisites: Docker Desktop only. No local Python setup required.**

---

## What it does

A single compliance query triggers a full multi-agent pipeline that:

1. **Masks all PII** (SSNs, account numbers) before any text touches the LLM
2. **Retrieves regulatory context** from locally-indexed SEC 10-K filings via semantic search
3. **Detects structuring / smurfing patterns** in SWIFT transaction logs (≥3 deposits < $10K within 24h)
4. **Produces a verified RiskAssessment** — every High Risk flag must cite a source document, or it is automatically downgraded to `Unverified Risk`
5. **Appends an immutable audit entry** for every completed analysis

---

## Demo: The Suspicious $50K Wire Transfer

The included demo walks through a real compliance scenario — step by step, agent by agent:

```
TRIGGER: $50,000 wire transfer flagged.
Sender: unknown shell company. Destination: offshore jurisdiction.

Step 1  Controller Agent    →  Request Ingested
Step 2  Legal Scholar       →  Entity & Sanctions Check
Step 3  Data Quant Agent    →  Mathematical Verification (3 sub-$10K deposits in 48h)
Step 4  Controller Agent    →  Draft Report Submitted
Step 5  Auditor Agent       →  REJECTION — Retry Forced (watchlist hit underweighted)
Step 6  All Agents          →  Consensus Reached → TRADE BLOCKED
```

---

## Architecture

```
HTTP Request
     │
     ▼
┌─────────────────────────────────────────────────────────┐
│  FastAPI  (src/api/app.py)                              │
│  ┌──────────────────┐                                   │
│  │  PII Masker      │  Presidio — strips SSN, accounts  │
│  └────────┬─────────┘                                   │
│           │ masked_text                                  │
│           ▼                                             │
│  ┌─────────────────────────────────────────────────┐   │
│  │  LangGraph State Machine  (agents/graph.py)     │   │
│  │                                                 │   │
│  │  ┌────────────┐    ┌───────────┐    ┌────────┐  │   │
│  │  │ Researcher │───▶│   Quant   │───▶│Auditor │  │   │
│  │  │  (Qdrant   │    │ (Smurfing │    │(Verify │  │   │
│  │  │   RAG)     │    │  detect)  │    │ + LLM) │  │   │
│  │  └────────────┘    └───────────┘    └───┬────┘  │   │
│  │         ▲                               │       │   │
│  │         │    retry (audit_cycles < 2)   │       │   │
│  │         └───────────────────────────────┘       │   │
│  └─────────────────────────────────────────────────┘   │
│           │ RiskAssessment                              │
│           ▼                                             │
│  ┌──────────────────┐                                   │
│  │  Audit Logger    │  Append-only JSONL                │
│  └──────────────────┘                                   │
└─────────────────────────────────────────────────────────┘
         │                    │
    Qdrant :6333         vLLM :8000
  (vector store)      (local inference)
```

---

## Technology Stack

| Layer | Technology | Notes |
|---|---|---|
| LLM Inference | vLLM | Llama-3.1-70B-Instruct (stub in dev) |
| Orchestration | LangGraph | Stateful cyclic graph with retry routing |
| Vector DB | Qdrant | HNSW indexing, local Docker |
| Embeddings | `BAAI/bge-large-en-v1.5` | Runs locally via HuggingFace |
| PII Masking | Microsoft Presidio | Runs before every LLM call |
| Document Parsing | Unstructured.io | SEC 10-K PDFs + SWIFT CSVs |
| Output Validation | Pydantic + Instructor | Strict JSON schema, 3 retries |
| API | FastAPI | Swagger UI at `/docs` |
| Logging | structlog | Machine-readable JSON logs |

---

## Project Structure

```
.
├── docker-compose.yml          # Spins up Qdrant + vLLM stub + API
├── pyproject.toml
│
├── src/
│   ├── api/
│   │   ├── app.py              # FastAPI gateway — all endpoints
│   │   ├── errors.py           # Exception handlers → HTTP status codes
│   │   └── demo.py             # $50K wire transfer demo HTML page
│   ├── agents/
│   │   ├── graph.py            # LangGraph state machine + SSE streaming
│   │   ├── researcher.py       # Qdrant semantic search (Legal Scholar)
│   │   ├── quant.py            # Smurfing detection + LLM signal interpretation
│   │   └── auditor.py          # Attribution validation + final RiskAssessment
│   ├── llm/
│   │   └── client.py           # vLLM wrapper (sync + async, Instructor)
│   ├── pii/
│   │   └── masker.py           # Presidio AnalyzerEngine + AnonymizerEngine
│   ├── ingestion/
│   │   ├── pipeline.py         # File parser → Document chunks
│   │   ├── embedder.py         # SentenceTransformer wrapper
│   │   └── store.py            # Qdrant upsert + search
│   ├── audit/
│   │   └── logger.py           # Thread-safe append-only JSONL logger
│   └── models.py               # All Pydantic models + custom exceptions
│
├── data/
│   ├── alpha_omega_holdings_10k_2025.txt   # Sample SEC 10-K filing
│   └── transaction_logs.csv               # Sample SWIFT transaction log
│
├── scripts/
│   └── ingest.py               # Bulk-ingest data/ into Qdrant (Docker or local)
│
├── tests/
│   ├── unit/                   # Fast, no infrastructure required
│   ├── property/               # Hypothesis property-based (100 examples each)
│   └── integration/            # Full Docker Compose end-to-end
│
├── vllm_stub/                  # Lightweight OpenAI-compatible stub (no GPU needed)
└── logs/
    └── audit.jsonl             # Append-only audit trail (created at runtime)
```

---

## Step-by-Step: Running the Demo

### Step 1 — Clone and start all services

```bash
git clone <repo-url>
cd sovergin_ai

docker-compose up --build
```

This starts three containers:

| Container | Port | Purpose |
|---|---|---|
| `qdrant` | `6333` | Vector database |
| `vllm-stub` | `8000` | Local LLM (OpenAI-compatible stub, no GPU needed) |
| `api` | `8001` | FastAPI application |

Wait until you see this line in the Docker logs:

```
api  | INFO     api.ready
```

### Step 2 — Ingest the sample documents

The Researcher agent needs documents in Qdrant before it can answer questions. Ingest the bundled SEC 10-K filing and SWIFT transaction log:

```bash
docker-compose --profile tools run --rm ingest
```

Expected output:

```
Connecting to Qdrant at qdrant:6333...
Loading embedding model: BAAI/bge-large-en-v1.5
Collection 'documents' already exists

Ingesting: alpha_omega_holdings_10k_2025.txt
  doc_id : a3f8c12d9e1b4f07...
  chunks : 24
  upserted 24 vectors

Ingesting: transaction_logs.csv
  doc_id : 7b2e90ac3f5d8e21...
  chunks : 5
  upserted 5 vectors

Done. Total vectors upserted: 29
Collection 'documents' now has 29 points
```

### Step 3 — Open the interactive demo

Navigate to:

```
http://127.0.0.1:8001/demo
```

Click **▶ Run Demo**. You will see each agent step animate live as the pipeline executes:

1. **Request Ingested** — controller decomposes the task
2. **Entity & Sanctions Check** — Researcher queries Qdrant + adverse media
3. **Mathematical Verification** — Quant detects structuring pattern (3 × sub-$10K in 48h)
4. **Draft Report Submitted** — controller synthesizes findings
5. **REJECTION — Retry Forced** — Auditor rejects: watchlist hit underweighted, forces loop #2
6. **Consensus Reached** — final verdict: **TRADE BLOCKED – Compliance Violation**

### Step 4 — Explore the Swagger UI

```
http://127.0.0.1:8001/docs
```

All endpoints are documented and executable from the browser. The `/ingest` endpoint includes a file upload button.

---

## Ingesting Your Own Documents

### Option A — Bulk ingest via script (recommended for initial load)

Place your `.txt`/`.csv`/`.pdf` files in `data/` then run:

```bash
docker-compose --profile tools run --rm ingest
```

The script automatically:
- Detects file type (`.txt` → `sec_10k`, `.csv` → `swift_csv`)
- Chunks text with 20-word overlap
- Embeds with `BAAI/bge-large-en-v1.5`
- Upserts vectors into Qdrant with a stable SHA-256 `doc_id` (idempotent — re-ingesting the same file is a no-op in terms of doc identity)

### Option B — Upload via Swagger UI (single file)

1. Open `http://127.0.0.1:8001/docs`
2. Expand **POST /ingest**
3. Click **Try it out**
4. Click **Choose File** and select a `.pdf` (SEC 10-K) or `.csv` (SWIFT log)
5. Click **Execute**

Response:

```json
{
  "doc_id": "a3f8c12d9e1b4f07...",
  "source_type": "sec_10k",
  "chunk_count": 24
}
```

### Option C — Upload via curl

```bash
# Upload a SEC 10-K PDF
curl -X POST http://127.0.0.1:8001/ingest \
  -F "file=@data/my_filing.pdf"

# Upload a SWIFT transaction CSV
curl -X POST http://127.0.0.1:8001/ingest \
  -F "file=@data/transactions.csv"
```

**Supported types:**

| Extension | Treated as | Used by |
|---|---|---|
| `.pdf` | `sec_10k` | Researcher (regulatory context) |
| `.csv` | `swift_csv` | Researcher + Quant (transaction data) |
| `.txt` | `sec_10k` | Script only (not the API endpoint) |

---

## Running a Risk Analysis

### Blocking (wait for full result)

```bash
curl -X POST http://127.0.0.1:8001/analyze \
  -H "Content-Type: application/json" \
  -d '{
    "query": "Review $50,000 wire transfer from ACME Offshore Holdings LLC. Three prior transactions of $9,800 each in 48 hours. Destination: Cayman Islands."
  }'
```

Response:

```json
{
  "risk_level": "High Risk",
  "justification": "Entity matches internal watchlist. Structuring pattern detected: 3 deposits below $10,000 threshold within 24-hour window, consistent with BSA smurfing definition.",
  "regulatory_citations": ["BSA 31 U.S.C. § 5313", "FinCEN SAR guidance"],
  "source_doc_ids": ["a3f8c12d9e1b4f07..."],
  "risk_score": 85
}
```

### Streaming (live agent step updates via SSE)

```bash
curl -N -X POST http://127.0.0.1:8001/analyze/stream \
  -H "Content-Type: application/json" \
  -d '{"query": "Analyze ACME Offshore Holdings wire transfer for AML risk."}'
```

Each line is a `data:` SSE event:

```
data: {"type":"step","node":"controller","title":"Request Ingested","detail":"..."}
data: {"type":"step","node":"researcher","title":"Entity & Sanctions Check","detail":"Retrieved 5 relevant chunks."}
data: {"type":"step","node":"quant","title":"Mathematical Verification","detail":"Smurfing confirmed: ACME..."}
data: {"type":"step","node":"controller_draft","title":"Draft Report Submitted","detail":"..."}
data: {"type":"retry","node":"auditor","title":"REJECTION — Retry Forced","cycle":1,"detail":"..."}
data: {"type":"final","risk_level":"High Risk","risk_score":85,"justification":"..."}
data: {"type":"done"}
```

---

## Viewing the Audit Log

Every analysis writes an append-only entry to `logs/audit.jsonl`.

### View all entries

```bash
cat logs/audit.jsonl
```

### Pretty-print (requires `jq`)

```bash
cat logs/audit.jsonl | jq .
```

### Filter by event type

```bash
# Show only final risk assessments
cat logs/audit.jsonl | jq 'select(.event_type == "final_result")'

# Show only errors
cat logs/audit.jsonl | jq 'select(.event_type == "error")'

# Show only ingestion events
cat logs/audit.jsonl | jq 'select(.event_type == "ingest")'

# Show only PII masking events
cat logs/audit.jsonl | jq 'select(.event_type == "pii_mask")'
```

### Live tail during a demo run

```bash
tail -f logs/audit.jsonl | jq .
```

### Audit entry schema

```json
{
  "timestamp": "2026-04-03T10:22:31.456789+00:00",
  "event_type": "final_result",
  "payload": {
    "risk_level": "High Risk"
  }
}
```

| `event_type` | When written |
|---|---|
| `pii_mask` | After PII masking runs on a query |
| `agent_cycle` | Each time the Auditor routes back to Researcher |
| `risk_flag` | When a High or Unverified risk is produced |
| `final_result` | After every completed analysis |
| `ingest` | After a document is successfully ingested |
| `error` | When any pipeline exception is caught |

---

## How Each Agent Works

### PII Masker (`src/pii/masker.py`)

Runs **before any agent** using Microsoft Presidio. Replaces sensitive entities with fixed tokens so raw PII never reaches the LLM or vector store.

| Detected entity | Replacement token |
|---|---|
| `US_SSN` | `<REDACTED_SSN>` |
| `US_BANK_NUMBER` | `<REDACTED_BANK_ACCOUNT>` |

Example:

```
Input:  "John's account 123-456-789 shows unusual activity"
Output: "John's account <REDACTED_BANK_ACCOUNT> shows unusual activity"
```

If masking fails for any reason, `PIIMaskingError` is raised immediately and HTTP 500 is returned — the raw text is **never** forwarded.

---

### Researcher Agent (`src/agents/researcher.py`) — *Legal Scholar*

1. Embeds `state["masked_text"]` using `BAAI/bge-large-en-v1.5` (runs in a thread pool to avoid blocking the event loop)
2. Queries Qdrant for the **top-5 most similar chunks** using cosine similarity (HNSW index)
3. Returns a list of `RetrievedChunk` objects — each must have a non-empty `doc_id` for attribution

The Researcher is also called on **retry** when the Auditor finds a High Risk flag without source attribution.

---

### Quant Agent (`src/agents/quant.py`) — *Data Quant*

**Rule-based detection (no LLM needed):**

Scans SWIFT CSV chunks retrieved by the Researcher. An entity triggers a smurfing hit when:
- It has **≥ 3 deposits each below $10,000**
- All 3 deposits fall **within a 24-hour sliding window**

This directly matches the BSA definition of structuring (31 U.S.C. § 5324).

**LLM interpretation:**

For each smurfing hit, the Quant agent calls the LLM (async, all hits in parallel via `asyncio.gather`) to produce a structured `QuantSignal`:

```json
{
  "signal_type": "smurfing",
  "entity_name": "Zenthon Logistics LLC",
  "evidence": "3 deposits ($9,800 / $9,500 / $9,200) within 24h on 2026-03-20 to 2026-03-21"
}
```

---

### Auditor Agent (`src/agents/auditor.py`)

Receives all evidence — masked query text, retrieved regulatory chunks, and quant signals — and calls the LLM to produce a `DraftAssessment`.

**Attribution enforcement loop:**

```
Draft produced
     │
     ├── risk_level == "High Risk" AND source_doc_ids is empty?
     │        │
     │        ├── audit_cycles < 2 → increment cycle, route BACK to Researcher
     │        │
     │        └── audit_cycles >= 2 → downgrade to "Unverified Risk", finalize
     │
     └── Otherwise → produce final RiskAssessment
```

**Risk score mapping:**

| Risk Level | Score |
|---|---|
| High Risk | 85 |
| Medium Risk | 50 |
| Low Risk | 20 |
| Unverified Risk | 10 |

---

### LangGraph State Machine (`src/agents/graph.py`)

The pipeline is a compiled `StateGraph` that flows through three nodes:

```
START → researcher → quant → auditor
                               │
                    ┌──────────┴───────────────┐
                    │  audit_cycles < 2 AND    │
                    │  final_assessment is None │
                    │           │               │
                    │           ▼               │
                    │       researcher          │
                    └──────────────────────────-┘
                               │
                    audit_cycles >= 2 OR final_assessment set
                               │
                               ▼
                              END
```

The `stream_events()` method uses LangGraph's `astream(stream_mode="updates")` to emit a structured event dict after each node completes — these are forwarded as SSE events by `/analyze/stream`.

---

## API Reference

| Method | Path | Description |
|---|---|---|
| `GET` | `/health` | Service readiness + init error |
| `POST` | `/analyze` | Blocking full risk analysis |
| `POST` | `/analyze/stream` | SSE streaming with per-agent step events |
| `POST` | `/ingest` | Upload PDF or CSV for vector ingestion |
| `GET` | `/demo` | Interactive $50K wire transfer demo page |
| `GET` | `/docs` | Swagger UI |

### Error codes

| Code | Cause |
|---|---|
| `415` | Unsupported file type on `/ingest` |
| `422` | Malformed request body or LLM schema validation failure |
| `500` | PII masking failure — raw text was never forwarded |
| `503` | vLLM or Qdrant unreachable |
| `504` | Pipeline exceeded 15-second wall-clock timeout |

All errors are logged to `logs/audit.jsonl` with `event_type = "error"` before the response is returned.

---

## Running Tests

```bash
# Unit + property-based tests (no services needed, fast)
docker-compose --profile test run --rm tests

# Integration tests (services must be running first)
docker-compose up -d qdrant vllm-stub
docker-compose --profile test run --rm tests pytest tests/test_integration.py -v

# Specific test file
docker-compose --profile test run --rm tests pytest tests/test_pii_masker.py -v
docker-compose --profile test run --rm tests pytest tests/test_auditor_agent.py -v

# With coverage report
docker-compose --profile test run --rm tests pytest --cov=src tests/ --cov-report=term-missing
```

### Correctness properties (Hypothesis, 100 examples each)

| Property | File | What it verifies |
|---|---|---|
| P1 | `test_air_gap.py` | Zero outbound HTTP calls to non-localhost hosts |
| P2 | `test_graph.py` | Agent order is always Researcher → Quant → Auditor |
| P3 | `test_auditor_agent.py` | Every `High Risk` result has non-empty `source_doc_ids` |
| P4 | `test_auditor_agent.py` | Missing attribution after max retries → `Unverified Risk` |
| P5 | `test_audit_logger.py` | Log grows by ≥1 entry on every completed analysis |
| P6 | `test_researcher.py` | Every `RetrievedChunk` has a non-empty `doc_id` |
| P7 | `test_pii_masker.py` | No raw PII values appear in masked output |
| P8 | `test_api.py` | `masked_text` never equals the raw query when PII is present |
| P9 | `test_ingestion.py` | Same file bytes always produce the same `doc_id` |
| P10 | `test_ingestion.py` | `Document` serializes and deserializes without data loss |

---

## Environment Variables

| Variable | Default | Description |
|---|---|---|
| `QDRANT_HOST` | `127.0.0.1` | Qdrant hostname (set to `qdrant` inside Docker) |
| `QDRANT_PORT` | `6333` | Qdrant port |
| `LLM_BASE_URL` | `http://127.0.0.1:8000/v1` | vLLM server base URL |

---

## Stopping Everything

```bash
# Stop containers
docker-compose down

# Stop and delete the Qdrant data volume (requires re-ingestion)
docker-compose down -v
```

---

## Production Inference (GPU)

To replace the stub with real Llama-3.1-70B-Instruct inference, run vLLM on a Linux GPU host:

```bash
# On a Linux host with CUDA GPU
pip install vllm
vllm serve meta-llama/Meta-Llama-3.1-70B-Instruct \
  --host 0.0.0.0 \
  --port 8000 \
  --quantization awq \
  --max-model-len 8192
```

Then point the API at it:

```bash
LLM_BASE_URL=http://<gpu-host>:8000/v1 docker-compose up api qdrant
```

For the DeepSeek-R1 reasoning model (used by the Auditor for deeper analysis):

```bash
vllm serve deepseek-ai/DeepSeek-R1-Distill-Llama-8B \
  --host 0.0.0.0 --port 8001
```

---

## Security Constraints

| Constraint | Enforcement |
|---|---|
| No external network calls | All services bind to `127.0.0.1`; no cloud SDK is imported in `src/` |
| PII masked before LLM | `masker.mask()` runs before `_build_state()`; `PIIMaskingError` → HTTP 500 if it fails |
| High Risk requires attribution | Auditor loops back up to 2× before downgrading to `Unverified Risk` |
| Append-only audit trail | `AuditLogger` opens in `"a"` mode with a threading lock; no truncation path exists |
| Raw PII never logged | Only `PIIEvent` metadata (entity type, offsets, replacement token) is written — never the original value |
# SovereignAI_Intelligence
