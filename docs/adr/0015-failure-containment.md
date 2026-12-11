# ADR-0015: Require evidence before repository execution

## Status

Accepted (2026-12-09). First implementation decision for the Failure Containment milestone.

## Context

Human Elevation shipped in v0.8.0. The three subsequent patches tightened authority and evidence binding, simplified mediator error handling, and documented the implementation. Failure Containment follows Human Elevation in the accepted sequence. [Release history](../../CHANGELOG.md) · [ADR-0009](0009-roadmap-realignment.md)

INV-007 requires the gateway to stop when required evidence is unavailable. Before this change, the boundary could invoke the mediator immediately after an allow decision. The caller could construct and persist the evidence afterward. The existing post-execution storage failure test deliberately verifies that a completed create still stands if recording its result fails. The uncovered case is a store that is already unavailable when execution is about to begin. [INV-007](../INVARIANTS.md#inv-007-repository-affecting-actions-fail-closed) · [Boundary](../../src/aegis/boundary.py) · [Execution evidence tests](../../tests/test_execution_evidence.py)

## Decision

1. Require an evidence store at the public execution boundary. Before invoking the mediator for any supported repository operation, construct and persist the exact decision record. For an elevated action, also persist the approval evidence for the validation and reevaluation that granted authority.
2. Proceed only after the store confirms each required record was stored or already exists with identical bytes under the expected identifier. A missing store, storage failure, or integrity conflict stops execution. Report the storage outcome separately from the policy decision so callers can see that policy allowed the request but mediation never ran.
3. Preserve the post-execution contract. If recording an execution result fails after I/O, report both the actual execution result and the persistence failure. Repeating the repository operation automatically could duplicate a side effect. [ADR-0012](0012-execution-evidence.md)

## Acceptance checks

Extend the existing boundary and evidence tests using a temporary repository and the filesystem evidence store. For both a direct allow and an elevated allow, verify that failure to persist required evidence leaves the target untouched and returns no execution result. Exercise an integrity conflict as well as an unavailable store. Verify that a previously committed identical record permits normal execution. Retain the separate test for storage failure after a successful write.

## Consequences

Callers constructing an execution boundary must supply a store. This revises the caller-owned persistence contract in ADR-0012 and ADR-0013. The remaining milestone work includes checking malformed or conflicting policy, parser failures, and unavailable enforcement components at their normal entry points. End-to-End Integration follows as a separate roadmap milestone.
