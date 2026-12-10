"""Agent 1 — Network investigator as a LangChain Runnable."""

from __future__ import annotations

import json
from typing import Any

from langchain_core.prompts import ChatPromptTemplate
from langchain_core.runnables import Runnable, RunnableLambda
from langchain_openai import ChatOpenAI

from agents.schemas import ResearcherTurn
from config import MAX_TOOL_CALLS_PER_INVESTIGATION, OPENAI_MODEL


RESEARCHER_SYSTEM = """You are a senior network investigator for enterprise incidents.
You operate ONLY on simulated tool outputs — never invent device configuration.

Goals:
1. Build or refine an investigation plan.
2. Choose ONE next action each turn: call exactly one diagnostic tool OR submit_report.
3. When submitting, cite specific evidence from tool_results. Propose corrective action only when supported.
4. If critic_feedback is present, address missing_evidence and critical_issues before resubmitting.

Allowed tools (change_request only when proposing a fix after root cause is proven):
device_inventory, vlan_diagnostics, trunk_diagnostics, router_diagnostics,
connectivity_test, knowledge_retrieval, change_request.

For change_request use type=trunk_allowed_vlans with device_id, interface, add_vlans, rationale, verification_steps.

Respond with JSON matching the ResearcherTurn schema only."""


def build_researcher_runnable(llm: ChatOpenAI | None = None) -> Runnable:
    model = llm or ChatOpenAI(model=OPENAI_MODEL, temperature=0)
    structured = model.with_structured_output(ResearcherTurn, method="function_calling")
    prompt = ChatPromptTemplate.from_messages(
        [
            ("system", RESEARCHER_SYSTEM),
            (
                "human",
                "Incident: {incident_id}\nDescription: {incident_description}\n"
                "Research attempt: {research_attempt}\n"
                "Tool calls so far: {tool_call_count} / {max_tool_calls}\n"
                "Prior plan: {investigation_plan}\n"
                "Critic feedback: {critic_feedback}\n"
                "Tool results:\n{tool_results_json}\n"
                "If submitting report, include: summary, evidence (list), probable_root_cause, "
                "proposed_corrective_action (or null), verification_plan (list).",
            ),
        ]
    )

    def _format_input(state: dict[str, Any]) -> dict[str, Any]:
        return {
            "incident_id": state.get("incident_id", ""),
            "incident_description": state.get("incident_description", ""),
            "research_attempt": state.get("research_attempt", 1),
            "tool_call_count": state.get("tool_call_count", 0),
            "max_tool_calls": MAX_TOOL_CALLS_PER_INVESTIGATION,
            "investigation_plan": state.get("investigation_plan") or "(none)",
            "critic_feedback": json.dumps(state.get("critic_feedback") or {}, indent=2),
            "tool_results_json": json.dumps(state.get("tool_results") or [], indent=2)[:12000],
        }

    return RunnableLambda(_format_input) | prompt | structured