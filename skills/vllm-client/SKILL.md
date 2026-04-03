---
name: vllm-client
description: >
  Use this skill whenever writing or editing src/llm/client.py, changing the model
  used for inference, adjusting Instructor retry logic, modifying LLM prompt templates,
  or debugging schema validation failures from the LLM. Also use when adding a new
  agent that needs to call the local vLLM server. This skill enforces the air-gap
  constraint: the LLM client MUST only connect to 127.0.0.1 and must never be
  pointed at any external API endpoint.
---

# vLLM Local Inference Client

## Air-Gap Rule (Non-Negotiable)

The base URL is ALWAYS `http://127.0.0.1:8000/v1`. This is the only valid host.
Any change to an external URL (openai.com, anthropic.com, etc.) is a security violation.

## LLMClient Interface

```python
# src/llm/client.py
from typing import TypeVar
import instructor
from openai import OpenAI           # vLLM exposes OpenAI-compatible API
from pydantic import BaseModel
from src.audit.logger import AuditLogger

T = TypeVar("T", bound=BaseModel)

class LLMClient:
    BASE_URL = "http://127.0.0.1:8000/v1"
    MODEL = "llama-3.1-70b-instruct"    # must match vLLM --served-model-name
    MAX_RETRIES = 3                      # Instructor schema validation retries

    def __init__(self, audit_logger: AuditLogger) -> None:
        raw_client = OpenAI(
            base_url=self.BASE_URL,
            api_key="not-needed",        # vLLM doesn't require a key locally
        )
        self._client = instructor.from_openai(raw_client)
        self._audit = audit_logger

    def complete(self, prompt: str, response_model: type[T]) -> T:
        """
        Calls vLLM with Instructor schema enforcement.
        Retries up to MAX_RETRIES times on schema validation failure.
        Raises SchemaValidationError after exhausting retries.
        Raises LLMUnavailableError if vLLM server is unreachable.
        """
        ...
```

## Error Classes

```python
class LLMUnavailableError(Exception):
    """vLLM server is not running or not reachable on 127.0.0.1:8000."""
    pass

class SchemaValidationError(Exception):
    """LLM output failed Pydantic schema validation after MAX_RETRIES attempts."""
    pass
```

Map to HTTP responses in the FastAPI gateway:
- `LLMUnavailableError` → HTTP 503
- `SchemaValidationError` → HTTP 422

## Instructor Integration

`Instructor` patches the OpenAI client to enforce a Pydantic `response_model`.
It automatically retries on JSON parse errors and schema violations.

```python
# Requesting a structured output:
result: RiskAssessment = llm_client.complete(
    prompt=auditor_prompt,
    response_model=RiskAssessment,
)
# result is a validated RiskAssessment instance — no manual JSON parsing needed
```

Always pass a Pydantic model as `response_model`. Never parse raw JSON from
`choices[0].message.content` manually.

## Prompt Construction Pattern

Build prompts as plain strings. Keep system/user separation clear:

```python
AUDITOR_SYSTEM = """You are a financial compliance auditor. You must output a
RiskAssessment JSON object. For High Risk verdicts, source_doc_ids must be
populated from the retrieved document IDs provided in context."""

def build_auditor_prompt(
    masked_query: str,
    chunks: list[RetrievedChunk],
    signals: list[QuantSignal],
) -> str:
    chunk_text = "\n".join(
        f"[DOC:{c.doc_id}] {c.snippet}" for c in chunks
    )
    signal_text = "\n".join(
        f"Signal: {s.signal_type} — Entity: {s.entity_name} — {s.evidence}"
        for s in signals
    )
    return f"""
Query: {masked_query}

Retrieved Documents:
{chunk_text}

Quantitative Signals:
{signal_text}

Produce a RiskAssessment. If risk_level is High Risk, source_doc_ids must
reference at least one DOC ID from the Retrieved Documents above.
"""
```

## vLLM Server Configuration

The server must be started with these flags for Instructor compatibility:

```bash
vllm serve meta-llama/Meta-Llama-3.1-70B-Instruct \
  --host 127.0.0.1 \
  --port 8000 \
  --served-model-name llama-3.1-70b-instruct \
  --quantization awq \           # or bitsandbytes for 4-bit
  --gpu-memory-utilization 0.9 \
  --max-model-len 8192
```

Key flags:
- `--host 127.0.0.1` — air-gap enforcement at the server level
- `--served-model-name` — must match `LLMClient.MODEL`
- Do NOT use `--host 0.0.0.0` in any environment

## DeepSeek-R1 for the Auditor

The Auditor agent uses the reasoning model for higher accuracy:

```python
# In AuditorAgent, use a separate client instance:
auditor_llm = LLMClient(model="deepseek-r1-distill", audit_logger=logger)
```

Start a second vLLM server on port 8001 for the reasoning model, or use vLLM's
`--enable-prefix-caching` to share one server with multiple model weights.

## Async Usage

The `complete()` method is synchronous (Instructor doesn't natively support async).
Run it in a thread pool to avoid blocking the event loop:

```python
import asyncio
from functools import partial

async def call_llm_async(client: LLMClient, prompt: str, model: type[T]) -> T:
    loop = asyncio.get_event_loop()
    return await loop.run_in_executor(None, partial(client.complete, prompt, model))
```

## Common Pitfalls

- **Don't hardcode `api_key="sk-...""`** — vLLM local doesn't need it; any real key is a leak risk.
- **Don't call `response.choices[0].message.content`** — use Instructor's `response_model` return.
- **Don't swallow `InstructorRetryException`** — re-raise as `SchemaValidationError`.
- **Don't use `async def complete()`** — Instructor is sync; wrap with `run_in_executor` instead.
- **Don't point `BASE_URL` at any external host** — this is the primary air-gap enforcement point.
