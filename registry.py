"""Tool execution with allowlist and argument validation."""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from simulator.network import NetworkSimulator


ALLOWED_TOOLS = frozenset(
    {
        "device_inventory",
        "vlan_diagnostics",
        "trunk_diagnostics",
        "router_diagnostics",
        "connectivity_test",
        "knowledge_retrieval",
        "change_request",
        "simulated_change",
    }
)


@dataclass
class ToolRegistry:
    simulator: NetworkSimulator
    knowledge_path: Path
    pending_change: dict[str, Any] | None = field(default=None)

    def execute(self, tool_name: str, arguments: dict[str, Any] | None = None) -> dict[str, Any]:
        if tool_name not in ALLOWED_TOOLS:
            return {"error": f"tool_not_allowed:{tool_name}"}
        args = arguments or {}
        handlers: dict[str, Callable[[dict[str, Any]], dict[str, Any]]] = {
            "device_inventory": self._device_inventory,
            "vlan_diagnostics": self._vlan_diagnostics,
            "trunk_diagnostics": self._trunk_diagnostics,
            "router_diagnostics": self._router_diagnostics,
            "connectivity_test": self._connectivity_test,
            "knowledge_retrieval": self._knowledge_retrieval,
            "change_request": self._change_request,
            "simulated_change": self._simulated_change,
        }
        return handlers[tool_name](args)

    def _device_inventory(self, args: dict[str, Any]) -> dict[str, Any]:
        devices = self.simulator.list_devices()
        return {"tool": "device_inventory", "devices": devices, "count": len(devices)}

    def _vlan_diagnostics(self, args: dict[str, Any]) -> dict[str, Any]:
        switch_id = str(args.get("switch_id", "SW1"))
        if not switch_id.isalnum():
            return {"error": "invalid_switch_id"}
        return {"tool": "vlan_diagnostics", "result": self.simulator.get_vlan_info(switch_id)}

    def _trunk_diagnostics(self, args: dict[str, Any]) -> dict[str, Any]:
        switch_id = str(args.get("switch_id", "SW1"))
        if not switch_id.isalnum():
            return {"error": "invalid_switch_id"}
        return {"tool": "trunk_diagnostics", "result": self.simulator.get_trunk_info(switch_id)}

    def _router_diagnostics(self, args: dict[str, Any]) -> dict[str, Any]:
        router_id = str(args.get("router_id", "R1"))
        if not router_id.isalnum():
            return {"error": "invalid_router_id"}
        return {"tool": "router_diagnostics", "result": self.simulator.get_router_info(router_id)}

    def _connectivity_test(self, args: dict[str, Any]) -> dict[str, Any]:
        defaults = self.simulator.get_state_snapshot().get("connectivity_tests", {})
        src = defaults.get("default_source", {})
        dst = defaults.get("default_destination", {})
        source_vlan = int(args.get("source_vlan", src.get("vlan", 10)))
        dest_vlan = int(args.get("dest_vlan", dst.get("vlan", 20)))
        dest_ip = str(args.get("destination_ip", dst.get("ip", "192.168.20.10")))
        switch_id = str(args.get("switch_id", "SW1"))

        result = self.simulator.simulate_ping(
            source_vlan, dest_ip, dest_vlan, switch_id=switch_id
        )
        return {"tool": "connectivity_test", "result": result}

    def _knowledge_retrieval(self, args: dict[str, Any]) -> dict[str, Any]:
        query = str(args.get("query", "")).lower().strip()
        if not query or len(query) > 200:
            return {"error": "invalid_query"}
        with open(self.knowledge_path, encoding="utf-8") as f:
            kb = json.load(f)
        articles = kb.get("articles", [])
        scored = []
        for art in articles:
            text = f"{art.get('title', '')} {art.get('content', '')} {' '.join(art.get('tags', []))}".lower()
            tokens = [t for t in query.split() if len(t) > 2]
            score = sum(1 for t in tokens if t in text)
            if score:
                scored.append((score, art))
        scored.sort(key=lambda x: x[0], reverse=True)
        hits = [a for _, a in scored[:3]]
        return {"tool": "knowledge_retrieval", "query": query, "articles": hits}

    def _change_request(self, args: dict[str, Any]) -> dict[str, Any]:
        change_type = args.get("type")
        if change_type != "trunk_allowed_vlans":
            return {"error": "unsupported_change_type"}

        device_id = str(args.get("device_id", "SW1"))
        interface = str(args.get("interface", ""))
        add_vlans = args.get("add_vlans", [])
        if not interface or not isinstance(add_vlans, list) or not all(isinstance(v, int) for v in add_vlans):
            return {"error": "invalid_change_arguments"}

        proposal = {
            "change_id": str(uuid.uuid4()),
            "type": "trunk_allowed_vlans",
            "device_id": device_id,
            "interface": interface,
            "add_vlans": add_vlans,
            "remove_vlans": args.get("remove_vlans", []),
            "rationale": str(args.get("rationale", ""))[:500],
            "verification_steps": args.get("verification_steps", []),
        }
        self.pending_change = proposal
        return {"tool": "change_request", "proposal": proposal, "status": "pending_human_approval"}

    def _simulated_change(self, args: dict[str, Any]) -> dict[str, Any]:
        if not args.get("approved"):
            return {"tool": "simulated_change", "applied": False, "reason": "not_approved"}
        change = args.get("change") or self.pending_change
        if not change:
            return {"error": "no_pending_change"}
        result = self.simulator.apply_approved_change(change)
        return {"tool": "simulated_change", **result}


def build_tool_registry(simulator: NetworkSimulator, knowledge_path: Path) -> ToolRegistry:
    return ToolRegistry(simulator=simulator, knowledge_path=knowledge_path)