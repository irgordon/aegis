# ADR-0030: Blocked decision persistence and new run recovery

## Status

Accepted for v0.20.0 after the verified post-sync full suite passed all 312 tests. [Release verification](../../CHANGELOG.md#0200---2026-12-10)

## Context

The boundary built the decision record for every evaluated request but persisted it only on the allow path, inside dispatch. For every non-ALLOW outcome — BLOCKED, DENIED, and PENDING — the boundary returned the decision with `decision_put` absent, and no component wrote the record. The orchestrator FSM contract said the orchestrator "preserves evidence" when a run blocks, but no code performed that preservation for an evaluated decision, so the sentence described behavior no component carried out. Parse-stage denials were the exception: ADR-0022 already persists those with their own record. The gap mattered most for BLOCKED, the outcome that ends a run on an exhausted recovery budget: the record of why the run stopped existed only in memory.

## Decision

The boundary persists the decision record for every evaluated non-ALLOW outcome before returning the result, symmetric with the ALLOW path's prerequisite writes and with ADR-0022 parse denials. One rule covers the path: BLOCKED, DENIED, and PENDING after evaluation, including a PENDING decision whose approval artifact is malformed. Parse-stage denials are excluded; ADR-0022 already persists those, and the new rule applies to evaluated decisions only, so no record is written twice.

`decision_put` in the result reports the write. After this change, a missing `decision_put` means the call returned no newly evaluated decision to persist — as when `reconcile()` observes an operation whose allow decision was persisted at dispatch and does not re-persist it — not that an evaluated decision was returned unwritten.

On `STORAGE_FAILURE` the boundary returns the decision with the failed receipt; withholding the decision would hide the block itself. No execution has occurred, so there is no completion ambiguity. The boundary does not retry internally: one sync attempt per `put()`, consistent with ADR-0029. The orchestrator contract names the corresponding duty: a `STORAGE_FAILURE` on a non-ALLOW decision write is an operator stop. The orchestrator stops the affected operation, does not retry automatically, surfaces the failed receipt to the operator, does not treat the run as cleanly blocked with evidence, and does not anchor a checkpoint to a record_id that was never persisted.

Recovery from a blocked run is a new run, not a resumption. The new run has a fresh run_id and a new operation ID, and its first request is evaluated against current policy and budget; the new evaluation is itself the proof the cause is resolved, not an unblocking token. The orchestrator checkpoint carries the blocked record_id as a reference under its existing Required Stored Fields. No AEGIS mechanism, provenance field, or evidence schema change is introduced. BLOCKED stays terminal for its run: the contract keeps Running to Blocked as the only blocked transition, and no BLOCKED to RUNNING transition is created. Resumption of the same blocked run would require a separate FSM ruling.

Existing test names that predate this rule keep their names. In particular, `test_pending_boundary_rejects_malformed_approval_before_io` is read as before approval, intent, and execution IO, not before decision record IO: the decision record write is the one IO the malformed-approval path now performs, and the updated assertions state exactly that.

## Consequences

Every evaluated decision the boundary returns is now durable evidence at the moment it is returned, with the receipt in the same result, so the record of why a run blocked, was denied, or is pending survives the call. The FSM contract is corrected to name who does what: the boundary persists the decision record, the orchestrator carries the blocked record_id as a checkpoint reference, and the orchestrator treats an unpersisted decision as an operator stop. No orchestrator code changes in this ADR, and the concrete checkpoint backend remains deferred. An AEGIS-level provenance link inside a new run's decision record remains possible only as a separate evidence schema change under its own ADR.
