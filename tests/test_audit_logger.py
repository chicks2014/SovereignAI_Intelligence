import tempfile
from datetime import datetime, timezone
from pathlib import Path

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from src.audit.logger import AuditLogger
from src.models import AuditEntry


def _line_count(path: Path) -> int:
    if not path.exists():
        return 0
    return sum(1 for _ in path.open("r", encoding="utf-8"))


def test_append_increases_line_count_by_one(tmp_path: Path) -> None:
    log_file = tmp_path / "audit.jsonl"
    logger = AuditLogger(log_file)

    entry = AuditEntry(
        timestamp=datetime.now(timezone.utc).isoformat(),
        event_type="final_result",
        payload={"risk_level": "High Risk", "score": 85},
    )

    before = _line_count(log_file)
    logger.append(entry)
    after = _line_count(log_file)

    assert after - before == 1


# Feature: air-gapped-financial-risk-analysis, Property 5: Audit Log Grows on Every Analysis
@given(
    entry=st.builds(
        AuditEntry,
        timestamp=st.text(min_size=1),
        event_type=st.sampled_from(["pii_mask", "risk_flag", "agent_cycle", "final_result"]),
        payload=st.dictionaries(st.text(), st.text()),
    )
)
@settings(max_examples=100)
def test_audit_log_grows_on_append(entry: AuditEntry) -> None:
    """**Validates: Requirements 5**
    For any AuditEntry, appending it to the log increases the line count by ≥1.
    """
    fd, tmp_path = tempfile.mkstemp(suffix=".jsonl")
    import os
    os.close(fd)
    log_file = Path(tmp_path)
    try:
        logger = AuditLogger(log_file)
        before = sum(1 for _ in log_file.open("r", encoding="utf-8")) if log_file.exists() else 0
        logger.append(entry)
        after = sum(1 for _ in log_file.open("r", encoding="utf-8"))
        assert after - before >= 1
    finally:
        log_file.unlink(missing_ok=True)
