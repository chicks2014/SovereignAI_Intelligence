from ..llm.client import LLMClient
from ..models import AgentState, DraftAssessment, RiskAssessment, RiskLevel

_RISK_SCORES: dict[RiskLevel, int] = {
    RiskLevel.HIGH: 85,
    RiskLevel.MEDIUM: 50,
    RiskLevel.LOW: 20,
    RiskLevel.UNVERIFIED: 10,
}


class AuditorAgent:
    def __init__(self, llm_client: LLMClient) -> None:
        self.llm_client = llm_client

    async def run(self, state: AgentState) -> AgentState:
        chunks_text = "\n".join(
            f"[{c.doc_id}] {c.snippet}" for c in state["retrieved_chunks"]
        )
        signals_text = "\n".join(
            f"{s.signal_type} | {s.entity_name}: {s.evidence}"
            for s in state["quant_signals"]
        )
        prompt = (
            f"Masked transaction text:\n{state['masked_text']}\n\n"
            f"Retrieved regulatory chunks:\n{chunks_text}\n\n"
            f"Quantitative signals:\n{signals_text}\n\n"
            "Produce a risk assessment with risk_level, justification, "
            "regulatory_citations, and source_doc_ids."
        )

        draft: DraftAssessment = await self.llm_client.acomplete(prompt, DraftAssessment)

        if draft.risk_level == RiskLevel.HIGH and not draft.source_doc_ids:
            if state["audit_cycles"] < 2:
                return {
                    **state,
                    "audit_cycles": state["audit_cycles"] + 1,
                    "draft_assessment": draft,
                }
            # Exhausted retries — downgrade
            draft = DraftAssessment(
                risk_level=RiskLevel.UNVERIFIED,
                justification=draft.justification,
                regulatory_citations=draft.regulatory_citations,
                source_doc_ids=[],
            )

        return {
            **state,
            "final_assessment": RiskAssessment(
                risk_level=draft.risk_level,
                justification=draft.justification,
                regulatory_citations=draft.regulatory_citations,
                source_doc_ids=draft.source_doc_ids,
                risk_score=_RISK_SCORES[draft.risk_level],
            ),
        }
