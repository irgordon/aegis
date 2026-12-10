# ADR-0010: Exact request binding and machine-readable task scope

## Status

Accepted (2026-12-08, under Ian's Phase 4A authorization; Phase 4B implements this design and nothing beyond it)

## Context

Phase 4 realigns to the roadmap's Repository Mediation milestone. Ian ruled both open issues from the mediation proposal as stop conditions: a decision must bind the **exact** request evaluated, not merely its tool; and repository-root confinement is containment, not authorization — path authority must come from a machine-readable task scope, completing the Authority Contract remainder identified in ADR-0009. This ADR is the normative design for both. It exposes new decision data; it does not change any policy outcome.

## Decision

### 1. Canonical request projection and fingerprint

The **authorization projection** of a `ToolCallRequest` is the JSON object containing exactly: `run_id`, `agent_id`, `task_id`, `action_id`, `tool`, `execution_id`, `attempt_number`, `environment`, `idempotency_key`, `params` — optional fields present as `null` when absent. It is serialized with the canonical rules of ADR-0006 (recursively sorted keys, compact separators, UTF-8, no NaN or Infinity; non-JSON parameter values fail closed).

The `request_fingerprint` is `"sha256:"` plus the hex SHA-256 of the UTF-8 bytes of:

```text
aegis:request-fingerprint:v1\n<canonical projection>
```

The domain prefix ensures a fingerprint can never be confused with an evidence `record_id`, whose hash input is bare canonical content (ADR-0006).

### 2. Decision binding

`PolicyDecision` gains two fields:

- `request_fingerprint` (required): the fingerprint of the request the engine evaluated. `evaluate()` always populates it; a decision without one cannot be constructed.
- `task_scope_id` (optional): the identifier of the task scope bound to the decision, per §4, or `None`.

Approval facts, when a later phase introduces them, must reference the same fingerprint; an approval bound to a different fingerprint authorizes nothing.

### 3. Task scope schema

A task scope is a strict, machine-readable object:

```text
scope_id              non-empty string, unique per issued scope
task_id               non-empty string; the one task this scope authorizes
authorization_source  non-empty string identifying the human authority that issued the scope
paths                 list of { path, permissions }
```

Each path entry carries a non-empty subset of the permissions `read`, `create`, `modify`. A path may appear at most once; duplicates, unknown permissions, empty permission sets, or missing fields make the whole scope malformed, and a malformed scope fails closed at parse time and never reaches evaluation. An empty `paths` list is valid and authorizes nothing.

A task scope is an **authority input supplied alongside the request, never a field of `ToolCallRequest`** — the model must not be able to fabricate or enlarge its own scope (INV-002, INV-003).

### 4. Scope binding and the engine

`evaluate()` accepts an optional task scope. When the scope's `task_id` equals the request's `task_id`, the decision binds it (`task_scope_id = scope_id`). A scope whose `task_id` differs is treated as absent and binds nothing. Scope never changes a policy outcome in this release: it is path authority, enforced by the mediator; the engine records the binding. Absent, mismatched, or malformed scope therefore yields a decision with no bound scope, and §6 makes that a mediation rejection — the default is **no authorized paths**.

### 5. Path normalization and matching

Scope paths and requested operation paths are repository-relative POSIX paths. Normalization rejects: absolute paths, backslashes, empty segments, `.` and `..` segments, and trailing slashes; the path must be non-empty. The normalized form is the segments joined by `/`. Matching is **exact, case-sensitive string equality** of normalized forms. There is no globbing, no recursive directory grant, no exclusion, and no inheritance in this release.

### 6. Mediator enforcement and rejection outcomes (normative for Phase 4B)

The mediator performs these checks **in this order, before any repository access beyond what a later check itself requires**: (1) decision outcome is `ALLOW`, else `NOT_ALLOWED`; (2) recompute the request fingerprint and compare with the decision's, else `FINGERPRINT_MISMATCH`; (3) a scope is presented, the decision binds it, and its `task_id` matches the request, else `SCOPE_MISSING` or `SCOPE_MISMATCH`; (4) the operation path normalizes, else `PATH_INVALID`, and is present in scope with the required permission, else `PATH_NOT_AUTHORIZED` — where a write to an existing target requires `modify` and a write to an absent target requires `create`; (5) the resolved physical path is contained beneath the repository root, symlink escapes included, else `CONTAINMENT_VIOLATION`; (6) target state matches the operation — create where a target exists, or read/modify where none does, is `TARGET_CONFLICT`, never a silent overwrite. An OS failure during execution is `EXECUTION_FAILURE` with the error as detail. The mediator never reevaluates policy, acquires approval, changes FSM state, or alters requested content.

### 7. Compatibility

- `PolicyDecision` gains a required field: direct constructors must supply a fingerprint. The engine is the normal producer.
- Evidence schema v1 is **unchanged**: a record's content already contains the full request projection, so the fingerprint is recomputable from any committed record. Carrying the fingerprint or scope binding inside records is a future schema decision, not part of this release.
- `ToolCallResponse` and the FSM are unchanged. No policy outcome changes: identical requests and bundles yield identical outcomes; the decision merely carries more data.

## Amendment (2026-12-08, v0.5.1 correction, Ian's Phase 4B gate ruling)

Two corrections from the Phase 4B gate review amend this ADR; the rest stands.

**Mediator taxonomy and order.** `UNSUPPORTED_TOOL` and `INVALID_PARAMS` are normative outcomes, not implementation details. `UNSUPPORTED_TOOL` covers an ALLOW decision naming a tool outside the mediator's repository-operation vocabulary. `INVALID_PARAMS` covers a recognized operation with a structurally invalid parameter set — a missing or non-string `path`, missing or non-string write `content`, or parameters outside the operation's schema — and is checked before path normalization and any repository access. The normative check order is: (1) `NOT_ALLOWED`; (2) `FINGERPRINT_MISMATCH`; (3) `SCOPE_MISSING` / `SCOPE_MISMATCH`; (4) `UNSUPPORTED_TOOL`; (5) `INVALID_PARAMS`; (6) `PATH_INVALID`; (7) `PATH_NOT_AUTHORIZED`; (8) `CONTAINMENT_VIOLATION`; (9) `TARGET_CONFLICT`; (10) `EXECUTION_FAILURE`.

**The projection binds the entire request.** §1's projection gains an eleventh field, `replay_token` (absent = explicit `null`), because a decision must distinguish two otherwise identical request instances carrying different replay tokens. The domain prefix remains `aegis:request-fingerprint:v1\n`: v0.5.0 was conditionally accepted only, no fingerprint value crossed a durable compatibility boundary, so no v2 prefix is required. Because `replay_token` was not in evidence schema v1's stored request object, adding it changes that schema's exact field set; per ADR-0006's amendment discipline, evidence records move to **schema version 2** (the stored request object is the eleven-field projection; all other schema-v1 fields are unchanged), rather than schema v1 being silently altered.

## Consequences

- A decision authorizing `repo.write_file` authorizes exactly one parameter set; presenting any other request to the mediator fails closed before filesystem access.
- Path authority has a human-owned, machine-readable source that the model cannot fabricate, completing the Authority Contract remainder from ADR-0009.
- Phase 4B implements §§1–6 in `aegis.policy` / `aegis.engine` / a task-scope type / `aegis.mediator`, with no further scope proposal required and no scope beyond this design permitted.
