import asyncio
from datetime import datetime, timedelta

from ..llm.client import LLMClient
from ..models import AgentState, QuantSignal


class QuantAgent:
    def __init__(self, llm_client: LLMClient) -> None:
        self.llm_client = llm_client

    def _detect_smurfing(self, chunks: list[str]) -> list[dict]:
        """Parse SWIFT transaction lines and find entities with >=3 deposits < $10k within 24h."""
        entity_deposits: dict[str, list[dict]] = {}

        for chunk in chunks:
            for line in chunk.splitlines():
                line = line.strip()
                if not line:
                    continue
                try:
                    parts = dict(kv.split("=", 1) for kv in line.split(",") if "=" in kv)
                    entity = parts["entity"]
                    amount = float(parts["amount"])
                    ts = datetime.fromisoformat(parts["timestamp"])
                except (KeyError, ValueError):
                    continue

                entity_deposits.setdefault(entity, []).append(
                    {"amount": amount, "timestamp": ts}
                )

        hits = []
        for entity, deposits in entity_deposits.items():
            sub_threshold = [d for d in deposits if d["amount"] < 10_000]
            if len(sub_threshold) < 3:
                continue

            sub_threshold.sort(key=lambda d: d["timestamp"])
            window: list[dict] = []
            for deposit in sub_threshold:
                window.append(deposit)
                window = [
                    d for d in window
                    if deposit["timestamp"] - d["timestamp"] <= timedelta(hours=24)
                ]
                if len(window) >= 3:
                    hits.append({
                        "entity_name": entity,
                        "deposits": [
                            {"amount": d["amount"], "timestamp": d["timestamp"].isoformat()}
                            for d in window
                        ],
                    })
                    break  # one hit per entity is enough

        return hits

    async def _signal_for_hit(self, hit: dict) -> QuantSignal:
        prompt = (
            f"Analyze the following smurfing pattern detected for entity '{hit['entity_name']}'.\n"
            f"Deposits: {hit['deposits']}\n"
            "Provide a structured risk signal with signal_type, entity_name, and evidence."
        )
        return await self.llm_client.acomplete(prompt, QuantSignal)

    async def run(self, state: AgentState) -> AgentState:
        swift_chunks = [
            chunk.snippet
            for chunk in state["retrieved_chunks"]
            if chunk.source_type == "swift_csv"
        ]

        if not swift_chunks:
            return {**state, "quant_signals": []}

        smurfing_hits = self._detect_smurfing(swift_chunks)

        if not smurfing_hits:
            return {**state, "quant_signals": []}

        # Fire all per-hit LLM calls concurrently
        signals = await asyncio.gather(*[self._signal_for_hit(h) for h in smurfing_hits])
        return {**state, "quant_signals": list(signals)}
