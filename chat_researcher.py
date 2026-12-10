"""
Talk to the Researcher agent in the terminal.

Examples:
  python scripts/chat_researcher.py --interactive --with-tools
  python scripts/chat_researcher.py --ask "What should we check first for INC-1001?"
  python scripts/chat_researcher.py --incident INC-1001 --with-tools
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import config
from agents.researcher import build_researcher_runnable
from simulator.network import NetworkSimulator
from tools.registry import ALLOWED_TOOLS, build_tool_registry


def make_state(
    incident_id: str,
    description: str,
    *,
    tool_results: list | None = None,
    tool_call_count: int = 0,
    investigation_plan: str = "",
) -> dict:
    return {
        "incident_id": incident_id,
        "incident_description": description,
        "research_attempt": 1,
        "tool_call_count": tool_call_count,
        "investigation_plan": investigation_plan,
        "critic_feedback": None,
        "tool_results": tool_results or [],
    }


def print_turn(turn) -> None:
    print("\n--- Researcher response ---")
    print(turn.model_dump_json(indent=2))
    print("-----------------------------\n")


def run_turn(
    researcher,
    registry,
    state: dict,
    *,
    with_tools: bool,
    auto_run_tools: bool,
) -> dict:
    turn = researcher.invoke(state)
    print_turn(turn)

    if turn.investigation_plan:
        state["investigation_plan"] = turn.investigation_plan

    if turn.action == "submit_report" and turn.report:
        state["last_report"] = turn.report
        return state

    if turn.action == "call_tool" and turn.tool_call and with_tools and auto_run_tools:
        name = turn.tool_call.tool_name
        if name == "change_request" or name not in ALLOWED_TOOLS:
            print(f"(Tool '{name}' not auto-run here; use full workflow for changes.)\n")
            return state
        state["tool_call_count"] = state.get("tool_call_count", 0) + 1
        result = registry.execute(name, turn.tool_call.arguments)
        state.setdefault("tool_results", []).append(result)
        print("--- Tool output ---")
        print(json.dumps(result, indent=2)[:6000])
        print("-------------------\n")

    return state


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Chat with the Researcher agent")
    p.add_argument("--interactive", "-i", action="store_true", help="Multi-turn REPL")
    p.add_argument("--ask", type=str, help="Single question (incident description context)")
    p.add_argument("--incident", default="INC-1001", help="Incident ID (default INC-1001)")
    p.add_argument(
        "--with-tools",
        action="store_true",
        help="Connect simulator; auto-run tools the Researcher requests each turn",
    )
    p.add_argument(
        "--no-auto-tools",
        action="store_true",
        help="With --with-tools, only show tool requests without executing them",
    )
    return p.parse_args()


def default_description(incident_id: str, ask: str | None) -> str:
    if ask:
        base = config.INCIDENTS.get(incident_id, "")
        if base:
            return f"{base}\n\nEngineer question: {ask}"
        return ask
    return config.INCIDENTS.get(incident_id, "General network troubleshooting session.")


def main() -> int:
    if not config.OPENAI_API_KEY:
        print("Set OPENAI_API_KEY in .env first.", file=sys.stderr)
        return 1

    args = parse_args()
    registry = None
    if args.with_tools:
        sim = NetworkSimulator(config.NETWORK_STATE_PATH)
        sim.reset_from_baseline()
        registry = build_tool_registry(sim, config.KNOWLEDGE_BASE_PATH)

    researcher = build_researcher_runnable()
    auto_tools = args.with_tools and not args.no_auto_tools

    if args.interactive:
        print("Researcher interactive mode. Type your question and press Enter.")
        print("Commands: quit | exit | run (invoke researcher on current state)")
        state = make_state(args.incident, default_description(args.incident, None))
        if args.with_tools:
            print("Simulator connected — tools will run when Researcher requests them.\n")
        else:
            print("Tip: add --with-tools so the Researcher can run diagnostics.\n")

        while True:
            try:
                line = input("You> ").strip()
            except (EOFError, KeyboardInterrupt):
                print("\nBye.")
                break
            if not line:
                continue
            if line.lower() in ("quit", "exit"):
                break
            if line.lower() == "run":
                if registry:
                    state = run_turn(researcher, registry, state, with_tools=True, auto_run_tools=auto_tools)
                else:
                    turn = researcher.invoke(state)
                    print_turn(turn)
                continue

            prefix = config.INCIDENTS.get(args.incident, "")
            state["incident_description"] = (
                f"{prefix}\n\nEngineer question: {line}" if prefix else line
            )
            if registry:
                state = run_turn(researcher, registry, state, with_tools=True, auto_run_tools=auto_tools)
            else:
                turn = researcher.invoke(state)
                print_turn(turn)
                if turn.investigation_plan:
                    state["investigation_plan"] = turn.investigation_plan
        return 0

    description = default_description(args.incident, args.ask)
    if not args.ask and args.incident not in config.INCIDENTS:
        print(f"Unknown incident {args.incident}. Use --ask or add to config.INCIDENTS.", file=sys.stderr)
        return 1

    state = make_state(args.incident, description)
    if registry:
        # One researcher turn; if it asks for a tool, run it once and call researcher again
        state = run_turn(researcher, registry, state, with_tools=True, auto_run_tools=auto_tools)
        if args.with_tools and auto_tools and state.get("tool_results"):
            state = run_turn(researcher, registry, state, with_tools=True, auto_run_tools=auto_tools)
    else:
        turn = researcher.invoke(state)
        print_turn(turn)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())