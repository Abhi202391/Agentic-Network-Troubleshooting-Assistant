"""Agent 3 — Incident summarizer as a LangChain Runnable."""

from __future__ import annotations

import json
from typing import Any

from langchain_core.prompts import ChatPromptTemplate
from langchain_core.runnables import Runnable, RunnableLambda
from langchain_openai import ChatOpenAI

from agents.schemas import SummarizerOutput
from config import OPENAI_MODEL


SUMMARIZER_SYSTEM = """You are an incident reporting specialist.
Write a concise final report using ONLY provided state fields.
Distinguish proposed vs approved vs executed vs verified actions.
Mark status RESOLVED (SIMULATED) only when verification shows successful inter-VLAN connectivity after change.
If human rejected approval, status PENDING and note network unchanged.
If escalated after max research attempts, status ESCALATED.
Do not invent data. Return SummarizerOutput JSON."""


def build_summarizer_runnable(llm: ChatOpenAI | None = None) -> Runnable:
    model = llm or ChatOpenAI(model=OPENAI_MODEL, temperature=0)
    structured = model.with_structured_output(SummarizerOutput, method="function_calling")
    prompt = ChatPromptTemplate.from_messages(
        [
            ("system", SUMMARIZER_SYSTEM),
            (
                "human",
                "Incident ID: {incident_id}\nDescription: {incident_description}\n"
                "Investigation report: {investigation_report}\n"
                "Critic feedback: {critic_feedback}\n"
                "Human approved: {human_approved}\n"
                "Change execution: {change_execution_result}\n"
                "Verification results: {verification_results}\n"
                "Escalation reason: {escalation_reason}",
            ),
        ]
    )

    def _format_input(state: dict[str, Any]) -> dict[str, Any]:
        return {
            "incident_id": state.get("incident_id", ""),
            "incident_description": state.get("incident_description", ""),
            "investigation_report": json.dumps(state.get("investigation_report") or {}, indent=2),
            "critic_feedback": json.dumps(state.get("critic_feedback") or {}, indent=2),
            "human_approved": state.get("human_approved"),
            "change_execution_result": json.dumps(state.get("change_execution_result") or {}, indent=2),
            "verification_results": json.dumps(state.get("verification_results") or [], indent=2),
            "escalation_reason": state.get("escalation_reason") or "",
        }

    return RunnableLambda(_format_input) | prompt | structured