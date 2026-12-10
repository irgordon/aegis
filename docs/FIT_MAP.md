# AEGIS Fit Map: Root Docs and Subsystem Docs

## Purpose

This map shows where the escalate decisions, not failures principle lives, which doc owns each rule, and how the eight docs fit together without conflict.

Root docs are constitutional. Subsystem docs enforce the constitution. Where any doc conflicts with GOVERNANCE.md, GOVERNANCE.md takes precedence.

## Hierarchy

```
GOVERNANCE.md  constitutional, highest precedence
  |
  +-- ARCHITECTURE.md  system design that must preserve the constitution
  +-- INVARIANTS.md  testable rules that must remain true
  |
  +-- POLICY_ENGINE.md  how decisions are made
  +-- TRUST_BOUNDARIES.md  who may do what, and what may cross each boundary
  +-- POLICY_DISTRIBUTION.md  how policy, tiers, budgets, and schema are shipped
  +-- API_SPEC.md  wire contract for decisions, escalations, and blocked outcomes
  +-- ORCHESTRATOR_FSM_CONTRACT.md  state machine the orchestrator must follow
  +-- OPERATIONAL_DEFAULTS.md  values only, budgets, retention, metric windows, break glass
```

## Where Each New Concept Lives

| Concept | Source of truth | Enforced in | Evidence in |
| --- | --- | --- | --- |
| Escalate decisions, not failures | GOVERNANCE.md Rule 4 | ARCHITECTURE.md, INVARIANTS.md INV-017 through INV-023 | Audit store |
| Authority tiers T0 through T3 | GOVERNANCE.md Rule 4 | POLICY_ENGINE.md, POLICY_DISTRIBUTION.md authority_tiers.yaml | Decision record with tier |
| Recovery budgets | GOVERNANCE.md Rule 4 | POLICY_ENGINE.md, ORCHESTRATOR_FSM_CONTRACT.md | Budget state in API response |
| Escalation contract, nine fields | GOVERNANCE.md, ARCHITECTURE.md | API_SPEC.md pending response | Escalation object |
| Deadline never grants authority | GOVERNANCE.md, INVARIANTS.md INV-020 | API_SPEC.md, ORCHESTRATOR_FSM_CONTRACT.md SUSPENDED | Approval record, not deadline |
| BLOCKED distinct from FAILED and DENIED | GOVERNANCE.md, ARCHITECTURE.md | API_SPEC.md status blocked, exit code 4, FSM BLOCKED | Blocked response |
| Delegated discretion recorded | INVARIANTS.md INV-022 | POLICY_ENGINE.md T1 | T1 decision record |
| Human attention metrics | GOVERNANCE.md, ARCHITECTURE.md | Audit store, POLICY_DISTRIBUTION.md metrics definitions | Metric records |
| L3 split, approvable vs prohibited | POLICY_ENGINE.md | POLICY_DISTRIBUTION.md risk matrix | Tier version in provenance |

## How the Docs Fit Together

### 1. GOVERNANCE.md sets the rule

GOVERNANCE.md now contains Constitutional Rule 4: Escalate Decisions, Not Failures. It defines operational responsibility vs decision authority, the four tiers, recovery budget dimensions, the blocked outcome, and the rule that a deadline never grants authority.

No lower doc may weaken this rule. If a subsystem doc suggests auto escalation of a T0 failure, or a deadline as approval, GOVERNANCE.md wins.

### 2. ARCHITECTURE.md shows the design

ARCHITECTURE.md translates Rule 4 into components: authority tier check, recovery budget check, escalation contract, and autonomy metrics. It adds BLOCKED as a fifth decision outcome alongside ALLOW, DENY, STOP, and ESCALATE. It clarifies that execution failure triggers recovery, while authority gap triggers escalation.

### 3. INVARIANTS.md makes it testable

INVARIANTS.md adds INV-017 through INV-023. Each invariant has a stable id, a deterministic check, and a defined result for failure. These are the tests that prove the principle is enforced, not only documented.

- INV-017: Recovery is a system capability
- INV-018: Authority tier governs resolution
- INV-019: Escalation carries decision ready evidence
- INV-020: Deadline never grants authority
- INV-021: Blocked is distinct from failed and denied
- INV-022: Delegated decisions are recorded
- INV-023: Human attention is measured

### 4. POLICY_ENGINE.md decides

