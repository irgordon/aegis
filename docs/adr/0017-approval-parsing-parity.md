# ADR-0017: Validate approval artifacts at construction and use

## Status

Accepted. This decision amends the parsing and evidence representation in [ADR-0013](0013-human-elevation.md).

## Context

The dictionary loader checked required fields, including approver identity. Direct construction and replacement could skip those checks, and validation trusted an existing artifact. A malformed artifact could therefore supply an approval fact or raise during a timestamp comparison. The execution boundary receives both representations.

## Decision

1. **Structure.** Construction raises `ValueError` for invalid values. The shared constructor check requires nonempty strings for `approval_id`, `request_fingerprint`, `escalation_id`, `approver_identity`, and `authorization_source`. It checks the disposition, approval scope (including its path entries and permissions), issuance, and optional expiration. Empty path lists are valid. The public validator independently reconstructs and checks incoming artifact state. Given valid gateway context, absent approval data yields `MISSING`; malformed approval data or evaluation time yields `MALFORMED`.
2. **Time.** The wire dictionary has exactly nine fields, including `expires_at`. Issuance and non-null expiration are ISO-8601 timestamp strings with a UTC offset. Direct construction and evaluation require aware datetimes with a defined offset and a representable UTC instant. Only expiration accepts null. Validation checks the time types before comparison. Before issuance the result is `NOT_YET_VALID`; after expiration it is `EXPIRED`. Equality at either endpoint is valid when the other checks pass. Inverted intervals follow those same ordered checks.
3. **Execution boundary.** On the pending approval path, parsing and validation finish before approved reevaluation or mediation. A malformed input returns the original `PENDING` decision with `MALFORMED`, no execution, and no evidence receipts. The handler catches `ValueError` and `TypeError` only around parsing and validation. An unrelated exception propagates. Invalid UTC conversion, including overflow, is translated to a value error at the timestamp check.
4. **Copies and historical artifacts.** Both replace APIs call the validated constructor. Trusted pickle restoration uses the same checks and decodes valid string timestamps from legacy state. Validation also accepts valid legacy strings in artifacts already in memory, using a checked copy. A malformed restore raises `ValueError`. The approval channel and trust assumptions remain those of ADR-0013.

## Evidence and compatibility

Approval evidence schema 2 uses UTC for `issued_at`, non-null `expires_at`, and `evaluation_time`. Its exact spelling is `YYYY-MM-DDTHH:MM:SS.ffffffZ` with an uppercase literal Z and six fractional digits, including `.000000` for whole seconds. Conversion preserves the instant and its microseconds. A null expiration stays JSON null.

Evidence IDs are **not stable across this version boundary**. The schema version is itself hashed. Within schema 2, equivalent instants expressed as `Z`, `+00:00`, or another equivalent offset produce identical bytes and IDs when all other fields agree. Schema-1 evidence remains retrievable using its original identifier and stored bytes. No migration or regeneration of historical identifiers is required.
