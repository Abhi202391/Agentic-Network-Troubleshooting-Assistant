# Illustrative execution trace — INC-1001

This documents the **expected** observable stages for the sample incident. Actual tool order may vary because the Researcher selects tools dynamically.

## Investigation (Researcher)

1. `device_inventory` — SW1 and R1 reachable  
2. `vlan_diagnostics` — VLANs 10 and 20 present on SW1  
3. `router_diagnostics` — Subinterfaces `.10` and `.20` up with correct subnets  
4. `connectivity_test` — Inter-VLAN ping **fails**  
5. `trunk_diagnostics` — Trunk allows only VLAN **10**  
6. `knowledge_retrieval` — ROS / trunk allowed VLAN guidance  

**First report (may be rejected):** Root cause hypothesis without full trunk evidence.

## Critic

- **Attempt 1:** Score &lt; 85 — missing explicit trunk allowed VLAN evidence → reject  
- **Attempt 2:** Score ≥ 85 — approve; `change_request` to add VLAN 20 to `GigabitEthernet1/0/24`

## Human approval

- Operator reviews exact proposal JSON.  
- **Approve:** `simulated_change` updates allowed VLANs to `[10, 20]`.  
- **Reject:** Simulator baseline unchanged.

## Verification

- `trunk_diagnostics` — allowed VLANs 10 and 20  
- `connectivity_test` — ping **success** (if change applied)

## Summarizer

- Status: `RESOLVED (SIMULATED)` only when post-change ping succeeds  
- Otherwise: `PENDING` (human rejected) or `ESCALATED` (max research attempts)