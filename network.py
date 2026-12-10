"""JSON-backed network state simulator with connectivity and change application."""

from __future__ import annotations

import copy
import json
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


class NetworkSimulator:
    """Loads mutable network state from JSON and simulates diagnostics."""

    def __init__(self, state_path: Path, *, working_copy: bool = True) -> None:
        self.state_path = Path(state_path)
        if working_copy:
            self._runtime_path = self.state_path.parent / f".runtime_{self.state_path.name}"
            if not self._runtime_path.exists():
                shutil.copy(self.state_path, self._runtime_path)
        else:
            self._runtime_path = self.state_path
        self._state = self._load()

    def _load(self) -> dict[str, Any]:
        with open(self._runtime_path, encoding="utf-8") as f:
            return json.load(f)

    def save(self) -> None:
        with open(self._runtime_path, "w", encoding="utf-8") as f:
            json.dump(self._state, f, indent=2)

    def reset_from_baseline(self) -> None:
        shutil.copy(self.state_path, self._runtime_path)
        self._state = self._load()

    def get_state_snapshot(self) -> dict[str, Any]:
        return copy.deepcopy(self._state)

    def list_devices(self) -> list[dict[str, Any]]:
        return copy.deepcopy(self._state.get("devices", []))

    def get_vlan_info(self, switch_id: str = "SW1") -> dict[str, Any]:
        sw = self._state.get("switches", {}).get(switch_id)
        if not sw:
            return {"error": f"Switch {switch_id} not found"}
        return {
            "switch_id": switch_id,
            "vlans_configured": copy.deepcopy(self._state.get("vlans", [])),
            "vlan_membership": copy.deepcopy(sw.get("vlan_membership", {})),
        }

    def get_trunk_info(self, switch_id: str = "SW1") -> dict[str, Any]:
        sw = self._state.get("switches", {}).get(switch_id)
        if not sw:
            return {"error": f"Switch {switch_id} not found"}
        return {
            "switch_id": switch_id,
            "trunks": copy.deepcopy(sw.get("trunks", [])),
        }

    def get_router_info(self, router_id: str = "R1") -> dict[str, Any]:
        router = self._state.get("routers", {}).get(router_id)
        if not router:
            return {"error": f"Router {router_id} not found"}
        return {
            "router_id": router_id,
            "interfaces": copy.deepcopy(router.get("interfaces", [])),
            "subinterfaces": copy.deepcopy(router.get("subinterfaces", [])),
            "routing_table": copy.deepcopy(router.get("routing_table", [])),
        }

    def simulate_ping(
        self,
        source_vlan: int,
        dest_ip: str,
        dest_vlan: int,
        *,
        switch_id: str = "SW1",
    ) -> dict[str, Any]:
        if source_vlan == dest_vlan:
            success = self._vlan_has_hosts(switch_id, source_vlan)
            return self._ping_result(True, success, "intra-vlan", source_vlan, dest_ip, dest_vlan)

        path_ok = self._inter_vlan_path_ok(switch_id, source_vlan, dest_vlan)
        return self._ping_result(path_ok, path_ok, "inter-vlan", source_vlan, dest_ip, dest_vlan)

    def _ping_result(
        self,
        attempted: bool,
        success: bool,
        test_type: str,
        source_vlan: int,
        dest_ip: str,
        dest_vlan: int,
    ) -> dict[str, Any]:
        return {
            "test_type": test_type,
            "source_vlan": source_vlan,
            "destination_ip": dest_ip,
            "destination_vlan": dest_vlan,
            "success": success,
            "packet_loss_percent": 0 if success else 100,
            "rtt_ms": 1.2 if success else None,
            "detail": (
                "Simulated ICMP echo reply"
                if success
                else "Simulated failure: no L2/L3 path for tagged VLAN traffic on trunk"
            ),
        }

    def _vlan_has_hosts(self, switch_id: str, vlan_id: int) -> bool:
        sw = self._state.get("switches", {}).get(switch_id, {})
        members = sw.get("vlan_membership", {})
        return str(vlan_id) in members and len(members[str(vlan_id)]) > 0

    def _inter_vlan_path_ok(self, switch_id: str, src_vlan: int, dst_vlan: int) -> bool:
        router = self._state.get("routers", {}).get("R1", {})
        subifs = {s["encapsulation_dot1q"] for s in router.get("subinterfaces", []) if s.get("status") == "up"}
        if src_vlan not in subifs or dst_vlan not in subifs:
            return False
        for trunk in self._state.get("switches", {}).get(switch_id, {}).get("trunks", []):
            if trunk.get("status") != "up":
                return False
            allowed = set(trunk.get("allowed_vlans", []))
            if src_vlan not in allowed or dst_vlan not in allowed:
                return False
        return True

    def apply_approved_change(self, change: dict[str, Any]) -> dict[str, Any]:
        """Apply exactly one supported change type; idempotent checks via change_id."""
        change_id = change.get("change_id")
        history = self._state.setdefault("applied_changes", [])
        if change_id and any(c.get("change_id") == change_id for c in history):
            return {"applied": False, "reason": "duplicate_change_id", "change_id": change_id}

        change_type = change.get("type")
        if change_type == "trunk_allowed_vlans":
            return self._apply_trunk_allowed_vlans(change)
        return {"applied": False, "reason": f"unsupported_change_type:{change_type}"}

    def _apply_trunk_allowed_vlans(self, change: dict[str, Any]) -> dict[str, Any]:
        switch_id = change.get("device_id", "SW1")
        interface = change.get("interface")
        add_vlans = change.get("add_vlans", [])
        remove_vlans = change.get("remove_vlans", [])

        if not interface or not isinstance(add_vlans, list):
            return {"applied": False, "reason": "invalid_arguments"}

        sw = self._state.get("switches", {}).get(switch_id)
        if not sw:
            return {"applied": False, "reason": f"switch_not_found:{switch_id}"}

        trunk = next((t for t in sw.get("trunks", []) if t["interface"] == interface), None)
        if not trunk:
            return {"applied": False, "reason": f"trunk_not_found:{interface}"}

        before = sorted(trunk.get("allowed_vlans", []))
        allowed = set(before)
        for vid in remove_vlans:
            allowed.discard(int(vid))
        for vid in add_vlans:
            allowed.add(int(vid))
        after = sorted(allowed)
        trunk["allowed_vlans"] = after

        record = {
            "change_id": change.get("change_id"),
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "type": "trunk_allowed_vlans",
            "device_id": switch_id,
            "interface": interface,
            "before": before,
            "after": after,
        }
        self._state.setdefault("action_history", []).append(record)
        self._state.setdefault("applied_changes", []).append(record)
        self.save()
        return {"applied": True, "record": record}