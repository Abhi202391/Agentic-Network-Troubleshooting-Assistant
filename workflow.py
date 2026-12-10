"""LangGraph orchestration: investigation, critic loop, approval, verification, report."""

from __future__ import annotations

import json
from typing import Any, Literal

from langchain_core.messages import AIMessage, HumanMessage
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, StateGraph

import config
from agents.critic import build_critic_runnable
from agents.researcher import build_researcher_runnable
from agents.summarizer import build_summarizer_runnable
from graph.state import IncidentState
from tools.registry import ALLOWED_TOOLS, ToolRegistry


def _print_observation(label: str, payload: dict[str, Any]) -> None:
    print(f"\n[{label}]\n{json.dumps(payload, indent=2)[:4000]}\n")


def build_workflow(
    tool_registry: ToolRegistry,
    *,
    human_approval_fn=None,
    checkpointer: SqliteSaver | None = None,
):
    researcher = build_researcher_runnable()
    critic = build_critic_runnable()
    summarizer = build_summarizer_runnable()
    approve = human_approval_fn or _default_human_approval

    def init_incident(state: IncidentState) -> dict[str, Any]:
        return {
            "tool_results": [],
            "tool_call_count": 0,
            "research_attempt": 1,
            "verification_results": [],
            "phase": "initialized",
            "messages": [HumanMessage(content=f"Investigate {state['incident_id']}")],
        }

    def researcher_node(state: IncidentState) -> dict[str, Any]:
        turn = researcher.invoke(state)
        updates: dict[str, Any] = {"phase": "researching"}
        if turn.investigation_plan:
            updates["investigation_plan"] = turn.investigation_plan

        if turn.action == "call_tool" and turn.tool_call:
            tc = turn.tool_call
            tool_name = tc.tool_name
            if tool_name not in ALLOWED_TOOLS or tool_name == "simulated_change":
                obs = {"error": "researcher_cannot_invoke_simulated_change"}
                _print_observation("TOOL ERROR", obs)
                return {
                    **updates,
                    "tool_results": [obs],
                    "messages": [AIMessage(content=f"Invalid tool selection: {tool_name}")],
                }
            count = state.get("tool_call_count", 0) + 1
            if count > config.MAX_TOOL_CALLS_PER_INVESTIGATION:
                return {
                    **updates,
                    "phase": "tool_budget_exhausted",
                    "messages": [AIMessage(content="Tool budget exhausted; submit report on next guidance.")],
                }
            result = tool_registry.execute(tool_name, tc.arguments)
            _print_observation(f"TOOL {tool_name}", result)
            msg = AIMessage(content=f"Executed {tool_name}: {tc.rationale}")
            out: dict[str, Any] = {
                **updates,
                "tool_results": [result],
                "tool_call_count": count,
                "messages": [msg],
            }
            if tool_name == "change_request" and "proposal" in result:
                out["proposed_change"] = result["proposal"]
            return out

        if turn.action == "submit_report" and turn.report:
            report = {
                "incident_id": state["incident_id"],
                "tool_calls_used": state.get("tool_call_count", 0),
                **turn.report,
            }
            _print_observation("INVESTIGATION REPORT", report)
            return {
                **updates,
                "investigation_report": report,
                "phase": "awaiting_critic",
                "messages": [AIMessage(content="Submitted investigation report for critic review.")],
            }

        return {
            **updates,
            "messages": [AIMessage(content="Researcher returned no actionable step.")],
        }

    def route_after_researcher(state: IncidentState) -> Literal["researcher", "critic"]:
        if state.get("investigation_report"):
            return "critic"
        if state.get("tool_call_count", 0) >= config.MAX_TOOL_CALLS_PER_INVESTIGATION:
            return "critic"
        return "researcher"

    def critic_node(state: IncidentState) -> dict[str, Any]:
        if not state.get("investigation_report"):
            feedback = {
                "score": 0,
                "approved": False,
                "missing_evidence": ["No investigation report submitted"],
                "critical_issues": ["empty_report"],
                "comments": "Researcher must submit a report.",
            }
            return {"critic_feedback": feedback, "phase": "critic_rejected"}

        review = critic.invoke(state)
        approved = review.approved and review.score >= config.CRITIC_APPROVAL_THRESHOLD and not review.critical_issues
        feedback = {
            "score": review.score,
            "approved": approved,
            "missing_evidence": list(review.missing_evidence),
            "critical_issues": list(review.critical_issues),
            "comments": review.comments,
        }
        feedback = _apply_evidence_gate(state, feedback)
        approved = (
            feedback["approved"]
            and feedback["score"] >= config.CRITIC_APPROVAL_THRESHOLD
            and not feedback["critical_issues"]
        )
        feedback["approved"] = approved
        _print_observation("CRITIC REVIEW", feedback)
        phase = "critic_approved" if approved else "critic_rejected"
        return {"critic_feedback": feedback, "phase": phase}

    def route_after_critic(state: IncidentState) -> Literal["researcher", "human_approval", "summarizer"]:
        fb = state.get("critic_feedback") or {}
        if fb.get("approved"):
            if state.get("proposed_change"):
                return "human_approval"
            return "summarizer"
        attempt = state.get("research_attempt", 1)
        if attempt >= config.MAX_RESEARCH_ATTEMPTS:
            return "summarizer"
        return "researcher"

    def revision_increment(state: IncidentState) -> dict[str, Any]:
        attempt = state.get("research_attempt", 1) + 1
        return {
            "research_attempt": attempt,
            "investigation_report": None,
            "phase": "research_revision",
            "messages": [
                AIMessage(
                    content=f"Critic rejected report. Revision attempt {attempt}/{config.MAX_RESEARCH_ATTEMPTS}."
                )
            ],
        }

    def human_approval_node(state: IncidentState) -> dict[str, Any]:
        proposal = state.get("proposed_change")
        approved = approve(proposal)
        _print_observation("HUMAN APPROVAL", {"approved": approved, "proposal": proposal})
        return {
            "human_approved": approved,
            "phase": "human_approved" if approved else "human_rejected",
            "messages": [HumanMessage(content=f"Human approval decision: {approved}")],
        }

    def route_after_human(state: IncidentState) -> Literal["execute_change", "summarizer"]:
        if state.get("human_approved"):
            return "execute_change"
        return "summarizer"

    def execute_change_node(state: IncidentState) -> dict[str, Any]:
        proposal = state.get("proposed_change")
        if not proposal:
            return {"change_execution_result": {"applied": False, "reason": "no_proposal"}}
        result = tool_registry.execute(
            "simulated_change", {"approved": True, "change": proposal}
        )
        _print_observation("SIMULATED CHANGE", result)
        return {"change_execution_result": result, "phase": "change_executed"}

    def verify_node(state: IncidentState) -> dict[str, Any]:
        trunk = tool_registry.execute("trunk_diagnostics", {"switch_id": "SW1"})
        ping = tool_registry.execute("connectivity_test", {})
        results = [trunk, ping]
        _print_observation("VERIFICATION", {"trunk": trunk, "connectivity": ping})
        return {"verification_results": results, "phase": "verified"}

    def summarizer_node(state: IncidentState) -> dict[str, Any]:
        fb = state.get("critic_feedback") or {}
        if not fb.get("approved") and state.get("research_attempt", 1) >= config.MAX_RESEARCH_ATTEMPTS:
            state = {**state, "escalation_reason": "Maximum research attempts after critic rejection"}
        out = summarizer.invoke(state)
        ping_ok = _verification_ping_success(state.get("verification_results") or [])
        if out.status == "RESOLVED (SIMULATED)" and not ping_ok:
            out = out.model_copy(update={"status": "PENDING"})
        final = {
            "incident_id": state["incident_id"],
            "status": out.status,
            "narrative": out.narrative,
            "sections": out.sections,
        }
        _print_observation("FINAL REPORT", final)
        return {"final_report": final, "phase": "complete"}

    graph = StateGraph(IncidentState)
    graph.add_node("init", init_incident)
    graph.add_node("researcher", researcher_node)
    graph.add_node("critic", critic_node)
    graph.add_node("revision", revision_increment)
    graph.add_node("human_approval", human_approval_node)
    graph.add_node("execute_change", execute_change_node)
    graph.add_node("verify", verify_node)
    graph.add_node("summarizer", summarizer_node)

    graph.set_entry_point("init")
    graph.add_edge("init", "researcher")
    graph.add_conditional_edges("researcher", route_after_researcher, {"researcher": "researcher", "critic": "critic"})
    graph.add_conditional_edges(
        "critic",
        route_after_critic,
        {"researcher": "revision", "human_approval": "human_approval", "summarizer": "summarizer"},
    )
    graph.add_edge("revision", "researcher")
    graph.add_conditional_edges(
        "human_approval", route_after_human, {"execute_change": "execute_change", "summarizer": "summarizer"}
    )
    graph.add_edge("execute_change", "verify")
    graph.add_edge("verify", "summarizer")
    graph.add_edge("summarizer", END)

    return graph.compile(checkpointer=checkpointer)


