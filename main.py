"""FastAPI application exposing Researcher, Critic, and Summarizer agents."""

from __future__ import annotations

from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware

import config
from agents.schemas import ResearcherTurn
from api.deps import (
    apply_researcher_turn,
    get_critic,
    get_researcher,
    get_simulator,
    get_summarizer,
    get_tool_registry,
    researcher_state_from_request,
)
from api.schemas import (
    CriticRequest,
    CriticResponse,
    HealthResponse,
    IncidentInfo,
    ResearcherRequest,
    ResearcherResponse,
    ResearcherToolStep,
    ResearcherWithToolsRequest,
    ResearcherWithToolsResponse,
    SummarizerRequest,
    SummarizerResponse,
)
from graph.workflow import _apply_evidence_gate
from tools.registry import ALLOWED_TOOLS


def _ensure_openai() -> None:
    if not config.OPENAI_API_KEY:
        raise HTTPException(
            status_code=503,
            detail="OPENAI_API_KEY is not set. Add it to .env and restart the API.",
        )


@asynccontextmanager
async def lifespan(_app: FastAPI):
    yield
    get_researcher.cache_clear()
    get_critic.cache_clear()
    get_summarizer.cache_clear()


app = FastAPI(
    title="Agentic Network Troubleshooting API",
    description="Invoke Researcher, Critic, and Summarizer agents independently.",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    return HealthResponse(
        status="ok",
        openai_configured=bool(config.OPENAI_API_KEY),
        model=config.OPENAI_MODEL,
    )


@app.get("/incidents", response_model=list[IncidentInfo])
def list_incidents() -> list[IncidentInfo]:
    return [
        IncidentInfo(incident_id=iid, description=text) for iid, text in config.INCIDENTS.items()
    ]


@app.post("/agents/researcher", response_model=ResearcherResponse)
def invoke_researcher(body: ResearcherRequest) -> ResearcherResponse:
    _ensure_openai()
    state = researcher_state_from_request(body)
    turn = get_researcher().invoke(state)
    new_state = apply_researcher_turn(state, turn)
    return ResearcherResponse(output=turn, state=new_state)


@app.post("/agents/researcher/with-tools", response_model=ResearcherWithToolsResponse)
def invoke_researcher_with_tools(body: ResearcherWithToolsRequest) -> ResearcherWithToolsResponse:
    _ensure_openai()
    if body.reset_simulator:
        get_simulator().reset_from_baseline()

    registry = get_tool_registry()
    state = researcher_state_from_request(body)
    steps: list[ResearcherToolStep] = []
    researcher = get_researcher()

    for _ in range(body.max_steps):
        turn: ResearcherTurn = researcher.invoke(state)
        tool_result = None
        state = apply_researcher_turn(state, turn)

        if turn.action == "call_tool" and turn.tool_call:
            name = turn.tool_call.tool_name
            if name in ALLOWED_TOOLS and name != "change_request":
                state["tool_call_count"] = state.get("tool_call_count", 0) + 1
                if state["tool_call_count"] > config.MAX_TOOL_CALLS_PER_INVESTIGATION:
                    steps.append(ResearcherToolStep(turn=turn, tool_result={"error": "tool_budget_exhausted"}))
                    break
                tool_result = registry.execute(name, turn.tool_call.arguments)
                state.setdefault("tool_results", []).append(tool_result)
            steps.append(ResearcherToolStep(turn=turn, tool_result=tool_result))
            continue

        steps.append(ResearcherToolStep(turn=turn, tool_result=None))
        break

    return ResearcherWithToolsResponse(steps=steps, state=state)


@app.post("/agents/critic", response_model=CriticResponse)
def invoke_critic(body: CriticRequest) -> CriticResponse:
    _ensure_openai()
    state: dict[str, Any] = {
        "incident_id": body.incident_id,
        "tool_results": body.tool_results,
        "investigation_report": body.investigation_report,
    }
    review = get_critic().invoke(state)
    feedback = {
        "score": review.score,
        "approved": review.approved,
        "missing_evidence": list(review.missing_evidence),
        "critical_issues": list(review.critical_issues),
        "comments": review.comments,
    }
    feedback = _apply_evidence_gate(state, feedback)
    enforced = (
        feedback["approved"]
        and feedback["score"] >= config.CRITIC_APPROVAL_THRESHOLD
        and not feedback["critical_issues"]
    )
    feedback["approved"] = enforced
    return CriticResponse(output=review, enforced_approved=enforced)


@app.post("/agents/summarizer", response_model=SummarizerResponse)
def invoke_summarizer(body: SummarizerRequest) -> SummarizerResponse:
    _ensure_openai()
    description = body.incident_description or config.INCIDENTS.get(
        body.incident_id, "Network incident."
    )
    state: dict[str, Any] = {
        "incident_id": body.incident_id,
        "incident_description": description,
        "investigation_report": body.investigation_report,
        "critic_feedback": body.critic_feedback,
        "human_approved": body.human_approved,
        "change_execution_result": body.change_execution_result,
        "verification_results": body.verification_results,
        "escalation_reason": body.escalation_reason,
    }
    out = get_summarizer().invoke(state)
    ping_ok = any(
        r.get("tool") == "connectivity_test" and r.get("result", {}).get("success")
        for r in body.verification_results
    )
    if out.status == "RESOLVED (SIMULATED)" and not ping_ok:
        out = out.model_copy(update={"status": "PENDING"})
    return SummarizerResponse(output=out)


@app.get("/")
def root() -> dict[str, str]:
    return {
        "message": "Agentic Network Troubleshooting API",
        "docs": "/docs",
        "researcher": "POST /agents/researcher",
        "researcher_with_tools": "POST /agents/researcher/with-tools",
        "critic": "POST /agents/critic",
        "summarizer": "POST /agents/summarizer",
    }