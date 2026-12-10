"""Application configuration loaded from environment."""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

BASE_DIR = Path(__file__).resolve().parent

OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "")
OPENAI_MODEL = os.getenv("OPENAI_MODEL", "gpt-4o-mini")
CRITIC_APPROVAL_THRESHOLD = int(os.getenv("CRITIC_APPROVAL_THRESHOLD", "85"))
MAX_RESEARCH_ATTEMPTS = int(os.getenv("MAX_RESEARCH_ATTEMPTS", "3"))
MAX_TOOL_CALLS_PER_INVESTIGATION = int(os.getenv("MAX_TOOL_CALLS_PER_INVESTIGATION", "20"))

NETWORK_STATE_PATH = Path(os.getenv("NETWORK_STATE_PATH", str(BASE_DIR / "data" / "network_state.json")))
KNOWLEDGE_BASE_PATH = Path(os.getenv("KNOWLEDGE_BASE_PATH", str(BASE_DIR / "data" / "knowledge_base.json")))
CHECKPOINT_DB_PATH = Path(os.getenv("CHECKPOINT_DB_PATH", str(BASE_DIR / "checkpoints" / "incidents.db")))

INCIDENTS: dict[str, str] = {
    "INC-1001": (
        "Employees in VLAN 10 cannot access application servers in VLAN 20. "
        "Devices within each VLAN can communicate. The network consists of a Cisco Catalyst "
        "switch and an ISR router using router-on-a-stick inter-VLAN routing."
    ),
}