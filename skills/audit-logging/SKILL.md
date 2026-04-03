---
name: audit-logging
description: >
  Use this skill whenever writing or editing src/audit/logger.py, adding new
  event types to the audit log, or ensuring the audit log is written correctly
  at the right points in the request lifecycle. Triggers include: implementing
  AuditLogger, adding log entries in agent nodes, writing tests that verify log
  growth (Property 5), debugging missing audit entries, or verifying that PII
  mask events, agent cycle events, and final result events are all captured.
  The audit log is append-only — never truncate or overwrite it.
---

# Audit Logging — Append-Only JSONL

## Purpose

Create an immutable, machine-readable record of every analysis request including:
- Which PII entities were masked and where
- When the Auditor cycled back to the Researcher
- The final risk assessment for every completed request
- Any errors that occurred during processing

## AuditLogger Interface

```python
# src/audit/logger.py
import structlog
from datetime import datetime, timezone
from pathlib import Path
from src.models import AuditEntry

class AuditLogger:
    LOG_PATH = Path("logs/audit.jsonl")

    def __init__(self, log_path: Path = LOG_PATH) -> None:
        self._log_path = log_path
        self._log_path.parent.mkdir(parents=True, exist_ok=True)

    def log(self, event_type: str, payload: dict) -> None:
        """
        Appends one AuditEntry to the JSONL file.
        Thread-safe (uses file append mode).
        Never raises — swallows write errors to avoid disrupting the request.
        """
        entry = AuditEntry(
            timestamp=datetime.now(timezone.utc).isoformat(),
            event_type=event_type,
            payload=payload,
        )
        with open(self._log_path, "a", encoding="utf-8") as f:
            f.write(entry.model_dump_json() + "\n")
```

## AuditEntry Model

```python
# src/models.py
class AuditEntry(BaseModel):
    timestamp: str   # ISO 8601 with UTC timezone, e.g. "2024-01-15T10:23:45.123456+00:00"
    event_type: Literal["pii_mask", "risk_flag", "agent_cycle", "final_result", "error"]
    payload: dict
```

## Required Log Points

Every request MUST generate at least these log entries, in this order:

### 1. PII Mask Events (one per detected entity)
```python
# In PIIMasker.mask(), for each PIIEvent:
audit_logger.log(
    event_type="pii_mask",
    payload={
        "entity_type": "US_SSN",       # or "US_BANK_NUMBER"
        "start": 42,                    # char offset in ORIGINAL text
        "end": 53,
        "replacement": "<REDACTED_SSN>",
    }
)
```

### 2. Agent Cycle Events (when Auditor retries)
```python
# In AuditorAgent.evaluate(), when routing back to Researcher:
audit_logger.log(
    event_type="agent_cycle",
    payload={
        "cycle_number": state["audit_cycles"],
        "reason": "attribution_missing",
        "attempted_risk_level": draft.risk_level,
    }
)
```

### 3. Risk Flag Events (when High Risk is detected)
```python
# In AuditorAgent.evaluate(), when finalizing a High Risk assessment:
audit_logger.log(
    event_type="risk_flag",
    payload={
        "risk_level": "High Risk",
        "risk_score": assessment.risk_score,
        "source_doc_ids": assessment.source_doc_ids,
    }
)
```

### 4. Final Result Event (always, for every completed request)
```python
# In src/api/app.py, after graph.ainvoke() returns:
audit_logger.log(
    event_type="final_result",
    payload={
        "risk_level": result.risk_level,
        "risk_score": result.risk_score,
        "regulatory_citations": result.regulatory_citations,
        "source_doc_ids": result.source_doc_ids,
        "audit_cycles_used": state["audit_cycles"],
    }
)
```

### 5. Error Events (on any exception)
```python
# In src/api/app.py, in the exception handler:
audit_logger.log(
    event_type="error",
    payload={
        "error_type": type(exc).__name__,
        "message": str(exc),
        "http_status": status_code,
    }
)
```

## Log File Format

One JSON object per line (JSONL). Example:

```jsonl
{"timestamp":"2024-01-15T10:23:45.123456+00:00","event_type":"pii_mask","payload":{"entity_type":"US_SSN","start":42,"end":53,"replacement":"<REDACTED_SSN>"}}
{"timestamp":"2024-01-15T10:23:45.234567+00:00","event_type":"agent_cycle","payload":{"cycle_number":1,"reason":"attribution_missing","attempted_risk_level":"High Risk"}}
{"timestamp":"2024-01-15T10:23:46.789012+00:00","event_type":"final_result","payload":{"risk_level":"Unverified Risk","risk_score":72,"regulatory_citations":[],"source_doc_ids":[],"audit_cycles_used":2}}
```

## structlog Integration

Use `structlog` for console/application logging (not the audit log):

```python
import structlog

logger = structlog.get_logger()
logger.info("pii_masking_complete", entity_count=len(events))
logger.warning("auditor_retry", cycle=state["audit_cycles"])
logger.error("llm_unavailable", url=LLMClient.BASE_URL)
```

The audit JSONL is a separate concern from structlog — structlog is for
developer observability, the JSONL is the compliance record.

## Property 5: Log Grows on Every Request

The audit log must grow by at least 1 entry per completed request.
This is verified by comparing line count before and after:

```python
# test pattern
pre_count = count_lines(audit_log_path)
await client.post("/analyze", json={"query": "test"})
post_count = count_lines(audit_log_path)
assert post_count >= pre_count + 1
```

## Reading the Audit Log

```python
def read_audit_log(log_path: Path) -> list[AuditEntry]:
    entries = []
    with open(log_path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                entries.append(AuditEntry.model_validate_json(line))
    return entries
```

## Common Pitfalls

- **Never truncate or overwrite** `audit.jsonl` — open only in `"a"` mode.
- **Never log raw PII** — only log entity type, span, and replacement token.
- **Don't raise on log write failure** — a logging error must not fail the request.
- **Don't log to structlog instead of the JSONL** for compliance events — they have different retention and access requirements.
- **Always log the `final_result` event** even when the analysis completes without errors — it is the primary compliance record.
