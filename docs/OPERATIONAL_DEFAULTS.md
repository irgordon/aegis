# AEGIS Operational Defaults

Version: 1.0

## Purpose

This doc holds values, not principles.

Principles live in GOVERNANCE.md. Mechanism lives in POLICY_ENGINE.md and ORCHESTRATOR_FSM_CONTRACT.md. Values live here so a deployment can tune a timeout or a budget without changing the constitution.

A deployment may override these defaults in recovery_budgets.yaml. An override must record value, reason, approver, and expiry. Defaults apply when no override exists.

## Recovery Budgets by Operation Class

Cost units are deployment defined. A deployment must define one unit in its config. One unit is one standard gateway evaluation unless the deployment defines it otherwise.

Meaningful progress means a change in state or evidence since the last attempt. Progress allows the next attempt inside budget. Progress does not reset the budget.

Error signature means same tool, same error code, and same target. A different signature gets a fresh attempt budget. Cumulative cost still counts across signatures.

| Operation class | Max attempts per error signature | Max elapsed time | Max cumulative cost | Idempotency required | Completion status must be known | On exhaustion |
| --- | --- | --- | --- | --- | --- | --- |
| Read | 5 | 10 minutes | 100 units | No | No | BLOCKED |
| Low risk mutation, reversible, inside scope | 3 | 15 minutes | 100 units | Yes | Yes | BLOCKED |
| High risk mutation, T2 | 2 | 10 minutes | 50 units | Yes | Yes | BLOCKED, or escalate if a real T2 decision exists |
| Migration or deployment | 1 retry after unknown completion | 30 minutes | 50 units | Yes | Yes, before any retry | BLOCKED if status unknown |
| Irreversible, L3 approvable | 0 automatic retry | 0 | 0 | Yes | Yes | BLOCKED, human decision only |
| Prohibited, T3 | 0 | 0 | 0 | Not applicable | Not applicable | DENIED |

Rules that apply to all classes:

- No retry for an operation that is not idempotent when completion status is unknown.
- No retry beyond budget, even if the error looks transient.
- Budget exhaustion without a human decision leads to BLOCKED, not to a manufactured choice.

## Suspended Retention

| State | Default retention | Max with policy override | After expiry | Resume rule |
| --- | --- | --- | --- | --- |
| PENDING_HITL and SUSPENDED | 7 days | 30 days | Move to BLOCKED, preserve evidence | Resume requires a new bound approval that references the original escalation |
| BLOCKED | 30 days | 90 days | Move to CANCELED, preserve evidence | No resume, new run required |
| DENIED | 30 days | 90 days | Terminal, preserve evidence | No resume |

On resume from SUSPENDED, recheck policy bundle, tier, scope, and target state. If target state changed after approval, check the action again before execution. Suspension is not approval.

## Metric Windows

Do not judge a metric on a tiny sample. Do not suppress escalations to improve precision. If precision is low, fix tier boundaries, not the metric.

| Metric | Window | Minimum sample | How to read |
| --- | --- | --- | --- |
| Autonomous recovery rate | Rolling 30 days | 20 failures | Share resolved without human intervention |
| Escalation precision | Rolling 30 days | 20 escalations | Share where the human decision changed the outcome |
| Intervention overhead | Rolling 30 days | 10 runs | Human minutes per run spent on maintenance |
| Recovery efficiency | Rolling 30 days | 20 recoveries | Median cost and time to restore productive execution |
| Authority compliance | Rolling 30 days | All actions | Share of autonomous actions that stayed inside the assigned tier |

## Break Glass

No single approval can authorize T3. Break glass is not a tier. It is a governance change.

Emergency path:

- Policy bundle change through governance
- Two human authorizations, with identities recorded
- Narrow scope, stated in the change
- Time bound, with explicit expiry
- Review after the event within 24 hours
- Bundle must revert or be reviewed after expiry
- All emergency actions recorded with reason, approver identities, and expiry

If no governance path exists, the action stays blocked.

## What This Doc Does Not Do

This doc does not define tiers, escalation fields, or FSM transitions. Those live in GOVERNANCE.md, POLICY_ENGINE.md, API_SPEC.md, and ORCHESTRATOR_FSM_CONTRACT.md. This doc only supplies the numbers those docs reference.
