# ADR-0031: One supported local workflow

## Status

Accepted for v0.20.1 after the verified post-sync full suite passed all 313 tests. [Release verification](../../CHANGELOG.md#0201---2026-12-10)

## Context

The roadmap's End-to-End Integration outcome reads as one workflow: "Complete one supported local workflow from human-approved task scope through decision, mediated execution, evidence recording, and recovery from a blocked action." Every link of that chain was implemented and tested, and ADR-0030 closed the last gap in it — blocked decisions are persisted, and recovery is a fresh run — but the chain was demonstrated only as a composition of separate tests, each covering its own link. No single artifact ran the whole chain in one place as one named workflow, so the milestone stood delivered pending one demonstration.

## Decision

The one supported local workflow for End-to-End Integration is the **approved local task with mediated execution and blocked recovery**:

1. A human approves a task scope with a recovery budget and the required approval for the action.
2. A first request evaluates ALLOW under that approval, mediated execution succeeds, and evidence is recorded: decision, approval, intent, execution, and outcome.
3. A second request in the same run exhausts the recovery budget and evaluates BLOCKED; its decision is persisted, no execution occurs, and no automatic retry occurs.
4. A fresh run with a new run_id and a new operation ID, with the cause resolved, re-attempts the blocked action: it evaluates ALLOW, executes, and records evidence. The blocked record remains retrievable by ID from the evidence store.

The demonstration is one test, `test_approved_local_task_with_mediated_execution_and_blocked_recovery` in `tests/test_end_to_end_workflow.py`, running the whole chain in one test function and asserting each link on existing test surfaces. The new evaluation in the fresh run is itself the proof the cause is resolved, not an unblocking token, and BLOCKED stays terminal for its run, per ADR-0030. The demonstration uses minimal fixtures — a two-rule bundle and a two-path scope — and claims no coverage of real production bundles.

Two definitions the workflow depends on, stated explicitly. Budget scope: exhaustion is derived per evaluation from the recovery facts supplied with that request, checked against the bundle's limits; AEGIS keeps no budget state across calls or runs, so there is nothing in AEGIS to replenish. The fresh run's ALLOW follows from the non-exhausted facts it presents, and what the demonstration proves is isolation — a blocked decision does not poison a later run — not budget replenishment. Escalation: an escalation is a derived, content-addressed artifact the caller assembles and presents, a state, not a boundary action, and it is not an evidence family. The PENDING decision record is the durable evidence that elevation was required, and the escalation's identity is bound into the approval record through its `escalation_id`; no separate escalation receipt exists or is needed.

No behavior changes. No new policy, boundary, storage, or FSM change, and no contract change: ADR-0030 already corrected the orchestrator contract, and this workflow exercises exactly that contract. The version is a patch, v0.20.1, because a demonstration is not a capability.

## Consequences

With this demonstration accepted, the supported local workflow is named and demonstrated. The integration itself was delivered by the prior ADRs; this ADR names the supported path and proves it whole, in one place. Production Candidate remains a separate milestone, not started and not authorized by this ADR. Any further supported workflow is a new named addition under its own ADR, not an extension of this one by implication.
