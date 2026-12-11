# ADR-0022: Record malformed requests at raw preparation

## Status

Accepted for v0.12.0 after the verified post-sync full suite passed all 273 tests. [Release verification](../../CHANGELOG.md#0120---2026-12-09)

## Context

The request parser reports malformed fields before the engine can evaluate policy. Previously the caller had to translate its exception into a denial. A missing required field also prevents construction of a complete authorization projection. Ordinary decision evidence requires that projection and its matching fingerprint. [API contract](../API_SPEC.md#toolcallrequest) · [Request binding](0010-request-binding-and-task-scope.md)

## Decision

1. `ToolCallRequest.from_dict()` accepts a decoded object and raises `MalformedRequestError`, a `ValueError` subclass, for its deliberate input checks. The error carries a stable field path such as `request.params`, or `request` for an invalid root. Extra top-level request keys continue to be ignored.
2. `ExecutionBoundary.prepare_raw()` owns the conversion. A valid input returns `PreparedRequest(request, operation_id)` using ordinary typed preparation. The caller retains that ID before dispatch. A malformed input returns `DeniedRequest(denial, evidence_put)` without issuing an ID or invoking policy or mediation. [Operation ID contract](0019-unknown-mediator-completion.md)
3. The exception handler encloses only the initial parser call and catches only `MalformedRequestError`. Internal parser errors and errors from subsequent preparation propagate according to their existing contracts.
4. The boundary writes a separate content-addressed `malformed_request` record through its evidence store. Schema 1 contains the record kind, schema version, stage (`parse`), status (`denied`), field path, and reason. The reason comes from the parser’s field check. The payload excludes raw arguments. Its identifier is `sha256:` followed by the SHA-256 hex digest of its canonical UTF-8 JSON bytes. Identical diagnostics share an ID. Report the store receipt independently: when persistence fails, the response is still denied.
5. Valid requests follow the existing authorization, approval, operation binding, and dispatch paths. Ordinary policy denials keep their existing persistence behavior.

## Consequences

Callers receiving decoded input can branch on the result of `prepare_raw()` without catching validation exceptions. Direct parser users retain the raising contract. A malformed denial describes a parsing fact and has no fabricated tool, request fingerprint, policy decision, operation ID, or execution attempt.
