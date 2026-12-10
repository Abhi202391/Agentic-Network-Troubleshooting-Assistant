# Agentic Network Troubleshooting Assistant

Three-agent LangGraph application that investigates simulated network incidents, reviews findings through a Critic feedback loop, requests human approval for corrective actions, verifies outcomes in a local JSON simulator, and produces an incident report.

## Architecture

| Agent | Role |
|-------|------|
| **Researcher** | Plans investigation, selects diagnostic tools dynamically, submits evidence-backed reports |
| **Critic** | Scores reports, enforces evidence grounding and safety (≥85/100 to approve) |
| **Summarizer** | Produces the final incident narrative and resolution status |

Supporting nodes handle tool execution, routing, human approval, simulated changes, and verification. Agents are modular LangChain Runnables (`agents/researcher.py`, `agents/critic.py`, `agents/summarizer.py`).

```mermaid
flowchart LR
  init --> researcher
  researcher -->|more tools| researcher
  researcher --> critic
  critic -->|reject| revision --> researcher
  critic -->|approve + change| human_approval
  critic -->|approve / escalate| summarizer
  human_approval -->|yes| execute_change --> verify --> summarizer
  human_approval -->|no| summarizer
```

## Prerequisites

- Python 3.11+
- OpenAI API key

## Setup

```bash
python -m venv .venv
.venv\Scripts\activate   # Windows
pip install -r requirements.txt
copy .env.example .env
# Edit .env only — put your real OPENAI_API_KEY there (never in .env.example)
```

## FastAPI (all three agents)

Start the server:

```bash
pip install -r requirements.txt
uvicorn api.main:app --host 127.0.0.1 --port 8000 --reload
```

Open **http://127.0.0.1:8000/docs** for Swagger UI.

| Method | Path | Agent |
|--------|------|--------|
| `POST` | `/agents/researcher` | Researcher (single LLM turn) |
| `POST` | `/agents/researcher/with-tools` | Researcher + simulator tools (multi-step) |
| `POST` | `/agents/critic` | Critic |
| `POST` | `/agents/summarizer` | Summarizer |
| `GET` | `/incidents` | Sample incident catalog |
| `GET` | `/health` | API + OpenAI config check |

Example (PowerShell):

```powershell
Invoke-RestMethod http://127.0.0.1:8000/health

$body = @{ incident_id = "INC-1001"; engineer_question = "What should we check first?" } | ConvertTo-Json
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/agents/researcher -ContentType "application/json" -Body $body
```

```bash
curl -s http://127.0.0.1:8000/agents/researcher/with-tools -H "Content-Type: application/json" -d "{\"incident_id\":\"INC-1001\",\"max_steps\":5,\"reset_simulator\":true}"
```

## Talk to the Researcher only (terminal)

```bash
python scripts/chat_researcher.py --interactive --with-tools
```

Single question:

```bash
python scripts/chat_researcher.py --ask "What diagnostics should run first for inter-VLAN failure?"
python scripts/chat_researcher.py --incident INC-1001 --with-tools
```

## Run

Default sample incident **INC-1001**:

```bash
python main.py --incident INC-1001
```

Non-interactive demos:

```bash
# Auto-approve proposed trunk fix after Critic approval
python main.py --auto-approve

# Demonstrate unchanged network when human rejects
python main.py --reject-approval
```

### Checkpointing

State is persisted per incident ID in `checkpoints/incidents.db` (SQLite). Resume without resetting the simulator:

```bash
python main.py --incident INC-1001 --resume
python main.py --incident INC-1001 --show-checkpoint
```

Use different `--incident` values for independent threads (add descriptions in `config.INCIDENTS`).

## Simulated network

- Data file: `data/network_state.json` (baseline; runtime copy at `data/.runtime_network_state.json`)
- Topology: **SW1** (Catalyst) + **R1** (ISR router-on-a-stick), VLANs 10 and 20
- Hidden fault (not exposed to agents): SW1 trunk `GigabitEthernet1/0/24` allows **only VLAN 10**, blocking inter-VLAN traffic to VLAN 20

## Tools

| Tool | Purpose |
|------|---------|
| `device_inventory` | List devices and reachability |
| `vlan_diagnostics` | VLAN membership on switch |
| `trunk_diagnostics` | Trunk allowed VLANs |
| `router_diagnostics` | Subinterfaces and routes |
| `connectivity_test` | Simulated ping across VLANs |
| `knowledge_retrieval` | Local KB articles |
| `change_request` | Structured corrective proposal |
| `simulated_change` | Apply **approved** change only (not callable by Researcher) |

Tool names are allowlisted and validated in `tools/registry.py`. Limits: `MAX_TOOL_CALLS_PER_INVESTIGATION`, `MAX_RESEARCH_ATTEMPTS`, `CRITIC_APPROVAL_THRESHOLD` (see `.env.example`).

## Tests

```bash
pip install pytest
pytest tests/ -q
```

## Test scenarios

| Scenario | Command | Expected |
|----------|---------|----------|
| Happy path | `python main.py --auto-approve` | Critic revision possible; trunk includes VLAN 20; ping succeeds; **RESOLVED (SIMULATED)** |
| Human rejects change | `python main.py --reject-approval` | No simulator mutation; **PENDING** |
| Checkpoint | Run incident, then `--show-checkpoint` | State includes tool results, feedback, thread ID |

## Deliverables layout

```
agents/          # Researcher, Critic, Summarizer Runnables
graph/           # LangGraph state and workflow
simulator/       # JSON network simulator
tools/           # Tool registry and safety
data/            # Network + knowledge JSON
tests/           # Simulator/tool unit tests
samples/         # Generated reports (runtime)
main.py          # CLI entrypoint
```

## Sample output

See `samples/INC-1001_execution_notes.md` for an illustrative trace shape. Final JSON reports are written to `samples/<INCIDENT>_report.json` after each run.

**Note:** This is a learning exercise. It does not connect to real network devices.