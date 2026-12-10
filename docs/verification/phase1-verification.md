# Phase 1 Verification — v0.2.0 (2026-12-08)

Phase 1 scope, as authorized by Ian: the policy decision core against the
v0.1.0 contracts and the ADR-0003 fail-closed FSM interpretation (the FSM
was not touched). Raw run log: `runs/2026-12-08-phase1.txt`.

## Boundaries held

- Deterministic, side-effect-free evaluation over typed inputs only.
- Strict boundary parsing preserved: `PolicyBundle.from_dict` rejects
  malformed policy data; `ToolCallRequest` parsing is unchanged.
- No FSM transitions inferred, no state semantics altered (`aegis.fsm`
  untouched in this phase).
- No repository mediation, tool execution, evidence persistence, or HITL
  workflow added.
- Stdlib-only runtime preserved (no new dependencies).

## Files modified

- `src/aegis/engine.py` — new: `ToolRule`, `PolicyBundle.from_dict`, `evaluate()`.
- `src/aegis/policy.py` — `DecisionOutcome.BLOCKED` added (doc-driven, ADR-0004).
- `tests/test_engine.py` — new: decision-table and boundary tests (38 tests). New file justified: the engine is a new module with no prior tests to extend.
- `docs/adr/0004-policy-decision-core.md` — new, plus index entry.
- `pyproject.toml`, `src/aegis/__init__.py` — version 0.2.0.
- `CHANGELOG.md` — v0.2.0 entry. `README.md` — status updated.

## Commands and results

All run with the pinned toolchain; full output in the raw run log.

- `pytest tests/ -v` — exit 0, **78 passed** (40 Phase 0 + 38 Phase 1).
- `ruff check src tests` — exit 0. `ruff format --check src tests` — exit 0.
- `mypy --strict src/aegis` — exit 0, no issues in 5 source files.
- `scripts/check_toolchain.sh` — exit 0.

## POLICY_ENGINE testing requirements — coverage map

Owned by the decision core and covered in `tests/test_engine.py`: known
allowed tool, known denied tool, approval-required tool, unknown tool
denied, malformed policy rejected, missing classification denied,
deterministic repeated decision, provenance included, T0 recovery does not
escalate, T3 denied even with approval, deadline does not grant authority
(no deadline input exists; repeated T2 evaluation stays pending), budget
exhaustion without a decision returns BLOCKED.

Not owned by this phase, still open: **T1 decision is recorded** (evidence
phase — the engine is side-effect-free by rule) and **T2 escalation
contains all nine contract fields** (the escalation object exists in
`aegis.api`; assembling it from a pending decision belongs to the API/HITL
phase).
