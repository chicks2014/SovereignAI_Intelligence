---
name: pii-masking
description: >
  Use this skill whenever writing or editing any code in src/pii/. Triggers include:
  implementing PIIMasker, adding new PII entity types, writing PII-related tests,
  debugging Presidio recognizer issues, or any task where raw user text must be
  scrubbed before reaching the LLM. Also use when the audit log needs PIIEvent
  entries or when verifying that masked_text (not raw query) flows through AgentState.
  CRITICAL: PII masking must always execute before any vLLM call — this skill
  enforces that invariant.
---

# PII Masking — Microsoft Presidio

## Purpose

Scrub `US_SSN` and `US_BANK_NUMBER` from all user-supplied text before it enters
any LLM prompt. This is a hard security boundary: a `PIIMaskingError` must abort
the request rather than forward raw text.

## Interface Contract

```python
# src/pii/masker.py

from presidio_analyzer import AnalyzerEngine
from presidio_anonymizer import AnonymizerEngine
from src.models import MaskingResult, PIIEvent

class PIIMasker:
    """
    Wraps Presidio AnalyzerEngine + AnonymizerEngine.
    Thread-safe; instantiate once and reuse.
    """

    SUPPORTED_ENTITIES = ["US_SSN", "US_BANK_NUMBER"]
    LANGUAGE = "en"

    def __init__(self) -> None:
        self._analyzer = AnalyzerEngine()
        self._anonymizer = AnonymizerEngine()

    def mask(self, text: str) -> MaskingResult:
        """
        Returns MaskingResult with anonymized_text and one PIIEvent per detected entity.
        Raises PIIMaskingError on any internal Presidio failure.
        """
        ...
```

## Replacement Token Conventions

| Entity Type     | Replacement Token      |
|-----------------|------------------------|
| `US_SSN`        | `<REDACTED_SSN>`       |
| `US_BANK_NUMBER`| `<REDACTED_BANK_ACCT>` |

Always use these exact strings — tests and audit log parsers depend on them.

## PIIEvent Model

```python
class PIIEvent(BaseModel):
    entity_type: str   # "US_SSN" or "US_BANK_NUMBER"
    start: int         # character offset in ORIGINAL text
    end: int           # character offset in ORIGINAL text
    replacement: str   # the token that replaced this span
```

`start`/`end` refer to positions in the **original** text, not the anonymized output.

## Audit Log Integration

Every `PIIEvent` detected must be written to the audit log immediately after masking:

```python
# In PIIMasker.mask(), after anonymization:
for event in result.events:
    audit_logger.log(
        event_type="pii_mask",
        payload={
            "entity_type": event.entity_type,
            "start": event.start,
            "end": event.end,
            "replacement": event.replacement,
        }
    )
```

Never log the original PII value — only the span and replacement token.

## Error Handling

```python
class PIIMaskingError(Exception):
    """Raised when Presidio fails internally. Request must be aborted."""
    pass
```

In `src/api/app.py`, catch `PIIMaskingError` and return HTTP 500. The raw text
must never be forwarded to any downstream component.

## Adding New Entity Types

Register a custom recognizer via Presidio's registry:

```python
from presidio_analyzer import PatternRecognizer, Pattern

new_recognizer = PatternRecognizer(
    supported_entity="IBAN",
    patterns=[Pattern(name="iban_pattern", regex=r"[A-Z]{2}\d{2}[A-Z0-9]{1,30}", score=0.85)]
)
self._analyzer.registry.add_recognizer(new_recognizer)
```

Add the entity name to `SUPPORTED_ENTITIES` and add a replacement token to the
conventions table above.

## AgentState Enforcement

The FastAPI gateway must populate `AgentState.masked_text` from `MaskingResult.anonymized_text`
before the LangGraph graph is invoked. Agents must use `state["masked_text"]` — never
`state["query"]` — when constructing LLM prompts.

```python
# src/api/app.py  ← correct pattern
masking_result = pii_masker.mask(request.query)
state = AgentState(
    query=request.query,             # stored for audit only
    masked_text=masking_result.anonymized_text,  # used by all agents
    ...
)
```

## Common Pitfalls

- **Don't cache anonymized text** across requests — each call gets a fresh `MaskingResult`.
- **Don't run Presidio inside an agent** — masking happens once at the API layer, before
  `LangGraph` is invoked.
- **Don't silence Presidio exceptions** — a silent failure means raw PII reaches the LLM.
- **Presidio is CPU-bound** — if it's slow, run it in a `ThreadPoolExecutor`, not `asyncio`.

## Test Checklist

- [ ] Known SSN format (`123-45-6789`) is replaced with `<REDACTED_SSN>`
- [ ] Known bank account number is replaced with `<REDACTED_BANK_ACCT>`
- [ ] `events` list length equals number of detected PII spans
- [ ] `PIIMaskingError` is raised (not swallowed) on Presidio internal failure
- [ ] Text with no PII returns identical `anonymized_text` and empty `events` list
- [ ] Multiple PII entities in one string all get replaced
