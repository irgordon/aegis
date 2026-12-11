# ADR-0023: Derive recovery budget exhaustion from observed facts

## Status

Accepted for v0.13.0 after the verified post-sync full suite passed all 281 tests. [Release verification](../../CHANGELOG.md#0130---2026-12-09)

## Context

ADR-0004 defines the policy outcome on exhaustion. Previously the public execution boundary accepted the exhaustion boolean itself, so a caller could submit observations in its own system and independently choose a contradictory answer. The existing budget already defines the limits and describes progress, integrity, and duplicate side-effect risk. [Decision order](0004-policy-decision-core.md#decision) · [Operational definitions](../OPERATIONAL_DEFAULTS.md#recovery-budgets-by-operation-class)

## Decision

The boundary accepts an optional `recovery_facts` keyword of type `RecoveryFacts` from the trusted caller. These observations are separate from `ToolCallRequest`. The boundary validates the budget and derives the internal boolean once per authorization, before policy evaluation. Approval reevaluation uses the same value. The calculation reads no clock or mutable accounting state. The existing `budget_state` string is a reported description and plays no part in the calculation.

An initial operation with no prior recovery attempt may omit the facts. After validating the budget, the derivation returns false for that initial condition. Supplying a facts object requests a recovery assessment, even when its fields are all absent. An explicit `retry()` always requests a recovery assessment: omitting the object there means all observations are missing.

| Observation during recovery | Condition that exhausts the budget |
| --- | --- |
| Cumulative cost | Observed cost is at or above `max_cumulative_cost`. Count cost across error signatures. |
| Elapsed seconds | Observed time is at or above `max_elapsed_seconds`. |
| Attempts for the current signature | Observed count is at or above `max_attempts_per_error_signature`. A signature groups the same tool, error code, and target. |
| Meaningful progress | After an attempt, the caller explicitly observed no change in state or evidence. Progress does not reset another limit. |
| State integrity | Integrity failed or the caller cannot establish it. |
| Duplicate side-effect risk | The caller observed that retrying would risk a duplicate effect. |

Any one condition suffices. Missing cost, elapsed time, count, progress, or risk contributes no exhaustion condition. Zero is an observation and participates in comparison. The caller supplies finite nonnegative cost and elapsed time, a nonnegative integer count, and boolean flags; `None` means unobserved. Malformed measurements (including NaN), a missing budget, or an invalid budget stop preparation with an input error before a policy decision is produced. The derivation does not interpret free-text policy requirements or authenticate observations.

## Consequences

Callers migrate from the public `budget_exhausted` override to observations. The internal engine retains its decision order, including T3 denial and the exhaustion outcomes `BLOCKED` without a T2 decision and `PENDING` with one. Operation IDs remain bound to the authorizing decision: if fresh observations change that decision, an ID prepared under the old decision fails the existing binding check before mediation. Available budget alone never permits a retry; the original proof and exclusive-claim requirements still apply. [Operation ID contract](0019-unknown-mediator-completion.md)
