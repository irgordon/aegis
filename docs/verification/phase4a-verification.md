# Phase 4A Verification — Authority Contract completion & mediation contracts (2026-12-08)

Phase 4A scope, as authorized by Ian: produce the ADR and normative
amendments covering the eight required items **before** any
repository-affecting implementation. No code was written or changed in
this phase. Raw run log: `runs/2026-12-08-phase4a.txt`.

## Artifacts produced

- `docs/adr/0010-request-binding-and-task-scope.md` — the normative design:
  1. Canonical request projection (exact field set, ADR-0006 canonicalization)
     and `request_fingerprint` (`sha256:` of `aegis:request-fingerprint:v1\n`
     + canonical projection; domain prefix separates it from evidence record IDs).
  2. Task-scope schema (`scope_id`, `task_id`, `authorization_source`,
     path entries with `read`/`create`/`modify` subsets; duplicates or
     unknown permissions are malformed and fail closed at parse).
  3. Authorization source: the `authorization_source` identity is a required
     scope field; scope is an authority input alongside the request, never
     inside ToolCallRequest (with an API_SPEC amendment barring scope or
     approval data smuggled through `params`).
  4. Read/create/modify are distinct permissions; a write requires `modify`
     when the target exists and `create` when it does not.
  5. Path normalization: repository-relative POSIX, rejecting absolute
     paths, backslashes, empty/`.`/`..` segments, trailing slashes;
     matching is exact, case-sensitive equality. No globs, recursion,
     exclusions, or inheritance.
  6. Decision-to-scope binding: `evaluate()` binds `task_scope_id` only when
     the scope's `task_id` matches the request's; scope never changes a
     policy outcome; absent/mismatched/malformed scope defaults to no
     authorized paths.
  7. Mediator rejection outcomes, in check order: `NOT_ALLOWED`,
     `FINGERPRINT_MISMATCH`, `SCOPE_MISSING`, `SCOPE_MISMATCH`,
     `PATH_INVALID`, `PATH_NOT_AUTHORIZED`, `CONTAINMENT_VIOLATION`,
     `TARGET_CONFLICT`, `EXECUTION_FAILURE`.
  8. Compatibility: `PolicyDecision` gains a required `request_fingerprint`
     and optional `task_scope_id`; evidence schema v1 unchanged (the
     fingerprint is recomputable from a record's stored request projection);
     `ToolCallResponse` and the FSM unchanged; no policy outcome changes.
- `docs/POLICY_ENGINE.md` — two dated ADR-0010 amendment paragraphs
  (Inputs: task scope; Outputs: fingerprint + scope binding).
- `docs/API_SPEC.md` — one dated ADR-0010 amendment paragraph (scope is
  never part of ToolCallRequest).
- `docs/adr/README.md` — index entry.

## Governance integrity

All ten original governance documents were diffed against
`Aegis_gov_docs.zip`: eight remain byte-identical; `POLICY_ENGINE.md` and
`API_SPEC.md` differ by exactly the dated amendment paragraphs (ADR-0005's
earlier paragraph plus ADR-0010's), verified line by line.

## Commands and results

Pinned toolchain; full output in the raw run log. Code is untouched, so the
suite result is unchanged by construction and re-verified anyway.

- `pytest tests/ -v` — exit 0, **120 passed**.
- `ruff check src tests scripts` — exit 0. `ruff format --check` — exit 0.
- `mypy --strict src/aegis` — exit 0.
- `scripts/check_toolchain.sh` — exit 0. `scripts/check_no_comments.py` — exit 0.