def _apply_evidence_gate(state: IncidentState, feedback: dict[str, Any]) -> dict[str, Any]:
    """Enforce minimum diagnostic evidence before Critic approval (non-diagnostic gate)."""
    tools = {tr.get("tool") for tr in state.get("tool_results") or [] if tr.get("tool")}
    required = ("connectivity_test", "trunk_diagnostics", "router_diagnostics", "vlan_diagnostics")
    missing = [name for name in required if name not in tools]
    if missing:
        feedback["approved"] = False
        feedback["score"] = min(int(feedback.get("score", 0)), 75)
        for name in missing:
            item = f"Required diagnostic not executed: {name}"
            if item not in feedback["missing_evidence"]:
                feedback["missing_evidence"].append(item)
    return feedback


def _verification_ping_success(results: list[dict[str, Any]]) -> bool:
    for item in results:
        if item.get("tool") == "connectivity_test":
            return bool(item.get("result", {}).get("success"))
    return False


def _default_human_approval(proposal: dict[str, Any] | None) -> bool:
    if not proposal:
        return False
    print("\n--- HUMAN APPROVAL REQUIRED ---")
    print(json.dumps(proposal, indent=2))
    while True:
        ans = input("Approve this exact change? [y/N]: ").strip().lower()
        if ans in ("y", "yes"):
            return True
        if ans in ("n", "no", ""):
            return False
        print("Please enter y or n.")