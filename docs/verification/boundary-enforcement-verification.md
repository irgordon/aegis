# Boundary Enforcement Verification — v0.6.0 (2026-12-08)

Scope, as authorized by Ian: a single public execution boundary routing
all supported repository operations through decision, binding, scope, and
mediation, with architectural enforcement. Raw run log:
`runs/2026-12-08-boundary-enforcement.txt`.

## Stop conditions resolved before implementation

All eight were resolved in **ADR-0011**: the repository-affecting set
(the three repo operations, reads included because read authority is
scope-governed); the boundary interface and its ownership of the mediator;
rejection representation for unsupported/direct attempts; the honest
enforcement model (import visibility alone is not enforcement — public
API definition + TCB + architectural tests, and no claim of a sandbox
against malicious in-process code); the two-module trusted computing base
(`aegis.mediator`, `aegis.storage`); the test strategy; reads included;
and compatibility (additive surface, no signature changes).

## Acceptance evidence

- Every supported operation succeeds through the boundary when properly
  authorized: create, write, and read executed end-to-end in
  `tests/test_boundary.py`, with the result's decision fingerprint bound
  to the presented request.
- Direct or unsupported execution fails closed: unknown and pending
  requests return from the boundary with `execution is None`; nothing is
  written.
- Altered parameters / replay tokens: mediation-level mismatch tests from
  Phase 4B stand (FINGERPRINT_MISMATCH, no file created); through the
  boundary the decision is freshly bound to the exact presented request.
- Missing, mismatched, or insufficient scope fails before execution
  (SCOPE_MISSING and PATH_NOT_AUTHORIZED cases through the boundary, no
  files created).
- Traversal and symlink escapes remain rejected through the boundary
  (PATH_INVALID, CONTAINMENT_VIOLATION; outside file never created).
- No exported alternative path: `aegis.__all__` is asserted to be exactly
  the boundary API; `RepositoryMediator` and `evaluate` are not package
  exports; the boundary exposes no public attribute for its mediator; the
  AST scan proves no non-TCB module can touch the filesystem. The scan was
  negative-probed: a probe module importing `os` and calling `open` is
  flagged on both counts.
- The complete existing suite remains green.

## Files modified

- `docs/adr/0011-execution-boundary.md` — new, plus index entry.
- `src/aegis/boundary.py` — new. `src/aegis/__init__.py` — public exports.
- `tests/test_boundary.py`, `tests/test_architecture.py` — new modules.
- `pyproject.toml`, `src/aegis/__init__.py` — version 0.6.0.
- `CHANGELOG.md`, `README.md`.

## Commands and results

Pinned toolchain; full output in the raw run log.

- `pytest tests/ -v` — exit 0, **184 passed** (175 prior + 9 new).
- `ruff check src tests scripts` — exit 0. `ruff format --check` — exit 0.
- `mypy --strict src/aegis` — exit 0, no issues in 10 source files.
- `scripts/check_toolchain.sh` — exit 0. `scripts/check_no_comments.py` — exit 0.
