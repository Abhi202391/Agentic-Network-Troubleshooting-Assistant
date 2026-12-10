"""HTTP request/response models for agent endpoints."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from agents.schemas import CriticReview, ResearcherTurn, SummarizerOutput


class ResearcherRequest(BaseModel):
    incident_id: str = "INC-1001"
    incident_description: str | None = Field(
        default=None,
        description="Override description; defaults to config.INCIDENTS[incident_id]",
    )
    research_attempt: int = 1
    tool_call_count: int = 0
    investigation_plan: str = ""
    critic_feedback: dict[str, Any] | None = None
    tool_results: list[dict[str, Any]] = Field(default_factory=list)
    engineer_question: str | None = Field(
        default=None,
        description="Appended to incident description as an ad-hoc question",
    )


class ResearcherResponse(BaseModel):
    output: ResearcherTurn
    state: dict[str, Any]


class ResearcherToolStep(BaseModel):
    turn: ResearcherTurn
    tool_result: dict[str, Any] | None = None


class ResearcherWithToolsRequest(ResearcherRequest):
    max_steps: int = Field(default=5, ge=1, le=20)
    reset_simulator: bool = False


class ResearcherWithToolsResponse(BaseModel):
    steps: list[ResearcherToolStep]
    state: dict[str, Any]


class CriticRequest(BaseModel):
    incident_id: str = "INC-1001"
    tool_results: list[dict[str, Any]] = Field(default_factory=list)
    investigation_report: dict[str, Any]


class CriticResponse(BaseModel):
    output: CriticReview
    enforced_approved: bool = Field(
        description="Approval after evidence gate (same rules as LangGraph critic node when used server-side)"
    )


class SummarizerRequest(BaseModel):
    incident_id: str = "INC-1001"
    incident_description: str | None = None
    investigation_report: dict[str, Any] | None = None
    critic_feedback: dict[str, Any] | None = None
    human_approved: bool | None = None
    change_execution_result: dict[str, Any] | None = None
    verification_results: list[dict[str, Any]] = Field(default_factory=list)
    escalation_reason: str | None = None


class SummarizerResponse(BaseModel):
    output: SummarizerOutput


class IncidentInfo(BaseModel):
    incident_id: str
    description: str


class HealthResponse(BaseModel):
    status: str
    openai_configured: bool
    model: str