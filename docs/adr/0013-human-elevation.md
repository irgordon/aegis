# ADR-0013: Human elevation — escalation assembly, the approval artifact, and validation

## Status

Accepted (2026-12-08, under Ian's Human Elevation authorization; the fifteen stop conditions from that authorization are resolved here before implementation)

[ADR-0015](0015-failure-containment.md) supersedes caller-owned persistence for evidence required at the execution boundary.

## Context

Human Elevation introduces the first external authority artifact AEGIS consumes: a human approval. The safety posture is fixed by governance — approval is external authority (INV-002, INV-003), a deadline never grants it (INV-020), T3 is beyond any single approval, and an escalation must carry nine decision-ready fields (INV-019, API_SPEC). AEGIS validates and consumes approval; it never manufactures, infers, or self-grants it. **Authenticity limitation, stated plainly:** artifacts are content-structured and hash-identified where applicable, but no signature scheme is implemented in this release, so validation establishes structural validity and binding consistency — it does **not** cryptographically establish that the named approver issued the artifact. Deployments must treat the channel that delivers artifacts as trusted, exactly as with policy bundles.

## Decision

### 1. The nine escalation fields and their sources

Escalations are assembled only for `PENDING` decisions, by a pure function from the request, the decision, the policy bundle, and one explicit input: the deadline. Every field is derived from facts; missing source data fails closed (assembly raises) rather than producing a partial escalation.

| Field | Source |
|---|---|
| `trigger` | The decision's tier and rule: tier T2 classification under the applicable rule required human authorization |
| `evidence` | Deterministic facts: request fingerprint, tool, capability class, authority tier, policy bundle ID and version |
| `decision` | The exact action requiring authorization: tool, action ID, and the canonical parameter serialization |
| `options` | The governance dispositions: approve the exact request, deny it, or suspend (the default) |
| `recommendation` | Derived, two cases only: if the recovery budget is exhausted, suspend and do not approve under exhaustion; otherwise, approve only the exact fingerprinted request — the gateway states no preference between approval and denial |
| `impact` | The capability class's normative description (POLICY_ENGINE) for the decision's class |
| `reversibility` | Class-derived: L3 irreversible; L2 as stated by the budget's duplicate-side-effect facts; L1 reversible or sandboxed; L0 read-only |
| `default_action` | `suspend and preserve state` (API_SPEC: the T2 default; INV-020) |
| `deadline` | The explicit deadline input (ISO-8601 UTC). Assembly without it fails closed |

### 2. Escalation identity

An assembled escalation is carried in a wrapper with `escalation_id`, `request_fingerprint`, and `task_scope_id`. The ID is `sha256:` plus the hex SHA-256 of `aegis:escalation:v1\n` followed by the canonical serialization (ADR-0006 rules) of the fingerprint, scope ID, and the nine fields. Deterministic: the same pending situation assembles the same escalation and ID.

### 3–4. The approval artifact, and who may issue it

An immutable, strictly parsed artifact with exactly: `approval_id` (issuer-supplied, non-empty, unique by issuer responsibility), `request_fingerprint`, `escalation_id`, `approver_identity`, `authorization_source`, `disposition` (`approved` or `denied`), `approval_scope` (§7), `issued_at`, and `expires_at` (ISO-8601 UTC, or `null` — §8). The issuer is a human acting under the named `authorization_source`. Where a task scope is bound to the decision, validation requires the artifact's `authorization_source` to equal the scope's `authorization_source`; where none is bound, the stated source is recorded but has no reference to match — the §authenticity limitation applies in full.

### 5. Dispositions

`approved` may become an approval fact if every other check passes. `denied` never becomes a fact, under any circumstances: validation reports it, reevaluation proceeds without approval, and the decision remains whatever policy says without a fact (for a T2 action, still pending). There is no disposition that converts.

### 6. Binding

Validation binds, in order: the artifact's fingerprint to the pending decision's fingerprint (which binds the entire request, `replay_token` included); its `escalation_id` to the assembled escalation presented for that decision; its scope (§7); its authorization source (§4); and its approver identity's presence. Policy provenance is bound indirectly but mechanically: the escalation was assembled from the pending decision under a specific bundle, so a changed bundle that changes the pending facts changes the escalation ID — and a reevaluation always runs against the *current* bundle, whose decision is final (§11).

### 7. Approval scope

`approval_scope` is `{ task_scope_id, paths }`, where paths use the task-scope entry form (normalized path, permission subset). Rules: when the decision binds a task scope, `task_scope_id` must equal it, and every approval path must exist in the task scope with permissions that are a subset of the task scope's — an approval exceeding task scope is invalid (`SCOPE_EXCEEDS_TASK_SCOPE`), never trimmed into validity. When no task scope is bound, the approval scope must list no paths. Execution under an approval uses the **intersection**: the mediator is presented a scope narrowed to the approval's paths and permissions within the task scope, so an approval narrower than the task scope executes only what was approved.

### 8. Expiration and clocks

`expires_at` may be `null`, meaning the artifact does not expire — permitted because the artifact binds one exact request fingerprint, so its lifetime risk is bounded to that single authorization question. All times are ISO-8601 UTC. Validation receives an explicit `evaluation_time` (an aware datetime) from the caller; **no component reads an ambient clock**, and the decision engine's inputs do not change — it still receives only a boolean approval fact. An artifact is expired when `evaluation_time` is after `expires_at`, and not yet valid when `evaluation_time` is before `issued_at`. Time can only invalidate; it can never create approval (INV-020).

### 9. Revocation

Revocation is external authority data, supplied to validation as an explicit set of revoked approval identifiers — the same pattern as task scope. An artifact whose `approval_id` is in the set validates as `REVOKED` and never becomes a fact. AEGIS keeps no revocation state of its own in this release.

### 10. Replay behavior

An approval authorizes exactly one authorization question: the request instance identified by its fingerprint, `replay_token` included. Presenting the same artifact for the same fingerprinted request is the same question, not a replay; any change to the request — parameters, replay token, any projected field — is a different fingerprint and is not authorized. Use-count enforcement (a consumed-approval registry) is state this release does not introduce; the fingerprint binding is the replay protection, and its limit is stated here rather than implied away.

### 11. Changed policy or provenance

Approval validity does not depend on bundle identity, but reevaluation always evaluates the *presented request* against the *current* bundle with the approval fact as an input. If the current bundle classifies the action T3, the outcome is DENY and the approval changes nothing. If the bundle's facts changed the pending situation, the correct flow is to reassemble the escalation — an artifact bound to the old escalation ID fails validation against the new one.

### 12. Evidence

Approvals are recorded in a new record family, `record_kind: "approval"`, schema version `"1"`: the artifact's fields (canonically), the validation status, the evaluation time used, and the reevaluation outcome when reevaluation occurred. Construction requires a parseable artifact — malformed data has no knowable fields and is rejected before record construction; its validation status is still returned to the caller. Records are new, immutable, content-addressed, and persisted through the existing `EvidenceStore`; no decision or execution record is ever edited to add an approval reference — the approval record itself carries the binding (fingerprint, escalation ID, scope ID).

### 13. FSM implications

None. No transitions are added, and the FSM module is untouched. A reevaluation is a new decision by the existing engine; an ALLOW outcome is a decision outcome, not the reserved APPROVED state, and PENDING_HITL → RUNNING remains a documented transition whose use belongs to the orchestration layer, not this phase.

### 14. Ownership

Escalation assembly: `aegis.escalation` (pure). Approval artifact, validation, and approval evidence: `aegis.approval` (pure, plus a persistence coordination function mirroring ADR-0012's). Reevaluation: the existing engine, unchanged, receiving only the validated boolean fact. Execution: the existing boundary, extended only to coordinate validation → reevaluation → narrowed-scope mediation and to return the validation result. Evidence persistence: callers, through the existing store. Approval acquisition — how a human is asked, and how the artifact travels — is outside AEGIS in this release.

### 15. Validation taxonomy

`ApprovalStatus`: `VALID` (the only status that is an approval fact), `MISSING`, `MALFORMED`, `DENIED_DISPOSITION`, `EXPIRED`, `NOT_YET_VALID`, `REVOKED`, `FINGERPRINT_MISMATCH`, `ESCALATION_MISMATCH`, `SCOPE_MISMATCH`, `SCOPE_EXCEEDS_TASK_SCOPE`, `UNAUTHORIZED_SOURCE`. Missing or invalid approval defaults to no approval; validation completes before any mediated repository access; no diagnostic text substitutes for the structured status.

## Consequences

- A pending request can complete its human loop: escalation assembled from facts, a human's artifact validated against every binding, reevaluation under current policy, execution narrowed to what was actually approved, and each step evidenced immutably.
- The two stated limits — no cryptographic authenticity, no use-count registry — are contractual facts of this release, visible to any consumer, not fine print.
