# Phase 0 Verification — v0.1.0 (2026-12-08)

Phase 0 scope, as approved by Ian: project skeleton, the API_SPEC /
POLICY_ENGINE / ORCHESTRATOR_FSM contracts as strict typed data, and tests.
No enforcement behavior. Raw run log: `runs/2026-12-08-phase0.txt`.

## Files modified

- `pyproject.toml` — project metadata (Python >=3.15,<3.16, no runtime dependencies), pytest/ruff/mypy configuration.
- `src/aegis/__init__.py` — package, version 0.1.0.
- `src/aegis/api.py` — API contract types (Status/exit codes, ToolCallRequest boundary parsing, ToolCallResponse per-status invariants, Escalation, ApiError).
- `src/aegis/policy.py` — policy contract types (CapabilityClass, AuthorityTier, DecisionOutcome, PolicyProvenance, RecoveryBudget, PolicyDecision).
- `src/aegis/fsm.py` — FSM states and the documented-transition table.
- `tests/test_api.py`, `tests/test_policy.py`, `tests/test_fsm.py` — 40 tests. New suite: no prior tests existed to extend (test-reuse rule noted).
- `docs/adr/0002-python-stdlib-only.md` — ADR-0002, plus its index entry.
- `CHANGELOG.md` — v0.1.0 entry. `README.md` — status updated.

## Commands and results

All run with the pinned toolchain (Python 3.15.3, Bash 5.3.20); full output in the raw run log.

- `pytest tests/ -v` — exit 0, **40 passed**.
- `ruff check src tests` — exit 0, all checks passed.
- `ruff format --check src tests` — exit 0.
- `mypy --strict src/aegis` — exit 0, no issues in 4 source files.
- `scripts/check_toolchain.sh` — exit 0, both pins OK.

An earlier iteration failed and was fixed before this record: pytest
collection (missing `pythonpath`), two ruff SIM102 findings, and one mypy
strict error in the Status enum — all in the run history, none in the final
state.

## Gap found (for a governance ruling)

ORCHESTRATOR_FSM_CONTRACT.md names ten baseline states but documents
transitions for only seven moves. **APPROVED, FAILED, and CANCELED have no
documented transitions** into or out of them, and SUSPENDED has no
documented exit (the contract says resumption requires a new bound
approval, but names no transition). Phase 0 implements exactly the seven
documented transitions and rejects the rest; the missing transitions need
a governance decision before the FSM is relied on for those states.

**Disposition (2026-12-08):** Ruled by Ian and recorded as ADR-0003. No
transition is to be inferred or implemented; the seven documented
transitions are the complete table, APPROVED / FAILED / CANCELED are
reserved states, SUSPENDED is non-resumable, and absent transitions fail
closed. Resolution of any missing transition requires an ADR plus an
approved contract amendment before code changes. Released as v0.1.1
(documentation only, no behavior change).
