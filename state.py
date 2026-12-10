"""Shared LangGraph state definitions."""

from __future__ import annotations

import operator
from typing import Annotated, Any, Literal, TypedDict

from langgraph.graph.message import add_messages


class InvestigationReport(TypedDict, total=False):
    incident_id: str
    summary: str
    evidence: list[str]
    probable_root_cause: str
    proposed_corrective_action: dict[str, Any] | None
    verification_plan: list[str]
    tool_calls_used: int


class CriticFeedback(TypedDict, total=False):
    score: int
    approved: bool
    missing_evidence: list[str]
    critical_issues: list[str]
    comments: str


class FinalReport(TypedDict, total=False):
    incident_id: str
    status: Literal["RESOLVED (SIMULATED)", "PENDING", "ESCALATED"]
    narrative: str
    sections: dict[str, Any]


class IncidentState(TypedDict, total=False):
    incident_id: str
    incident_description: str
    messages: Annotated[list, add_messages]
    investigation_plan: str
    tool_results: Annotated[list[dict[str, Any]], operator.add]
    tool_call_count: int
    investigation_report: InvestigationReport | None
    research_attempt: int
    critic_feedback: CriticFeedback | None
    proposed_change: dict[str, Any] | None
    human_approved: bool | None
    change_execution_result: dict[str, Any] | None
    verification_results: list[dict[str, Any]]
    final_report: FinalReport | None
    escalation_reason: str | None
    phase: str