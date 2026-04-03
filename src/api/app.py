import asyncio
import json
import os
import tempfile
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path

import structlog
from fastapi import FastAPI, File, HTTPException, Query, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse, StreamingResponse

from ..agents.auditor import AuditorAgent
from ..agents.graph import RiskGraph
from ..agents.quant import QuantAgent
from ..agents.researcher import ResearcherAgent
from ..audit.logger import AuditLogger
from ..ingestion.embedder import Embedder
from ..ingestion.pipeline import IngestionPipeline
from ..ingestion.store import VectorStore
from ..llm.client import LLMClient
from ..models import (
    AgentState,
    AnalysisRequest,
    AuditEntry,
    IngestResponse,
    RiskAssessment,
    UnsupportedDocumentError,
)
from ..pii.masker import PIIMasker
from .demo import DEMO_HTML
from .errors import register_handlers

log = structlog.get_logger(__name__)

# Service config from environment
_qdrant_host = os.getenv("QDRANT_HOST", "127.0.0.1")
_qdrant_port = int(os.getenv("QDRANT_PORT", "6333"))
_llm_base_url = os.getenv("LLM_BASE_URL", "http://127.0.0.1:8000/v1")

# Singletons — populated in lifespan
masker: PIIMasker | None = None
audit_logger: AuditLogger | None = None
graph: RiskGraph | None = None
embedder: Embedder | None = None
vector_store: VectorStore | None = None
ingestion_pipeline: IngestionPipeline | None = None
_ready = False
_init_error: str | None = None


def _init_services() -> None:
    global masker, audit_logger, graph, embedder, vector_store, ingestion_pipeline
    global _ready, _init_error
    try:
        log.info("init.pii_masker")
        masker = PIIMasker()

        log.info("init.audit_logger")
        Path("logs").mkdir(exist_ok=True)
        audit_logger = AuditLogger(Path("logs/audit.jsonl"))

        log.info("init.embedder")
        embedder = Embedder()

        log.info("init.vector_store", host=_qdrant_host, port=_qdrant_port)
        vector_store = VectorStore(host=_qdrant_host, port=_qdrant_port)
        ingestion_pipeline = IngestionPipeline()

        log.info("init.llm", base_url=_llm_base_url)
        llm = LLMClient(base_url=_llm_base_url)
        graph = RiskGraph(
            researcher=ResearcherAgent(embedder, vector_store),
            quant=QuantAgent(llm),
            auditor=AuditorAgent(llm),
        )

        _ready = True
        log.info("api.ready")
    except Exception as exc:
        _init_error = str(exc)
        log.error("init.failed", error=str(exc))


@asynccontextmanager
async def lifespan(app: FastAPI):
    loop = asyncio.get_event_loop()
    loop.run_in_executor(None, _init_services)
    yield


app = FastAPI(
    title="Sovereign Finance AI",
    description=(
        "Air-gapped AML/KYC multi-agent risk analysis pipeline. "
        "All inference runs locally — zero external API calls."
    ),
    version="0.1.0",
    lifespan=lifespan,
)
register_handlers(app, get_audit_logger=lambda: audit_logger)


def _require_ready() -> None:
    if not _ready:
        detail = _init_error or "Service is still initializing, please retry in a moment"
        raise HTTPException(status_code=503, detail=detail)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _build_state(request: AnalysisRequest) -> AgentState:
    masking_result = masker.mask(request.query)
    return {
        "query": request.query,
        "masked_text": masking_result.anonymized_text,
        "retrieved_chunks": [],
        "quant_signals": [],
        "draft_assessment": None,
        "audit_cycles": 0,
        "final_assessment": None,
    }


# ─── Health ──────────────────────────────────────────────────────────────────


@app.get("/health", tags=["ops"])
async def health():
    return {
        "status": "ready" if _ready else ("error" if _init_error else "initializing"),
        "error": _init_error,
        "qdrant_host": _qdrant_host,
        "llm_base_url": _llm_base_url,
    }


# ─── Analysis ────────────────────────────────────────────────────────────────


@app.post(
    "/analyze",
    response_model=RiskAssessment,
    summary="Run full risk analysis (blocking)",
    tags=["analysis"],
)
async def analyze(request: AnalysisRequest) -> RiskAssessment:
    """Submit a query and receive a complete RiskAssessment (waits for all agents)."""
    _require_ready()

    state = _build_state(request)
    final_state = await graph.run(state)
    final_assessment: RiskAssessment = final_state["final_assessment"]

    audit_logger.append(
        AuditEntry(
            timestamp=_now_iso(),
            event_type="final_result",
            payload={"risk_level": final_assessment.risk_level.value},
        )
    )
    return final_assessment


