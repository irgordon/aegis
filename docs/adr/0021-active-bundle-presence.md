# ADR-0021: Require an active policy bundle at boundary construction

## Status

Accepted for v0.11.1 after the verified post-sync full suite passed all 269 tests. [Release verification](../../CHANGELOG.md#0111---2026-12-09)

## Context

In v0.11.0, omitting `bundle` raised Python’s missing-argument `TypeError`. Passing `None` constructed a boundary that later raised `AttributeError` during policy evaluation. Both inputs indicate the same configuration error. [Policy distribution failure behavior](../POLICY_DISTRIBUTION.md#failure-behavior)

## Decision

`ExecutionBoundary` raises `ValueError("missing active bundle")` at construction if the caller omits `bundle` or supplies `None`. The check runs before mediator construction and produces no policy decision. The caller must supply the active bundle directly. The boundary has no default bundle or fallback to a previous bundle.

Presence is independent of rule count. A supplied bundle with an empty rule list is valid and evaluation denies unknown tools under the existing policy rules. The order of positional arguments is preserved. The repository root and evidence store arguments remain required; explicitly passing `None` for the evidence store retains the storage-failure behavior of [ADR-0015](0015-failure-containment.md).

## Consequences

Callers can diagnose missing policy when configuring the boundary. The boundary holds the supplied bundle in memory. It does not consult a policy store or detect a later deletion from one. Activation, signing, expiry, checksum verification, distribution, and raw-request error conversion remain outside this decision.
