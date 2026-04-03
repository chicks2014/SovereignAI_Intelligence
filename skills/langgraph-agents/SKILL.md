---
name: langgraph-agents
description: >
  Use this skill whenever writing or editing any file in src/agents/. Triggers include:
  implementing or modifying the Researcher, Quant, or Auditor agents, editing the
  LangGraph state machine in graph.py, adding new nodes or conditional edges,
  debugging agent cycle-back logic, or changing AgentState fields. Also use when
  the orchestration timeout (15s), retry count (max 2), or agent invocation order
  need to be enforced or tested. This skill covers the full LangGraph state machine
  pattern used in this project.
---

# LangGraph Agent Orchestration

## State Machine Overview

```
[START] → researcher → quant → auditor → [END]
                                  ↓ (audit_cycles < 2 AND attribution missing)
                               researcher (retry)
```

The graph is **cyclic**: the Auditor can send execution back to the Researcher
up to 2 times. On the 3rd pass through the Auditor, the risk level is downgraded
to `UNVERIFIED` regardless of attribution status.

## AgentState Definition

```python
# src/agents/graph.py
from typing import Annotated, TypedDict
from src.models import (
    RetrievedChunk, QuantSignal, DraftAssessment, RiskAssessment
)

class AgentState(TypedDict):
    query: str                               # original query (audit only)
    masked_text: str                         # PII-scrubbed — used by all agents
    retrieved_chunks: list[RetrievedChunk]   # set by Researcher
    quant_signals: list[QuantSignal]         # set by Quant
    draft_assessment: DraftAssessment | None # set by Auditor on first pass
    audit_cycles: int                        # incremented by Auditor on retry
    final_assessment: RiskAssessment | None  # set when Auditor approves
```

**Rule:** Agents read from state, return a dict with only the keys they update.
Never mutate state in-place.

## Graph Construction

```python
# src/agents/graph.py
from langgraph.graph import StateGraph, END

def build_graph() -> StateGraph:
    graph = StateGraph(AgentState)

    graph.add_node("researcher", researcher_node)
    graph.add_node("quant", quant_node)
    graph.add_node("auditor", auditor_node)

    graph.set_entry_point("researcher")
    graph.add_edge("researcher", "quant")
    graph.add_edge("quant", "auditor")

    # Conditional edge: retry or finish
    graph.add_conditional_edges(
        "auditor",
        route_auditor,          # routing function — see below
        {
            "retry": "researcher",
            "done": END,
        }
    )

    return graph.compile()
```

## Routing Function

```python
def route_auditor(state: AgentState) -> str:
    """
    Returns "retry" if attribution is missing and retries remain.
    Returns "done" otherwise.
    """
    assessment = state.get("draft_assessment")
    cycles = state.get("audit_cycles", 0)

    needs_attribution = (
        assessment is not None
        and assessment.risk_level == "High Risk"
        and not assessment.source_doc_ids
    )

    if needs_attribution and cycles < 2:
        return "retry"
    return "done"
```

## Agent Node Pattern

Each agent is a plain async function that accepts `AgentState` and returns a
partial state dict:

```python
async def researcher_node(state: AgentState) -> dict:
    chunks = await researcher.retrieve(state["masked_text"])
    return {"retrieved_chunks": chunks}

async def quant_node(state: AgentState) -> dict:
    signals = await quant.analyze(state["retrieved_chunks"])
    return {"quant_signals": signals}

async def auditor_node(state: AgentState) -> dict:
    result = await auditor.evaluate(state)
    if result.is_final:
        return {
            "final_assessment": result.assessment,
            "draft_assessment": None,
        }
    # Returning a draft triggers retry via route_auditor
    return {
        "draft_assessment": result.draft,
        "audit_cycles": state["audit_cycles"] + 1,
    }
```

## Timeout Enforcement (15 seconds)

Wrap the entire graph invocation in `asyncio.wait_for`:

```python
# src/api/app.py
import asyncio

try:
    result = await asyncio.wait_for(
        graph.ainvoke(initial_state),
        timeout=15.0
    )
except asyncio.TimeoutError:
    raise HTTPException(status_code=504, detail="Analysis timed out")
```

**Never** put the timeout inside an individual agent node — it must cover the
full multi-agent execution including retries.

## Researcher Agent

File: `src/agents/researcher.py`

```python
class ResearcherAgent:
    def __init__(self, qdrant_client, embedder, llm_client):
        ...

    async def retrieve(self, masked_query: str) -> list[RetrievedChunk]:
        """
        1. Embed masked_query using BAAI/bge-large-en-v1.5
        2. Query Qdrant for top-5 results
        3. Return list[RetrievedChunk] — every chunk MUST have non-empty doc_id
        """
        ...
```

**Invariant:** Every `RetrievedChunk` must have a non-empty `doc_id`. If Qdrant
returns a result without metadata, raise `VectorStoreError`.

## Quant Agent

File: `src/agents/quant.py`

```python
class QuantAgent:
    SMURFING_THRESHOLD = 3          # minimum deposit count
    SMURFING_AMOUNT_LIMIT = 10_000  # USD
    SMURFING_WINDOW_HOURS = 24

    async def analyze(self, chunks: list[RetrievedChunk]) -> list[QuantSignal]:
        """
        1. Parse SWIFT transaction data from chunks
        2. Apply smurfing detection rule
        3. Call vLLM to interpret signals in context
        4. Return list[QuantSignal]
        """
        ...
```

Smurfing rule: flag any entity with ≥3 deposits each < $10,000 within a 24-hour window.

## Auditor Agent

File: `src/agents/auditor.py`

```python
class AuditorAgent:
    MAX_CYCLES = 2

    async def evaluate(self, state: AgentState) -> AuditResult:
        """
        1. Build prompt from retrieved_chunks + quant_signals + draft_assessment
        2. Call vLLM with RiskAssessment as response_model
        3. If risk_level == HIGH and source_doc_ids empty:
             - If audit_cycles < MAX_CYCLES: return DraftAssessment (triggers retry)
             - If audit_cycles >= MAX_CYCLES: downgrade to UNVERIFIED, return final
        4. Otherwise: return final RiskAssessment
        """
        ...
```

## Audit Log: Agent Cycle Events

Every time the Auditor triggers a retry, log an `agent_cycle` event:

```python
audit_logger.log(
    event_type="agent_cycle",
    payload={
        "cycle_number": state["audit_cycles"],
        "reason": "attribution_missing",
        "risk_level_attempted": draft.risk_level,
    }
)
```

## Common Pitfalls

- **Don't import `query` from state in agent nodes** — always use `masked_text`.
- **Don't hardcode cycle limit** — use `AuditorAgent.MAX_CYCLES = 2` so tests can override it.
- **Don't use `graph.invoke()`** (sync) in FastAPI — use `graph.ainvoke()` (async).
- **Conditional edges must be exhaustive** — the routing function must handle every possible
  return value; unhandled values cause a silent hang.
- **State dicts are merged, not replaced** — returning `{"retrieved_chunks": [...]}` does
  not clear other keys; only explicitly returned keys are updated.
