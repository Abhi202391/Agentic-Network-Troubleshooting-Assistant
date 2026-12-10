from pathlib import Path

from simulator.network import NetworkSimulator
from tools.registry import ALLOWED_TOOLS, build_tool_registry


def test_tool_allowlist_blocks_unknown(tmp_path: Path) -> None:
    baseline = Path(__file__).resolve().parents[1] / "data" / "network_state.json"
    target = tmp_path / "network_state.json"
    target.write_text(baseline.read_text(encoding="utf-8"), encoding="utf-8")
    sim = NetworkSimulator(target)
    reg = build_tool_registry(sim, Path(__file__).resolve().parents[1] / "data" / "knowledge_base.json")
    assert "evil_tool" not in ALLOWED_TOOLS
    out = reg.execute("evil_tool", {})
    assert "error" in out


def test_simulated_change_requires_approval(tmp_path: Path) -> None:
    baseline = Path(__file__).resolve().parents[1] / "data" / "network_state.json"
    target = tmp_path / "network_state.json"
    target.write_text(baseline.read_text(encoding="utf-8"), encoding="utf-8")
    sim = NetworkSimulator(target)
    kb = Path(__file__).resolve().parents[1] / "data" / "knowledge_base.json"
    reg = build_tool_registry(sim, kb)
    reg.execute(
        "change_request",
        {
            "type": "trunk_allowed_vlans",
            "device_id": "SW1",
            "interface": "GigabitEthernet1/0/24",
            "add_vlans": [20],
            "rationale": "test",
        },
    )
    denied = reg.execute("simulated_change", {"approved": False})
    assert denied.get("applied") is False
    allowed = reg.execute("simulated_change", {"approved": True})
    assert allowed.get("applied") is True