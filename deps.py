"""Shared resources for the FastAPI app."""

from __future__ import annotations

from functools import lru_cache

import config
from agents.critic import build_critic_runnable
from agents.researcher import build_researcher_runnable
from agents.summarizer import build_summarizer_runnable
from simulator.network import NetworkSimulator
from tools.registry import build_tool_registry


@lru_cache
def get_researcher():
    return build_researcher_runnable()


@lru_cache
def get_critic():
    return build_critic_runnable()


@lru_cache
def get_summarizer():
    return build_summarizer_runnable()


def get_simulator() -> NetworkSimulator:
    return NetworkSimulator(config.NETWORK_STATE_PATH)


def get_tool_registry():
    sim = get_simulator()
    return build_tool_registry(sim, config.KNOWLEDGE_BASE_PATH)


def researcher_state_from_request(req) -> dict:
    description = req.incident_description or config.INCIDENTS.get(
        req.incident_id, "Network incident investigation."
    )
    if req.engineer_question:
        description = f"{description}\n\nEngineer question: {req.engineer_question}"
    return {
        "incident_id": req.incident_id,
        "incident_description": description,
        "research_attempt": req.research_attempt,
        "tool_call_count": req.tool_call_count,
        "investigation_plan": req.investigation_plan,
        "critic_feedback": req.critic_feedback,
        "tool_results": req.tool_results,
    }


def apply_researcher_turn(state: dict, turn) -> dict:
    new_state = dict(state)
    if turn.investigation_plan:
        new_state["investigation_plan"] = turn.investigation_plan
    if turn.action == "submit_report" and turn.report:
        new_state["investigation_report"] = {
            "incident_id": state["incident_id"],
            "tool_calls_used": state.get("tool_call_count", 0),
            **turn.report,
        }
    return new_state