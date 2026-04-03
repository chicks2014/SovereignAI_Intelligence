import threading
from pathlib import Path

import structlog

from ..models import AuditEntry

log = structlog.get_logger(__name__)


class AuditLogger:
    """Append-only JSONL audit logger. Thread-safe."""

    def __init__(self, log_path: Path) -> None:
        self._path = Path(log_path)
        self._lock = threading.Lock()
        self._path.parent.mkdir(parents=True, exist_ok=True)

    def append(self, entry: AuditEntry) -> None:
        """Write *entry* as a single JSON line to the audit log file."""
        line = entry.model_dump_json() + "\n"
        with self._lock:
            with self._path.open("a", encoding="utf-8") as fh:
                fh.write(line)
        log.debug("audit_entry_written", event_type=entry.event_type, path=str(self._path))
