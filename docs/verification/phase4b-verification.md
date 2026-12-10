# Phase 4B Verification — Mediation implementation (v0.5.0, 2026-12-08)

Phase 4B scope, as authorized after Phase 4A acceptance: implement only
ADR-0010 §§1–6. Raw run log: `runs/2026-12-08-phase4b.txt`.

## Implementation map (ADR-0010 → code)

- §1 Projection & fingerprint: `aegis.api.build_projection` /
  `authorization_projection` — the single shared projection definition,
  used by `aegis.evidence` (record construction and content) and by
  `aegis.engine.request_fingerprint`. Ian's projection-equivalence
  invariant is test-covered: a decision's fingerprint is recomputed from
  the stored projection inside a committed evidence record and matches.
- §2 Decision binding: `PolicyDecision.request_fingerprint` (required,
  format-validated at construction) and `task_scope_id`; `evaluate()`
  populates both and fails closed on non-canonicalizable parameters.
- §§3–5 Task scope: `aegis.scope` — strict `TaskScope.from_dict`,
  `Permission` (read/create/modify), `normalize_repo_path` with the exact
  rejection set. `evaluate()` binds scope by task match only; outcomes
  unchanged (test-covered).
- §6 Mediator: `aegis.mediator.RepositoryMediator` with the normative
  check order. Two implementation-level outcome additions in the same
  taxonomy, flagged for Ian's review: `UNSUPPORTED_TOOL` (an ALLOW
  decision naming a non-repository tool) and `INVALID_PARAMS` (a write
  whose `content` parameter is missing or not a string). Neither is an
  authority outcome; both fail closed before repository access.

## Observation (not changed)

`ToolCallRequest` also carries `replay_token` (API_SPEC recommended),
which ADR-0010's ten-field projection deliberately excludes; the
projection follows the accepted ADR exactly. Binding it would be an
ADR-0010 amendment, Ian's call.

## Files modified

- `src/aegis/api.py` — projection functions. `src/aegis/policy.py` —
  decision fields + fingerprint validation. `src/aegis/engine.py` —
  fingerprint, scope binding. `src/aegis/evidence.py` — shared projection.
- `src/aegis/scope.py`, `src/aegis/mediator.py` — new.
- `tests/test_policy.py`, `tests/test_engine.py`, `tests/test_evidence.py`
  — extended (fingerprint validity, binding, recompute equivalence).
- `tests/test_scope.py`, `tests/test_mediator.py` — new: new modules.
- `pyproject.toml`, `src/aegis/__init__.py` — version 0.5.0.
- `CHANGELOG.md`, `README.md`.

## Commands and results

Pinned toolchain; full output in the raw run log.

- `pytest tests/ -v` — exit 0, **171 passed** (120 prior + 51 new).
- `ruff check src tests scripts` — exit 0. `ruff format --check` — exit 0.
- `mypy --strict src/aegis` — exit 0, no issues in 9 source files.
- `scripts/check_toolchain.sh` — exit 0. `scripts/check_no_comments.py` — exit 0.
