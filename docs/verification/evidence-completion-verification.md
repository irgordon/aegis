# Evidence Completion Verification — v0.7.0 (2026-12-08)

Scope, as authorized by Ian: immutable execution-result evidence as a new
record bound to the decision record. Approval references deferred to
Human Elevation. Raw run log: `runs/2026-12-08-evidence-completion.txt`.

## Stop conditions resolved before implementation

All ten were resolved in **ADR-0012**: the exact field set; a separate
record family with its own version line (decision schemas v1/v2
untouched); binding semantics with construction-time consistency checks;
`invoked: false` for non-ALLOW decisions; verbatim mediator status
distinguishing rejection from `execution_failure`; stable fields vs the
diagnostic `detail`; read content excluded (hash + size only); storage
failure reported without any rollback claim; deterministic, idempotent
construction and persistence; and ownership (pure construction in
`aegis.execution_evidence`, persistence via the existing store, boundary
unchanged and not responsible for storage).

## Implementation notes

- The store interface was generalized with a `StoredRecord` protocol
  (a read-only `record_id` property plus `canonical_bytes()`), so both
  evidence families persist through the one existing `EvidenceStore`
  path — no second storage path was introduced. A first mypy-strict pass
  caught the protocol's field needing to be a read-only property to
  accept frozen records; fixed and re-verified.
- The fingerprint formula moved to `aegis.evidence.fingerprint_for_projection`,
  called by both the engine (from a request) and execution evidence
  (from a stored record projection) — one computation, no drift.

## Acceptance evidence

- Create, write, and read through the boundary each produce execution
  records bound to their decision record ID, fingerprint, and scope ID,
  persisted and re-read byte-identical from the store.
- Read evidence excludes content: the file's text does not appear in the
  record's canonical bytes and no content field exists; hash and size match.
- Mediation rejection (`path_not_authorized`) and execution failure
  (`execution_failure`, via a write beneath a file) are distinct records
  with distinct identifiers; a non-ALLOW decision records `invoked: false`
  with a null status.
- Changing the parent decision (hence its ID and fingerprint) or the
  result size changes the execution record's identifier.
- Mismatched construction inputs (decision from a different request,
  ALLOW with no execution result) raise and record nothing.
- Duplicate construction and persistence are deterministic and
  idempotent (`already_present` on the second put).
- Storage failure after a successful execution returns `storage_failure`
  while the repository file keeps its executed content — no rollback is
  claimed anywhere in the result.
- A hand-constructed schema-v1 decision record (ten-field projection)
  verifies as `stored` in the current store: v1 records remain valid.
- Full suite green.

## Files modified

- `docs/adr/0012-execution-evidence.md` — new, plus index entry.
- `src/aegis/execution_evidence.py` — new.
- `src/aegis/evidence.py` — `fingerprint_for_projection` added.
- `src/aegis/engine.py` — fingerprint delegates to the shared function.
- `src/aegis/storage.py` — `StoredRecord` protocol; `put` generalized.
- `tests/test_execution_evidence.py` — new module (9 tests).
- `pyproject.toml`, `src/aegis/__init__.py` — version 0.7.0.
- `CHANGELOG.md`, `README.md`.

## Commands and results

Pinned toolchain; full output in the raw run log.

- `pytest tests/ -v` — exit 0, **193 passed** (184 prior + 9 new).
- `ruff check src tests scripts` — exit 0. `ruff format --check` — exit 0.
- `mypy --strict src/aegis` — exit 0, no issues in 11 source files.
- `scripts/check_toolchain.sh` — exit 0. `scripts/check_no_comments.py` — exit 0.