@app.post(
    "/analyze/stream",
    summary="Run risk analysis with live agent step updates (SSE)",
    tags=["analysis"],
    responses={200: {"content": {"text/event-stream": {}}, "description": "Server-Sent Events stream"}},
)
async def analyze_stream(request: AnalysisRequest) -> StreamingResponse:
    """
    Streams agent progress as Server-Sent Events.

    Each event is a JSON object with at minimum `type`, `node`, `title`, and `detail`.
    Event types:

    - `step` — an agent completed a step
    - `retry` — the Auditor rejected and forced a retry loop
    - `final` — final RiskAssessment (includes `risk_level`, `risk_score`, `justification`, etc.)
    - `done` — stream finished
    - `error` — a pipeline error occurred
    """
    _require_ready()
    state = _build_state(request)

    async def event_stream():
        try:
            async for event in graph.stream_events(state):
                yield f"data: {json.dumps(event)}\n\n"
            audit_logger.append(
                AuditEntry(
                    timestamp=_now_iso(),
                    event_type="final_result",
                    payload={"source": "stream"},
                )
            )
            yield 'data: {"type": "done"}\n\n'
        except asyncio.TimeoutError:
            yield 'data: {"type": "error", "detail": "Request timed out after 15 seconds"}\n\n'
        except Exception as exc:
            yield f"data: {json.dumps({'type': 'error', 'detail': str(exc)})}\n\n"

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",   # disable nginx / proxy buffering
            "Connection": "keep-alive",
        },
    )


# ─── Document ingestion ───────────────────────────────────────────────────────


@app.post(
    "/ingest",
    response_model=IngestResponse,
    summary="Upload a document for ingestion into the vector store",
    tags=["documents"],
)
async def ingest_document(
    file: UploadFile = File(..., description="PDF (SEC 10-K filing) or CSV (SWIFT transaction log)"),
) -> IngestResponse:
    """
    Upload a PDF or CSV file. The document is parsed, chunked, embedded, and upserted
    into the local Qdrant vector store so it becomes available to the Researcher agent.
    """
    _require_ready()

    suffix = Path(file.filename or "").suffix.lower()
    if suffix not in (".pdf", ".csv"):
        raise UnsupportedDocumentError(
            f"Unsupported file type {suffix!r}. Upload a .pdf (SEC 10-K) or .csv (SWIFT log)."
        )

    contents = await file.read()

    with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
        tmp.write(contents)
        tmp_path = Path(tmp.name)

    try:
        docs = ingestion_pipeline.ingest(tmp_path)
    finally:
        tmp_path.unlink(missing_ok=True)

    doc = docs[0]

    # Embedding is CPU-bound — offload to thread pool
    loop = asyncio.get_event_loop()
    embeddings = await loop.run_in_executor(None, embedder.embed, doc.chunks)
    vector_store.upsert(doc, embeddings)

    audit_logger.append(
        AuditEntry(
            timestamp=_now_iso(),
            event_type="ingest",
            payload={
                "doc_id": doc.doc_id,
                "source_type": doc.source_type,
                "chunk_count": len(doc.chunks),
                "filename": file.filename,
            },
        )
    )
    log.info("document.ingested", doc_id=doc.doc_id, chunks=len(doc.chunks), filename=file.filename)

    return IngestResponse(
        doc_id=doc.doc_id,
        source_type=doc.source_type,
        chunk_count=len(doc.chunks),
    )


# ─── Audit log ───────────────────────────────────────────────────────────────


@app.get("/audit/recent", tags=["ops"], summary="Fetch recent audit log entries")
async def audit_recent(n: int = Query(default=20, ge=1, le=200)) -> JSONResponse:
    """Return the last *n* entries from the append-only audit log as JSON."""
    log_path = Path("logs/audit.jsonl")
    if not log_path.exists():
        return JSONResponse([])
    lines = log_path.read_text(encoding="utf-8").splitlines()
    entries = []
    for line in lines[-n:]:
        line = line.strip()
        if line:
            try:
                entries.append(json.loads(line))
            except json.JSONDecodeError:
                pass
    return JSONResponse(entries)


# ─── Demo page ───────────────────────────────────────────────────────────────


@app.get(
    "/demo",
    response_class=HTMLResponse,
    include_in_schema=False,
    summary="Interactive $50K wire transfer compliance demo",
)
async def demo_page() -> HTMLResponse:
    return HTMLResponse(content=DEMO_HTML)
