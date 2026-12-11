# ADR-0028: Require non-whitespace text for the L2/T1 safer-path exception

## Status

Accepted for v0.18.0 after the verified post-sync full suite passed all 305 tests. [Release verification](../../CHANGELOG.md#0180---2026-12-09)

## Context

The L2/T1 safer-path exception requires a recorded rationale. Previously, a string containing only whitespace could satisfy the engine’s truthiness check and allow the action without human approval. [Decision rules](../POLICY_ENGINE.md#decision-rules)

## Decision

Loaded and directly constructed rules share the same check in `evaluate()`. To qualify for the exception, `safer_path_rationale` must be a string with at least one non-whitespace character as determined by Python’s `str.strip()`. An absent or blank rationale leaves an otherwise eligible L2/T1 request pending when no bound approval is present. The predicate assesses neither the length nor the meaning of the explanation.

## Consequences

The loader accepts whitespace-only strings and retains the exact text. Policy hashing continues to use the supplied spelling, and an allowed safer-path decision includes the original rationale in its reason, including surrounding whitespace. [Policy bundle hash format](0016-immutable-policy-bundles.md#hash-format)
