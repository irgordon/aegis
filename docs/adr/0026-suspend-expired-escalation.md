# ADR-0026: Suspend an expired pending escalation

## Status

Accepted for v0.16.0 after the verified post-sync full suite passed all 294 tests. [Release verification](../../CHANGELOG.md#0160---2026-12-09)

## Context

The orchestrator must preserve the pending run when a T2 escalation expires. ADR-0025 determines expiry from the deadline, a trusted observation of gateway receipt, and the evaluation instant. The FSM already permits `PENDING_HITL → SUSPENDED`. A late timeout handler can race an approval receipt while the state still reads `PENDING_HITL`. [Orchestrator contract](../ORCHESTRATOR_FSM_CONTRACT.md#transition-pending-to-suspended) · [Expiry determination](0025-escalation-expiry-determination.md)

## Decision

1. Read an authoritative checkpoint projection from the caller’s durable store. Match the requested run and escalation, T2 tier, and recorded default `suspend and preserve state`. Recognize an already suspended matching escalation on this read. Otherwise require `PENDING_HITL`.
2. Require a trusted receipt observation for that run, escalation, and revision. The observation carries its evaluation time. A null receipt timestamp inside it asserts confirmed absence as of that instant. An absent observation means the source is unavailable. Only a qualifying approval for the escalation can supply a receipt. Use the checkpoint’s exact deadline with `is_escalation_expired()`. If expiry is false, report the observed pending state without writing.
3. For confirmed expiry, call the existing FSM transition and request a conditional state-only update. Atomically match run, escalation, revision, and expected pending state. Advance the revision on commit and preserve the entire remaining payload, including exact replay parameters, execution identity, pinned policy, approvals, recovery state, evidence references, deadline spelling, and extension fields. The helper receives only a projection and never submits a replacement checkpoint.
4. The store and receipt source must share a non-reused revision or an equivalent atomic guard. Every change relevant to the decision, including arrival of a qualifying approval, invalidates the earlier revision before the timeout writer can commit against stale facts. If that coordination or a state-only update cannot be guaranteed, the adapter must decline without writing.
5. Return one of three outcomes. `SUSPENDED` requires a confirmed durable commit or an authoritative read of the same suspended escalation. `PENDING` requires an authoritative pending checkpoint and a matching, unexpired observation. `DECLINED` covers missing or mismatched inputs, invalid times, unavailable storage, and an unconfirmed update. After an unsuccessful or ambiguous write, read once for confirmation. A matching suspended checkpoint confirms the outcome; any other result is declined. The helper never retries the write.

## Consequences

Repeated delivery after suspension performs no self-transition or additional write. The caller supplies the durable adapter and trusted observations. This increment adds no backend, scheduler, retention worker, state-machine edge, or resume path. Suspension grants no authority to plan, replay, or execute. [ADR-0003](0003-fsm-reserved-states.md)
