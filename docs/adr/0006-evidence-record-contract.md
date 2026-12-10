# ADR-0006: Evidence record contract — fields, canonicalization, identifiers

## Status

Accepted (2026-12-08, under Ian's Phase 2 authorization; the open points below were his named stop conditions, resolved here before implementation)

## Context

Phase 2 converts completed policy decisions into immutable, structured evidence records (INV-014, INV-015, INV-016, INV-022). The governance docs require attributable records that separate facts from explanations, but they do not specify a record schema, a canonical serialization, identifier semantics, or whether pre-classification denials are recorded. Ian's authorization named each of those a stop condition to resolve in an ADR or the normative contract before implementation. This ADR resolves them.

## Amendment (2026-12-08, ADR-0010 amendment)

Evidence records move to schema version `"2"`: the stored request object gains the `replay_token` field (absent = explicit `null`), making it the eleven-field authorization projection of ADR-0010 as amended, so a decision's `request_fingerprint` is recomputable from the stored projection of the entire request. Every other schema-v1 field is unchanged. Schema v1 records, if any were persisted under it, remain valid under the v1 definition; the version field distinguishes them.

## Decision

### Mandatory fields

An evidence record (schema version `"1"`) contains exactly:

- `schema_version`
- `request`: `run_id`, `agent_id`, `task_id`, `action_id`, `tool`, `execution_id`, `attempt_number`, `environment`, `idempotency_key`, and `params`. Optional request fields are present with value `null` when absent — explicit absence, never a missing key.
- `decision`: `outcome`, `capability_class`, `authority_tier`, `classification_status`, `applicable_rule` (`null` when none), and `recovery_budget_state`.
- `provenance`: the six PolicyProvenance fields, preserved complete.
- `explanation`: the decision's reason, stored under its own key so gateway facts and explanation remain separate (INV-015).

Fields the docs associate with records but the decision core does not produce — execution result (INV-014), options considered (INV-022), human elevation reference — are **not** fabricated. They arrive with the phases that produce them, as new records (INV-016), never by editing a committed record.

### Pre-classification denials are recordable, distinctly

`classification_status` is `"classified"` when both classification fields carry classified values, and `"pre_classification"` otherwise. In a pre-classification record the class/tier fields carry exactly what the decision carried — the ADR-0005 sentinels, per field — and are never rewritten to classified values. A record's classification status is derived from its decision, never asserted separately.

### Canonical serialization (defined before identifiers)

The canonical form of a record is a JSON object encoded as UTF-8 with: keys sorted lexicographically at every level, separators `,` and `:` (no whitespace), `ensure_ascii=False`, and no NaN or Infinity. Parameter values must be JSON values (string, number, boolean, null, array, object with string keys); anything else fails closed at record construction. Canonicalization is defined over the record content only — the identifier is not part of the canonical form.

### Identifier and integrity semantics

`record_id` is `"sha256:"` followed by the hex SHA-256 of the record's canonical bytes. The identifier is therefore content-addressed and deterministic: the same request and decision always produce the same record and the same ID, with no clock, counter, or global state involved, and the ID itself is the record's integrity hash — any change to any field produces a different ID. Record chaining and persistence are later-phase concerns; this phase defines creation only, as a pure transformation separate from persistence.

### Immutability and fail-closed construction

Records are immutable values. Construction fails closed when a required field, provenance element, or classification element is absent, and when parameters cannot be canonicalized. There is no `recorded_at` field: this phase adds no clocks, and provenance `deployed_at` is policy data, not a recording time.

## Consequences

- T0 and T1 decisions — including safer-path decisions, whose rationale is preserved verbatim in `explanation` and whose rule is named in `applicable_rule` — are recordable the moment the engine produces them.
- The nine-field T2 escalation object is not assembled in this phase, and no approval, mediation, execution, or FSM behavior is added.
- A future persistence phase stores records by this ID and may chain them; it may not change this schema without a superseding ADR.
