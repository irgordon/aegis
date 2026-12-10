# Phase 3 Verification — v0.4.0 (2026-12-08)

Phase 3 scope, as authorized by Ian: evidence persistence — an
append-only, verified, atomic local filesystem backend behind a storage
interface. Raw run log: `runs/2026-12-08-phase3.txt`.

## Stop conditions resolved before implementation

All six were resolved in **ADR-0007** before the backend was written:
validated-hex key-to-path mapping (traversal-resistant by construction),
atomic write + fsync durability semantics with an explicit definition of
"committed" and a single-writer assumption, identical-vs-conflicting
existing bytes, read-time corruption handling, the six-outcome error
taxonomy, and the ruling that persistence outcomes are operational results,
not evidence records.

## Semantic boundary kept explicit

The `record_id` hash provides content integrity and deterministic identity
only — not authenticity, authorship, or a signature. Stated in ADR-0007
and in the `aegis.evidence` module docstring.

## Boundaries held

- `build_record()` untouched; persistence lives in `aegis.storage`.
- No chaining, signing, retention, replication, or remote storage.
- No HITL, approval, reevaluation, execution, or FSM changes.

## Files modified

- `docs/adr/0007-evidence-persistence.md` — new, plus index entry.
- `src/aegis/storage.py` — new: outcomes, `EvidenceStore` protocol, `FileSystemEvidenceStore`.
- `src/aegis/evidence.py` — docstring only: the integrity-not-authenticity boundary.
- `tests/test_storage.py` — new: 18 tests. New file justified: new module.
- `pyproject.toml`, `src/aegis/__init__.py` — version 0.4.0.
- `CHANGELOG.md` — v0.4.0 entry. `README.md` — status updated.

## Commands and results

Pinned toolchain; full output in the raw run log.

- `pytest tests/ -v` — exit 0, **120 passed** (102 prior + 18 new).
- `ruff check src tests` — exit 0 (one SIM105 in the first pass, fixed with
  `contextlib.suppress`, re-verified clean). `ruff format --check` — exit 0.
- `mypy --strict src/aegis` — exit 0, no issues in 7 source files.
- `scripts/check_toolchain.sh` — exit 0.
