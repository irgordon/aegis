# Phase 4B Correction Verification — v0.5.1 (2026-12-08)

The three final-acceptance items from Ian's Phase 4B gate ruling, and how
each was discharged. Raw run log: `runs/2026-12-08-phase4b-correction.txt`.

## 1. UNSUPPORTED_TOOL and INVALID_PARAMS are normative

ADR-0010 gained a dated amendment section recording both outcomes and the
full normative check order (NOT_ALLOWED → FINGERPRINT_MISMATCH →
SCOPE_MISSING/SCOPE_MISMATCH → UNSUPPORTED_TOOL → INVALID_PARAMS →
PATH_INVALID → PATH_NOT_AUTHORIZED → CONTAINMENT_VIOLATION →
TARGET_CONFLICT → EXECUTION_FAILURE). The mediator was restructured to
match: parameter-schema validation (missing/non-string `path`,
missing/non-string write `content`, parameters outside the operation
schema) now runs as INVALID_PARAMS before path normalization.

## 2. The projection binds the entire request

`replay_token` is the eleventh field of the shared projection
(`aegis.api.build_projection`), absent = explicit `null`. The domain
prefix remains `aegis:request-fingerprint:v1\n`: v0.5.0 was conditionally
accepted only and no fingerprint value crossed a durable compatibility
boundary, so Ian's condition for keeping v1 is met. A POLICY_ENGINE
amendment paragraph records the eleventh field normatively.

## 3. Evidence schema reconciled without silently changing v1

`SCHEMA_VERSION` is now `"2"`. The stored request object is the
eleven-field projection; every other field is identical to schema v1.
ADR-0006 carries a dated amendment recording the move and noting that
schema-v1 records remain valid under the v1 definition, distinguished by
the version field.

## Tests added (focused, per the ruling)

- Engine: requests differing only by `replay_token` (None vs tok-1 vs
  tok-2) produce three distinct fingerprints.
- Mediator: a presented request differing only by `replay_token` is
  rejected `FINGERPRINT_MISMATCH` and creates nothing; missing path,
  non-string path, and out-of-schema parameters are `INVALID_PARAMS`.
- Evidence: a record stores `replay_token` (value and explicit null),
  reports schema version `"2"`, and the decision fingerprint recomputes
  exactly from the stored projection.

## Files modified

- `docs/adr/0010-request-binding-and-task-scope.md` — amendment section.
- `docs/adr/0006-evidence-record-contract.md` — amendment note (schema v2).
- `docs/POLICY_ENGINE.md` — amendment paragraph (eleventh field).
- `src/aegis/api.py` — projection gains `replay_token`.
- `src/aegis/evidence.py` — schema v2; record stores `replay_token`.
- `src/aegis/mediator.py` — normative check order; INVALID_PARAMS stage.
- `tests/test_engine.py`, `tests/test_mediator.py`, `tests/test_evidence.py` — extended.
- `pyproject.toml`, `src/aegis/__init__.py` — version 0.5.1.
- `CHANGELOG.md`, `README.md`.

## Commands and results

Pinned toolchain; full output in the raw run log.

- `pytest tests/ -v` — exit 0, **175 passed** (171 prior + 4 new).
- `ruff check src tests scripts` — exit 0. `ruff format --check` — exit 0.
- `mypy --strict src/aegis` — exit 0, no issues in 9 source files.
- `scripts/check_toolchain.sh` — exit 0. `scripts/check_no_comments.py` — exit 0.
