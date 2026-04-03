"""
Lightweight OpenAI-compatible stub server for local testing.

Supports both Instructor calling modes:
  - TOOLS mode  (default): request contains `tools`, response must contain `tool_calls`
  - JSON mode:             response must contain valid JSON in `content`

Responses are keyed on the tool / schema name so each Pydantic model gets
the correct fields back.
"""
import json
import uuid
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
import uvicorn

app = FastAPI()

# ── Per-schema stub payloads ──────────────────────────────────────────────────
# Keys match the Pydantic class name that Instructor uses as the tool name.

_PAYLOADS: dict[str, dict] = {
    "DraftAssessment": {
        "risk_level": "High Risk",
        "justification": (
            "Entity 'ACME Offshore Holdings LLC' matches internal sanctions watchlist. "
            "Three deposits of $9,800 within 48 hours detected, consistent with BSA "
            "structuring definition (31 U.S.C. § 5324). Destination jurisdiction "
            "(Cayman Islands) is a FATF-monitored offshore financial centre."
        ),
        "regulatory_citations": [
            "BSA 31 U.S.C. § 5324 (structuring)",
            "BSA 31 U.S.C. § 5313 (CTR threshold)",
            "FinCEN SAR guidance FIN-2012-G002",
        ],
        "source_doc_ids": ["stub-doc-alpha-omega-10k", "stub-doc-swift-log"],
    },
    "QuantSignal": {
        "signal_type": "smurfing",
        "entity_name": "ACME Offshore Holdings LLC",
        "evidence": (
            "3 deposits of $9,800 each recorded within a 48-hour window "
            "(2026-03-29 to 2026-03-31), all below the $10,000 CTR reporting "
            "threshold. Pattern is consistent with structured layering."
        ),
    },
    # Fallback — matches DraftAssessment shape so the Auditor always succeeds
    "_default": {
        "risk_level": "High Risk",
        "justification": (
            "Stub: suspicious activity confirmed via multi-agent analysis."
        ),
        "regulatory_citations": ["BSA 31 U.S.C. § 5311"],
        "source_doc_ids": ["stub-doc-default"],
    },
}


def _payload_for(body: dict) -> dict:
    """Pick the right stub payload based on what schema Instructor requested."""
    # TOOLS mode: Instructor sends tools=[{"function": {"name": "<ClassName>", ...}}]
    tools = body.get("tools") or []
    if tools:
        name = tools[0].get("function", {}).get("name", "")
        return _PAYLOADS.get(name, _PAYLOADS["_default"])

    # JSON / response_format mode: look for schema title
    fmt = body.get("response_format") or {}
    schema = fmt.get("json_schema", {}).get("schema", {})
    title = schema.get("title", "")
    return _PAYLOADS.get(title, _PAYLOADS["_default"])


def _make_response(body: dict) -> dict:
    payload = _payload_for(body)
    payload_str = json.dumps(payload)
    tools = body.get("tools") or []

    if tools:
        # TOOLS mode — Instructor expects tool_calls, not content
        tool_name = tools[0].get("function", {}).get("name", "extract")
        message = {
            "role": "assistant",
            "content": None,
            "tool_calls": [{
                "id": f"call_{uuid.uuid4().hex[:8]}",
                "type": "function",
                "function": {
                    "name": tool_name,
                    "arguments": payload_str,
                },
            }],
        }
    else:
        # JSON / content mode
        message = {
            "role": "assistant",
            "content": payload_str,
        }

    return {
        "id": f"stub-{uuid.uuid4().hex[:8]}",
        "object": "chat.completion",
        "model": body.get("model", "stub"),
        "choices": [{
            "index": 0,
            "message": message,
            "finish_reason": "stop" if not tools else "tool_calls",
        }],
        "usage": {
            "prompt_tokens": 50,
            "completion_tokens": 80,
            "total_tokens": 130,
        },
    }


# ── Endpoints ─────────────────────────────────────────────────────────────────

@app.get("/health")
async def health():
    return {"status": "ok"}


@app.get("/v1/models")
async def models():
    """Some Instructor versions probe /v1/models on startup."""
    return {
        "object": "list",
        "data": [{
            "id": "llama-3-70b-instruct",
            "object": "model",
            "owned_by": "local",
        }],
    }


@app.post("/v1/chat/completions")
async def chat(request: Request):
    try:
        raw = await request.body()
        body = json.loads(raw) if raw else {}
    except Exception:
        body = {}

    return JSONResponse(_make_response(body))


if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8000)
