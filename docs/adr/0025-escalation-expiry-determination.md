# ADR-0025: Determine escalation expiry from gateway receipt time

## Status

Accepted for v0.15.0 after the verified post-sync full suite passed all 289 tests. [Release verification](../../CHANGELOG.md#0150---2026-12-09)

## Context

The deadline and default action are part of the escalation presented for human review. The approval artifact records issuance time. The validator receives evaluation time. Only a gateway observation of arrival establishes when the gateway received approval for a particular escalation. [Deadline format](0024-escalation-deadline-format.md) · [Approval contract](0013-human-elevation.md)

## Decision

`is_escalation_expired(deadline, *, receipt_time, evaluation_time)` is a pure timing check for a pending escalation. The caller supplies an evaluation instant and explicitly supplies either a receipt timestamp or `None`. All supplied timestamps use the ADR-0024 grammar and are compared as UTC instants. A malformed timestamp raises `ValueError` naming its field. An omitted or null evaluation time raises `ValueError` naming `evaluation_time`. A receipt later than evaluation raises `ValueError` naming `receipt_time`.

The trusted caller must establish that the receipt concerns the explicit approval bound to this escalation. Malformed data, a denied disposition, or approval for another escalation cannot qualify. `receipt_time=None` asserts confirmed absence as of evaluation. If the receipt source is unavailable, the caller must stop before determination. The helper authenticates no observations and reads no clock.

| At evaluation | Result |
| --- | --- |
| At or before the deadline | The window is open. |
| After the deadline, with a qualifying receipt at or before the deadline | The approval arrived in time. The escalation has not expired. |
| After the deadline, with confirmed absence or a qualifying receipt after the deadline | The escalation has expired. Its default action is to suspend and preserve state. |

## Consequences

A true result identifies the default action for the orchestrator. A false result grants no authority; approval validation and policy evaluation still apply. Determination does not execute the FSM transition, change boundary preparation, persist receipt data, or modify the original deadline spelling or escalation ID. [Pending-to-suspended contract](../ORCHESTRATOR_FSM_CONTRACT.md#transition-pending-to-suspended)
