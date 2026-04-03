import asyncio
from datetime import datetime, timezone
from typing import Callable

from fastapi import FastAPI
from fastapi.responses import JSONResponse

from ..models import (
    AuditEntry,
    LLMUnavailableError,
    PIIMaskingError,
    SchemaValidationError,
    UnsupportedDocumentError,
    VectorStoreError,
)


def register_handlers(app: FastAPI, get_audit_logger: Callable | None = None) -> None:
    def _log_error(detail: str) -> None:
        logger = get_audit_logger() if get_audit_logger else None
        if logger is not None:
            logger.append(
                AuditEntry(
                    timestamp=datetime.now(timezone.utc).isoformat(),
                    event_type="error",
                    payload={"detail": detail},
                )
            )

    @app.exception_handler(LLMUnavailableError)
    async def llm_unavailable_handler(request, exc: LLMUnavailableError):
        _log_error(str(exc))
        return JSONResponse({"detail": str(exc)}, status_code=503)

    @app.exception_handler(VectorStoreError)
    async def vector_store_handler(request, exc: VectorStoreError):
        _log_error(str(exc))
        return JSONResponse({"detail": str(exc)}, status_code=503)

    @app.exception_handler(asyncio.TimeoutError)
    async def timeout_handler(request, exc: asyncio.TimeoutError):
        _log_error("Request timed out after 15 seconds")
        return JSONResponse({"detail": "Request timed out after 15 seconds"}, status_code=504)

    @app.exception_handler(PIIMaskingError)
    async def pii_masking_handler(request, exc: PIIMaskingError):
        _log_error(str(exc))
        return JSONResponse({"detail": str(exc)}, status_code=500)

    @app.exception_handler(SchemaValidationError)
    async def schema_validation_handler(request, exc: SchemaValidationError):
        _log_error(str(exc))
        return JSONResponse({"detail": str(exc)}, status_code=422)

    @app.exception_handler(UnsupportedDocumentError)
    async def unsupported_document_handler(request, exc: UnsupportedDocumentError):
        _log_error(str(exc))
        return JSONResponse({"detail": str(exc)}, status_code=415)
