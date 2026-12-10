"""Pydantic schemas for structured agent outputs."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


class ToolCallSpec(BaseModel):
    tool_name: Literal[
        "device_inventory",
        "vlan_diagnostics",
        "trunk_diagnostics",
        "router_diagnostics",
        "connectivity_test",
        "knowledge_retrieval",
        "change_request",
    ]
    arguments: dict[str, Any] = Field(default_factory=dict)
    rationale: str = ""


class ResearcherTurn(BaseModel):
    action: Literal["call_tool", "submit_report"]
    tool_call: ToolCallSpec | None = None
    investigation_plan: str | None = None
    report: dict[str, Any] | None = None


class CriticReview(BaseModel):
    score: int = Field(ge=0, le=100)
    approved: bool
    missing_evidence: list[str] = Field(default_factory=list)
    critical_issues: list[str] = Field(default_factory=list)
    comments: str = ""


class SummarizerOutput(BaseModel):
    status: Literal["RESOLVED (SIMULATED)", "PENDING", "ESCALATED"]
    narrative: str
    sections: dict[str, Any] = Field(default_factory=dict)