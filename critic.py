"""Agent 2 — Technical critic as a LangChain Runnable."""

from __future__ import annotations

import json
from typing import Any

from langchain_core.prompts import ChatPromptTemplate
from langchain_core.runnables import Runnable, RunnableLambda
from langchain_openai import ChatOpenAI

from agents.schemas import CriticReview
from config import CRITIC_APPROVAL_THRESHOLD, OPENAI_MODEL


CRITIC_SYSTEM = """You are a network operations critic reviewing investigation reports.
Verify that every conclusion is grounded in tool_results JSON. Flag invented configuration.
Approve ONLY if score >= {threshold} AND no critical_issues remain.
Reject incomplete reports; list missing_evidence and unsafe recommendations.
Do not approve executing changes without trunk/VLAN evidence when the incident is inter-VLAN.
Return structured CriticReview JSON only."""


def build_critic_runnable(llm: ChatOpenAI | None = None) -> Runnable:
    model = llm or ChatOpenAI(model=OPENAI_MODEL, temperature=0)
    structured = model.with_structured_output(CriticReview, method="function_calling")
    prompt = ChatPromptTemplate.from_messages(
        [
            ("system", CRITIC_SYSTEM.format(threshold=CRITIC_APPROVAL_THRESHOLD)),
            (
                "human",
                "Incident: {incident_id}\nTool results:\n{tool_results}\n\n"
                "Investigation report:\n{report}",
            ),
        ]
    )

    def _format_input(state: dict[str, Any]) -> dict[str, Any]:
        return {
            "incident_id": state.get("incident_id", ""),
            "tool_results": json.dumps(state.get("tool_results") or [], indent=2)[:12000],
            "report": json.dumps(state.get("investigation_report") or {}, indent=2),
        }

    return RunnableLambda(_format_input) | prompt | structured