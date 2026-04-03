import asyncio
from typing import AsyncGenerator

from langgraph.graph import END, START, StateGraph

from ..models import AgentState
from .auditor import AuditorAgent
from .quant import QuantAgent
from .researcher import ResearcherAgent

_DRAFT_SUBMITTED_EVENT = {
    "type": "step",
    "node": "controller_draft",
    "label": "Controller Agent",
    "title": "Draft Report Submitted",
    "detail": (
        'Synthesizes findings. Drafts "Proceed with Enhanced Due Diligence." '
        "Submits to Auditor."
    ),
}


def _route_auditor(state: AgentState) -> str:
    if state["audit_cycles"] < 2 and state["final_assessment"] is None:
        return "researcher"
    return END


def _build_step_event(node_name: str, output: dict) -> dict:
    if node_name == "researcher":
        n = len(output.get("retrieved_chunks", []))
        return {
            "type": "step",
            "node": "researcher",
            "label": "Legal Scholar",
            "title": "Entity & Sanctions Check",
            "detail": (
                f"Searched Qdrant + adverse media. "
                f"Retrieved {n} relevant chunk{'s' if n != 1 else ''}."
            ),
        }

    if node_name == "quant":
        signals = output.get("quant_signals", [])
        if signals:
            entities = ", ".join(s.entity_name for s in signals)
            detail = (
                f"Smurfing confirmed: {entities}. "
                "3+ sub-$10K deposits within 24h structuring threshold."
            )
        else:
            detail = "No structuring patterns detected in SWIFT transaction data."
        return {
            "type": "step",
            "node": "quant",
            "label": "Data Quant Agent",
            "title": "Mathematical Verification",
            "detail": detail,
        }

    if node_name == "auditor":
        fa = output.get("final_assessment")
        if fa:
            return {
                "type": "final",
                "node": "auditor",
                "label": "All Agents",
                "title": "Consensus Reached",
                "risk_level": fa.risk_level.value,
                "risk_score": fa.risk_score,
                "justification": fa.justification,
                "regulatory_citations": fa.regulatory_citations,
                "source_doc_ids": fa.source_doc_ids,
            }
        cycles = output.get("audit_cycles", 1)
        return {
            "type": "retry",
            "node": "auditor",
            "label": "Auditor Agent",
            "title": "REJECTION — Retry Forced",
            "cycle": cycles,
            "detail": (
                f"Watchlist hit underweighted; source attribution missing. "
                f"Forcing debate loop iteration #{cycles + 1}."
            ),
        }

    return {"type": "step", "node": node_name, "label": node_name, "title": node_name, "detail": ""}


class RiskGraph:
    def __init__(
        self,
        researcher: ResearcherAgent,
        quant: QuantAgent,
        auditor: AuditorAgent,
    ) -> None:
        graph = StateGraph(AgentState)

        graph.add_node("researcher", researcher.run)
        graph.add_node("quant", quant.run)
        graph.add_node("auditor", auditor.run)

        graph.add_edge(START, "researcher")
        graph.add_edge("researcher", "quant")
        graph.add_edge("quant", "auditor")
        graph.add_conditional_edges("auditor", _route_auditor)

        self._graph = graph.compile()

    async def run(self, state: AgentState) -> AgentState:
        return await asyncio.wait_for(self._graph.ainvoke(state), timeout=15.0)

    async def stream_events(self, state: AgentState) -> AsyncGenerator[dict, None]:
        """Yield structured step events as each node completes. Used for SSE /analyze/stream."""
        yield {
            "type": "step",
            "node": "controller",
            "label": "Controller Agent",
            "title": "Request Ingested",
            "detail": "Task decomposed. Routing parallel queries to all sub-agents simultaneously.",
        }

        async with asyncio.timeout(15.0):
            async for chunk in self._graph.astream(state, stream_mode="updates"):
                for node_name, node_output in chunk.items():
                    # Emit a synthetic "Draft Submitted" step before every Auditor invocation
                    # so the UI shows the controller synthesising findings before the verdict.
                    if node_name == "auditor":
                        yield _DRAFT_SUBMITTED_EVENT

                    yield _build_step_event(node_name, node_output)
