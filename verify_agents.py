"""Test each LLM agent in isolation: python scripts/verify_agents.py --agent researcher --scenario fresh"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import config
from agents.critic import build_critic_runnable
from agents.researcher import build_researcher_runnable
from agents.summarizer import build_summarizer_runnable

INCIDENT_ID = "INC-1001"


def incident_description(scenario: str) -> str:
    prompts: dict[str, str] = {
        "fresh": config.INCIDENTS[INCIDENT_ID],
        "revision": (
            config.INCIDENTS[INCIDENT_ID]
            + " Critic noted missing router and VLAN membership evidence."
        ),
        "resolved_story": config.INCIDENTS[INCIDENT_ID],
    }
    return prompts.get(scenario, config.INCIDENTS[INCIDENT_ID])


def researcher_state(scenario: str) -> dict[str, Any]:
    if scenario == "fresh":
        return {
            "incident_id": INCIDENT_ID,
            "incident_description": incident_description(scenario),
            "research_attempt": 1,
            "tool_call_count": 0,
            "investigation_plan": "",
            "critic_feedback": None,
            "tool_results": [],
        }
    if scenario == "partial_evidence":
        return {
            "incident_id": INCIDENT_ID,
            "incident_description": incident_description("fresh"),
            "research_attempt": 1,
            "tool_call_count": 2,
            "investigation_plan": "Check devices then connectivity.",
            "critic_feedback": None,
            "tool_results": [
                {"tool": "device_inventory", "devices": [{"id": "SW1"}, {"id": "R1"}]},
                {"tool": "connectivity_test", "result": {"success": False, "test_type": "inter-vlan"}},
            ],
        }
    if scenario == "after_critic_reject":
        return {
            "incident_id": INCIDENT_ID,
            "incident_description": incident_description("revision"),
            "research_attempt": 2,
            "tool_call_count": 4,
            "investigation_plan": "Collect trunk and router proof before resubmitting.",
            "critic_feedback": {
                "score": 62,
                "approved": False,
                "missing_evidence": ["trunk_diagnostics", "router_diagnostics"],
                "critical_issues": [],
                "comments": "Root cause stated without trunk allowed VLAN proof.",
            },
            "tool_results": [
                {"tool": "vlan_diagnostics", "result": {"vlan_membership": {"10": [], "20": []}}},
                {"tool": "connectivity_test", "result": {"success": False}},
            ],
        }
    # full_evidence — expect submit_report
    return {
        "incident_id": INCIDENT_ID,
        "incident_description": incident_description("fresh"),
        "research_attempt": 2,
        "tool_call_count": 6,
        "investigation_plan": "Complete L2/L3 evidence then propose fix.",
        "critic_feedback": None,
        "tool_results": [
            {"tool": "vlan_diagnostics", "result": {"vlans_configured": [10, 20]}},
            {"tool": "trunk_diagnostics", "result": {"trunks": [{"allowed_vlans": [10], "interface": "Gi1/0/24"}]}},
            {"tool": "router_diagnostics", "result": {"subinterfaces": [{"encapsulation_dot1q": 10}, {"encapsulation_dot1q": 20}]}},
            {"tool": "connectivity_test", "result": {"success": False, "test_type": "inter-vlan"}},
        ],
    }


def critic_state(scenario: str) -> dict[str, Any]:
    base = {
        "incident_id": INCIDENT_ID,
        "tool_results": [],
        "investigation_report": {},
    }
    if scenario == "thin_report":
        base["tool_results"] = [{"tool": "connectivity_test", "result": {"success": False}}]
        base["investigation_report"] = {
            "summary": "Probably routing is broken.",
            "evidence": ["ping failed"],
            "probable_root_cause": "Unknown routing issue",
            "proposed_corrective_action": None,
            "verification_plan": ["ping again"],
        }
        return base
    if scenario == "unsafe_change":
        base["tool_results"] = [{"tool": "device_inventory", "count": 2}]
        base["investigation_report"] = {
            "summary": "Fix trunk without diagnostics.",
            "evidence": ["guess"],
            "probable_root_cause": "Trunk issue",
            "proposed_corrective_action": {"type": "trunk_allowed_vlans", "add_vlans": [20]},
            "verification_plan": [],
        }
        return base
    # solid_report — expect high score / approval tendency
    base["tool_results"] = [
        {"tool": "vlan_diagnostics", "result": {"vlans": [10, 20]}},
        {"tool": "trunk_diagnostics", "result": {"trunks": [{"allowed_vlans": [10]}]}},
        {"tool": "router_diagnostics", "result": {"subinterfaces": [10, 20]}},
        {"tool": "connectivity_test", "result": {"success": False}},
    ]
    base["investigation_report"] = {
        "summary": "Inter-VLAN failure due to incomplete trunk allowed VLANs on SW1.",
        "evidence": [
            "trunk_diagnostics: Gi1/0/24 allows only VLAN 10",
            "router_diagnostics: subinterfaces for VLAN 10 and 20 are up",
            "connectivity_test: inter-VLAN ping failed",
        ],
        "probable_root_cause": "VLAN 20 not permitted on SW1 trunk to R1",
        "proposed_corrective_action": {
            "type": "trunk_allowed_vlans",
            "device_id": "SW1",
            "interface": "GigabitEthernet1/0/24",
            "add_vlans": [20],
        },
        "verification_plan": ["trunk_diagnostics", "connectivity_test"],
    }
    return base


def summarizer_state(scenario: str) -> dict[str, Any]:
    report = critic_state("solid_report")["investigation_report"]
    if scenario == "resolved":
        return {
            "incident_id": INCIDENT_ID,
            "incident_description": incident_description("resolved_story"),
            "investigation_report": report,
            "critic_feedback": {"score": 92, "approved": True, "critical_issues": []},
            "human_approved": True,
            "change_execution_result": {"applied": True, "record": {"after": [10, 20]}},
            "verification_results": [{"tool": "connectivity_test", "result": {"success": True}}],
            "escalation_reason": None,
        }
    if scenario == "pending_human":
        return {
            "incident_id": INCIDENT_ID,
            "incident_description": incident_description("resolved_story"),
            "investigation_report": report,
            "critic_feedback": {"score": 88, "approved": True},
            "human_approved": False,
            "change_execution_result": None,
            "verification_results": [],
            "escalation_reason": None,
        }
    # escalated
    return {
        "incident_id": INCIDENT_ID,
        "incident_description": incident_description("resolved_story"),
        "investigation_report": report,
        "critic_feedback": {"score": 70, "approved": False},
        "human_approved": None,
        "change_execution_result": None,
        "verification_results": [],
        "escalation_reason": "Maximum research attempts after critic rejection",
    }


def run_researcher(scenario: str) -> None:
    state = researcher_state(scenario)
    print(f"--- RESEARCHER scenario={scenario} ---")
    print("Input incident (prompt to model):")
    print(state["incident_description"][:500])
    out = build_researcher_runnable().invoke(state)
    print(out.model_dump_json(indent=2))


def run_critic(scenario: str) -> None:
    state = critic_state(scenario)
    print(f"--- CRITIC scenario={scenario} ---")
    out = build_critic_runnable().invoke(state)
    print(out.model_dump_json(indent=2))


def run_summarizer(scenario: str) -> None:
    state = summarizer_state(scenario)
    print(f"--- SUMMARIZER scenario={scenario} ---")
    out = build_summarizer_runnable().invoke(state)
    print(out.model_dump_json(indent=2))


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Test Researcher, Critic, or Summarizer alone")
    p.add_argument(
        "--agent",
        choices=("researcher", "critic", "summarizer", "all"),
        default="all",
        help="Which agent to invoke",
    )
    p.add_argument(
        "--scenario",
        default="default",
        help="Named test case (varies by agent; use --list-scenarios)",
    )
    p.add_argument("--list-scenarios", action="store_true", help="Show scenario names and exit")
    return p.parse_args()


def list_scenarios() -> None:
    print(
        json.dumps(
            {
                "researcher": ["fresh", "partial_evidence", "after_critic_reject", "full_evidence"],
                "critic": ["thin_report", "unsafe_change", "solid_report"],
                "summarizer": ["resolved", "pending_human", "escalated"],
            },
            indent=2,
        )
    )


def main() -> int:
    if not config.OPENAI_API_KEY:
        print("Set OPENAI_API_KEY in .env first.", file=sys.stderr)
        return 1

    args = parse_args()
    if args.list_scenarios:
        list_scenarios()
        return 0

    scenario = args.scenario if args.scenario != "default" else ""
    if args.agent in ("researcher", "all"):
        run_researcher(scenario or "fresh")
    if args.agent in ("critic", "all"):
        run_critic(scenario or "solid_report")
    if args.agent in ("summarizer", "all"):
        run_summarizer(scenario or "resolved")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())