POLICY_ENGINE.md is where tier assignment and budget limits live as policy data. It splits L3 into approvable and prohibited, mapped to T3. It requires tier and budget state in every decision output. It requires tests for T0 non escalation, T1 recording, T2 full contract, T3 denial even with approval, deadline behavior, and BLOCKED on budget exhaustion.

### 5. TRUST_BOUNDARIES.md assigns ownership

TRUST_BOUNDARIES.md assigns who owns what: gateway owns T0 recovery, policy engine owns tier assignment, orchestrator owns persistence and suspension, human owns T2 decisions. It adds recovery, escalation, and authority boundaries. It lists new violation examples: escalating T0, treating deadline as approval, and presenting a blocked operation as a choice.

### 6. POLICY_DISTRIBUTION.md ships it

POLICY_DISTRIBUTION.md ensures tiers, budgets, escalation schema, and metric definitions ship as versioned, signed, immutable bundle artifacts: authority_tiers.yaml, recovery_budgets.yaml, escalation_schema.yaml. Review must treat tier changes as governance changes. Rollback must record tier version and must not silently widen authority.

### 7. API_SPEC.md makes it wire concrete

API_SPEC.md adds status blocked and exit code 4. Pending now requires the full nine field escalation object. Blocked requires tier, budget state, and evidence reference. Failed, denied, and blocked are distinct. Retryable must be false for non idempotent operations with unknown completion status.

### 8. ORCHESTRATOR_FSM_CONTRACT.md makes it state concrete

The FSM adds BLOCKED and SUSPENDED states. Running to Blocked preserves state and stops without retry. Pending to Suspended applies the stated default when a deadline passes without approval. Suspension is not approval. Resumption requires a new bound approval. Invalid behavior now includes escalating T0, manufacturing a decision, and retrying beyond budget.

## Precedence and Conflict Rules

- GOVERNANCE.md beats all other docs.
- ARCHITECTURE.md and INVARIANTS.md beat subsystem docs on design and testability.
- Among subsystem docs, POLICY_ENGINE.md defines what the decision is, API_SPEC.md defines how it is returned, ORCHESTRATOR_FSM_CONTRACT.md defines how the orchestrator must react, TRUST_BOUNDARIES.md defines who may do it, POLICY_DISTRIBUTION.md defines how the rule arrived.
- If API_SPEC.md and the FSM disagree on a status, the API is the wire truth and the FSM must be updated to match. Both now agree on blocked and suspended.

## What Changed in This Update

- GOVERNANCE.md: v1.1, added Rule 4, Q7, human attention metrics, deadline and default rules.
- ARCHITECTURE.md: added authority tiers, recovery budgets, escalation contract, autonomy metrics, BLOCKED outcome.
- INVARIANTS.md: added INV-017 through INV-023.
- POLICY_ENGINE.md: v1.1, added tiers, L3 split, recovery budgets, expanded tests.
- API_SPEC.md: v1.1, added blocked status, exit code 4, nine field escalation object, blocked response.
- ORCHESTRATOR_FSM_CONTRACT.md: v1.1, added BLOCKED and SUSPENDED, deadline transition, invalid behaviors.
- TRUST_BOUNDARIES.md: v1.1, added recovery, escalation, and authority boundaries.
- POLICY_DISTRIBUTION.md: v1.1, added tier, budget, and schema artifacts to bundle, review, validation, and rollback.

## Operational Defaults

OPERATIONAL_DEFAULTS.md holds values only: recovery budgets by operation class, suspended retention, metric windows, and break glass.

It was kept separate so tuning a timeout does not require a constitutional change, and so root docs stay light and mobile. Mechanism stays in POLICY_ENGINE.md and ORCHESTRATOR_FSM_CONTRACT.md. Values stay here.

## Naming Note

All docs keep AEGIS as the canonical name. The principle text referenced AJENTIC. Until a rename is confirmed, AJENTIC is treated as the same system as AEGIS for purposes of these docs. If AJENTIC is a rename, the rename should be applied as a single governance change across all eight docs, not piecemeal.

## Open Checks Before Implementation

- Define concrete budget defaults per operation class, for example read vs migration vs deployment.
- Define how SUSPENDED runs are resumed and how long suspended state is retained.
- Define metric calculation windows so escalation precision cannot be gamed by suppressing escalations.
- Confirm whether any L3 prohibited actions need an emergency break glass path through governance, not through single approval.
