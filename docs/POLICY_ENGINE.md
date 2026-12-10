# AEGIS
# Policy Engine v1.1

## Purpose

This document defines the policy engine model for AEGIS.

The policy engine decides whether a requested action is allowed, denied, or requires human approval.

It does not execute tools, mutate state, or inject credentials.

## Core Responsibility

The policy engine answers one question:

May this action proceed under the active policy bundle?

## Inputs

The policy engine receives ToolCallRequest, execution identity, tool metadata, environment context, active policy bundle, risk matrix, and optional actor context.

**Amendment (2026-12-08, ADR-0010):** The engine also accepts an optional task scope: a machine-readable, human-issued object (`scope_id`, `task_id`, `authorization_source`, and a list of repository-relative paths each carrying a subset of the `read`, `create`, and `modify` permissions). A task scope is an authority input supplied alongside the request, never a field of ToolCallRequest. A malformed scope fails closed at parse time. A scope whose `task_id` differs from the request's is treated as absent. Scope does not change policy outcomes; it is path authority, bound into the decision and enforced by the Repository Mediator.

## Outputs

The policy engine returns allow, deny, or pending approval.

Each decision must include status, reason, capability class, authority tier, recovery budget state, policy version, policy hash, policy bundle ID, and applicable rule where available.

**Amendment (2026-12-08, ADR-0005):** A decision produced before successful policy classification — an unknown tool, or a rule with an incomplete classification — has no capability class or authority tier to report, and must not be reported as if it did. For such decisions the capability class field carries the typed sentinel `UNCLASSIFIED` and the authority tier field carries `UNASSIGNED`. These sentinels are valid only for decisions produced before successful classification; they never participate in class or tier ordering, never match a policy rule, are never equivalent to L3 or T3, and are rejected wherever a successfully classified decision is required. A decision carrying a sentinel is always a denial.

**Amendment (2026-12-08, ADR-0010):** Each decision must additionally include the `request_fingerprint` of the exact request evaluated, and, when a task scope was bound, its `task_scope_id`. The fingerprint is `"sha256:"` plus the hex SHA-256 of the UTF-8 bytes of `aegis:request-fingerprint:v1\n` followed by the canonical serialization (ADR-0006 rules) of the request's authorization projection: exactly the ToolCallRequest fields, with absent optional fields as `null`. The domain prefix distinguishes this identifier from an evidence record_id. A decision without a fingerprint is not a complete decision, and no component may execute a request whose recomputed fingerprint differs from the decision's.

**Amendment (2026-12-08, ADR-0010 as amended):** The authorization projection binds the entire request, including `replay_token` — the eleventh projection field, encoded as explicit `null` when absent. Two requests differing only by `replay_token` have different fingerprints.

## Capability Classes

### L0: Read-Only

No side effects.

Examples include reading metrics, reading logs, or querying static metadata.

### L1: Low-Risk Mutation

Limited, reversible, or sandboxed change.

Examples include creating drafts, writing sandbox data, or opening non-production tickets.

### L2: High-Risk Mutation

State change to systems of record or external communications.

Examples include sending external email, updating a production database, or modifying infrastructure settings.

### L3: Irreversible or Highly Sensitive

Destructive, financial, privileged, or hard-to-reverse action.

Examples include deleting production data, destroying infrastructure, transferring funds, or rotating production secrets.


## Authority Tiers

Capability classes L0 through L3 describe risk. Authority tiers T0 through T3 describe who may resolve the situation. Both must be present in policy. One does not replace the other.

- T0 Automatic recovery: Resolve without interruption. No human involvement. No escalation.
- T1 Delegated discretion: Decide, execute, and record rationale. Action must be reversible and inside authorized scope.
- T2 Human authorization: Present a structured decision and stop active execution until a bound approval arrives.
- T3 Prohibited: Block execution. No single approval can authorize a T3 action under the active bundle.

Tier assignment comes from policy, not from model judgment. If tier is missing or ambiguous, the action fails closed.

### L3 Split

L3 is split into two policy categories:

- L3 approvable: Destructive, financial, privileged, or hard to reverse actions that policy allows with explicit human approval and strict controls. Examples include deleting production data with approval, destroying infrastructure with approval, or rotating production secrets with approval.
- L3 prohibited, mapped to T3: Actions that policy places in T3 for a given environment. Examples include policy violations, unauthorized access, or actions explicitly listed as prohibited in the risk matrix.

An organization moves an action between these categories by changing policy through governance, not by granting a one time approval.

## Decision Rules

Unknown tools deny by default.

Malformed requests deny before policy evaluation.

Unclassified tools deny by default.

L2 requires human approval unless policy explicitly defines a safer path that maps the action to T1 with recorded rationale. L3 approvable requires human approval. L3 prohibited maps to T3 and is denied. T0 and T1 actions must still be recorded.

Policy evaluation must be deterministic.


## Recovery Budgets

Recovery budgets are policy data. They bound autonomous recovery.

Each budget must define:

- max cumulative cost
- max elapsed time
- max attempts for the same error signature
- required meaningful progress, defined as a change in state or evidence
- state integrity requirement, including whether completion status must be known
- duplicate side effect risk, including whether the operation is idempotent

A read operation may have a generous budget. A migration or deployment with unknown completion status must have a narrow budget and must require an idempotency check before any retry.

When the budget is exhausted, the engine returns BLOCKED if no T2 decision exists, or PENDING with a full escalation contract if a T2 decision exists.

Concrete defaults live in OPERATIONAL_DEFAULTS.md. This doc defines mechanism. That doc defines values.

## Side-Effect Free Requirement

Policy evaluation must not write state, create approval records, emit audit records, call external tools, mutate policy, or inject credentials.

Those actions occur outside the policy engine.

## Policy Artifacts

Baseline policy artifacts include gateway_policy.yaml, risk_matrix.yaml, and manifest.yaml.

Optional future artifacts may include OPA policies, Cedar policies, environment overlays, and tool registry metadata.

## Rule Evaluation

Policy should consider tool name, action type, capability class, target environment, actor identity, task scope, parameters, requested risk, approval requirement, time limits, and policy version.

## Policy Provenance

Each policy decision must expose policy_version, policy_hash, policy_bundle_id, signer_identity, deployed_at, and environment.

## Compatibility

Policy bundles must declare schema version, required gateway version, wrapper compatibility, and supported capability classes.

Incompatible policy bundles must not activate.

## Testing Requirements

Policy tests must verify known allowed tool, known denied tool, approval-required tool, unknown tool denied, malformed policy rejected, missing classification denied, deterministic repeated decision, provenance included, T0 recovery does not escalate, T1 decision is recorded, T2 escalation contains all nine contract fields, T3 is denied even with approval, deadline does not grant authority, and budget exhaustion without a decision returns BLOCKED.

## Final Rule

Policy is governance data.

It must be readable, reviewable, testable, versioned, and deterministic.
