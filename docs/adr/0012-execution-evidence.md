# ADR-0012: Execution evidence — a second record family, bound to the first

## Status

Accepted (2026-12-08, under Ian's evidence-completion authorization; the ten stop conditions from that authorization are resolved here before implementation)

[ADR-0015](0015-failure-containment.md) supersedes caller-owned persistence for evidence required at the execution boundary.

## Context

The roadmap's Evidence Record outcome requires execution results to be recorded alongside decisions. Decision records (ADR-0006, schemas v1/v2) are immutable and contain no execution data, so execution evidence must be a **new record**, bound to the decision record — never an edit to it. Human approval references remain deferred to Human Elevation; nothing in this phase invents an approval artifact or placeholder.

## Decision

### 1. Field set

An execution record contains exactly:

- `schema_version`: `"1"` (this family's own version line, §2)
- `record_kind`: `"execution"`
- `decision_record_id`: the `record_id` of the parent decision record
- `request_fingerprint`: the decision's fingerprint, verbatim
- `task_scope_id`: the decision's bound scope identifier, or `null`
- `decision_outcome`: the decision's outcome, verbatim
- `execution`: an object with `invoked` (boolean), and `status`, `tool`, `path`, `detail`, `content_hash`, `size` — each `null` when mediation was not invoked

### 2. Schema family and versioning

Execution evidence is a **separate record family** from decision evidence, distinguished by `record_kind` inside the canonical content (which also domain-separates its identifiers: no decision record can have the same content shape). It versions independently, starting at `"1"`. Decision schemas v1 and v2 are untouched and remain valid exactly as defined; the store is content-agnostic and verifies any committed record by its hash.

### 3. Binding semantics

`build_execution_record(decision_record, decision, execution)` fails closed unless the inputs demonstrably belong together: the fingerprint recomputed from the decision record's stored request projection must equal `decision.request_fingerprint`; an `ExecutionResult` may be present only when the decision outcome is ALLOW, and its tool must equal the decision record's tool; `execution` may be absent only when the outcome is not ALLOW. The record binds identifiers and values, not copies: the parent record is referenced by its `record_id`, never embedded or modified.

### 4–5. The four execution situations, distinctly represented

- **Not ALLOW:** `execution.invoked` is `false`; all other execution fields are `null`. The decision outcome field says why there was nothing to execute.
- **Mediation rejected:** `invoked` is `true`; `status` carries the mediator's rejection status verbatim (e.g. `path_not_authorized`, `fingerprint_mismatch`).
- **Execution failed:** `invoked` is `true`; `status` is `execution_failure`.
- **Executed:** `invoked` is `true`; `status` is `executed`, with `content_hash` and `size` from the mediator's result.

### 6. Stable fields vs diagnostic text

`status`, `path`, `content_hash`, and `size` are stable evidence fields. `detail` is the mediator's diagnostic text, preserved verbatim; it is explicitly **not** a stable field and no consumer may parse meaning from it.

### 7. Read content is not recorded

A read's content is never stored in evidence — only its `content_hash` and byte `size`, which is sufficient to bind the record to exactly what was read without turning the evidence store into a copy of the repository.

### 8. Storage failure after execution

Execution and evidence persistence are separate facts. The coordination function (§10) returns the constructed record **and** the store outcome; a `storage_failure` outcome is reported as exactly that — the execution stands, the record exists as a value, and nothing in the result claims the execution was rolled back or the record committed.

### 9. Idempotency

Construction is deterministic: identical inputs produce identical canonical bytes and the same content-addressed `record_id`. Persistence goes through the existing `EvidenceStore`, so a repeat write is `already_present` and a conflicting write is an integrity conflict, on the same terms as decision records.

### 10. Ownership

Construction is pure and lives in `aegis.execution_evidence`. Persistence coordination — construct, then put through an `EvidenceStore` — is a function in the same module returning both the record and the put outcome. The execution boundary is **not** changed and is not responsible for storage; it already returns the decision and execution result from which records are built. No new storage path is introduced, and the trusted computing base is unchanged (this module touches no filesystem primitives).

## Consequences

- Every boundary execution can now produce a complete, verifiable evidence pair: an immutable decision record and an execution record bound to it by identifier and fingerprint.
- Approval references join this model only when Human Elevation defines the approval artifact they would reference.
