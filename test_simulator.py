"""Unit tests for the JSON network simulator (no LLM)."""

from pathlib import Path

import pytest

from simulator.network import NetworkSimulator


@pytest.fixture
def sim(tmp_path: Path) -> NetworkSimulator:
    baseline = Path(__file__).resolve().parents[1] / "data" / "network_state.json"
    target = tmp_path / "network_state.json"
    target.write_text(baseline.read_text(encoding="utf-8"), encoding="utf-8")
    return NetworkSimulator(target, working_copy=True)


def test_inter_vlan_ping_fails_with_trunk_fault(sim: NetworkSimulator) -> None:
    result = sim.simulate_ping(10, "192.168.20.10", 20)
    assert result["success"] is False


def test_apply_trunk_change_restores_connectivity(sim: NetworkSimulator) -> None:
    change = {
        "change_id": "test-change-1",
        "type": "trunk_allowed_vlans",
        "device_id": "SW1",
        "interface": "GigabitEthernet1/0/24",
        "add_vlans": [20],
        "remove_vlans": [],
    }
    applied = sim.apply_approved_change(change)
    assert applied["applied"] is True
    trunk = sim.get_trunk_info()["trunks"][0]["allowed_vlans"]
    assert 10 in trunk and 20 in trunk
    ping = sim.simulate_ping(10, "192.168.20.10", 20)
    assert ping["success"] is True


def test_duplicate_change_rejected(sim: NetworkSimulator) -> None:
    change = {
        "change_id": "dup-1",
        "type": "trunk_allowed_vlans",
        "device_id": "SW1",
        "interface": "GigabitEthernet1/0/24",
        "add_vlans": [20],
    }
    assert sim.apply_approved_change(change)["applied"] is True
    assert sim.apply_approved_change(change)["applied"] is False