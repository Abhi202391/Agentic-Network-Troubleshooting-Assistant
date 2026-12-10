"""Terminal entrypoint for the Agentic Network Troubleshooting Assistant."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from langgraph.checkpoint.sqlite import SqliteSaver

import config
from graph.workflow import build_workflow
from simulator.network import NetworkSimulator
from tools.registry import build_tool_registry


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Agentic Network Troubleshooting Assistant")
    parser.add_argument("--incident", default="INC-1001", help="Incident ID (default: INC-1001)")
    parser.add_argument(
        "--resume",
        action="store_true",
        help="Resume from checkpoint for the incident thread ID without resetting simulator.",
    )
    parser.add_argument(
        "--show-checkpoint",
        action="store_true",
        help="Print latest checkpoint values for the incident thread and exit.",
    )
    parser.add_argument(
        "--auto-approve",
        action="store_true",
        help="Automatically approve proposed change (non-interactive demo).",
    )
    parser.add_argument(
        "--reject-approval",
        action="store_true",
        help="Automatically reject human approval (demo pending outcome).",
    )
    return parser.parse_args()


def _approval_handler(auto_approve: bool, reject_approval: bool):
    def handler(proposal: dict | None) -> bool:
        if reject_approval:
            print("\n[DEMO] Human approval auto-rejected.")
            return False
        if auto_approve:
            print("\n[DEMO] Human approval auto-granted.")
            return True
        from graph.workflow import _default_human_approval

        return _default_human_approval(proposal)

    return handler


def main() -> int:
    if not config.OPENAI_API_KEY:
        print("ERROR: Set OPENAI_API_KEY in .env (see .env.example).", file=sys.stderr)
        return 1

    args = parse_args()
    incident_id = args.incident
    description = config.INCIDENTS.get(incident_id)
    if not description:
        print(f"Unknown incident {incident_id}. Known: {', '.join(config.INCIDENTS)}", file=sys.stderr)
        return 1

    config.CHECKPOINT_DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    sim = NetworkSimulator(config.NETWORK_STATE_PATH)
    if not args.resume and not args.show_checkpoint:
        sim.reset_from_baseline()

    registry = build_tool_registry(sim, config.KNOWLEDGE_BASE_PATH)

    with SqliteSaver.from_conn_string(str(config.CHECKPOINT_DB_PATH)) as checkpointer:
        app = build_workflow(
            registry,
            human_approval_fn=_approval_handler(args.auto_approve, args.reject_approval),
            checkpointer=checkpointer,
        )
        thread_config = {"configurable": {"thread_id": incident_id}}

        if args.show_checkpoint:
            snap = app.get_state(thread_config)
            print(json.dumps(snap.values if snap else {}, indent=2, default=str))
            return 0

        print(f"=== Network Incident {incident_id} ===")
        print(description)
        print("=" * 40)

        initial_state = {
            "incident_id": incident_id,
            "incident_description": description,
        }
        final = app.invoke(initial_state, thread_config)

    report = final.get("final_report") or {}
    out_path = Path("samples") / f"{incident_id}_report.json"
    out_path.parent.mkdir(exist_ok=True)
    out_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"\nSaved final report to {out_path}")
    print(f"Status: {report.get('status', 'UNKNOWN')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())