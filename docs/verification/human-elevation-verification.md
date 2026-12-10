# Human Elevation Verification — v0.8.0 (2026-12-08)

Scope, as authorized by Ian: the nine-field T2 escalation, a strictly
bound human-approval artifact, validation feeding only a validated fact
into reevaluation, and approval evidence as a new record family. Raw run
log: `runs/2026-12-08-human-elevation.txt`.

## Stop conditions resolved before implementation

All fifteen were resolved in **ADR-0013**: per-field escalation sources;
content-derived escalation identity; artifact field set and identifier
semantics; issuer and authorization-source representation (matched
against the task scope's source when a scope is bound); dispositions
(a denial never becomes a fact); the binding chain (fingerprint →
escalation → scope → source → provenance via reevaluation under the
current bundle); approval-scope subset rules with intersection
execution; expiration with an injected evaluation time and permitted
explicit non-expiring artifacts; revocation as supplied data; replay
behavior (fingerprint binding, replay token included; use-count
registry explicitly out); changed-bundle semantics; the approval
evidence family; no FSM changes; ownership boundaries; and the
twelve-status validation taxonomy. The authenticity limitation is
stated in the ADR, the CHANGELOG, and the approval module itself.

## Implementation notes

- The boundary's bare `approved` parameter was removed: within the
  boundary, a validated artifact is the only route to an approval fact.
  The engine's `approved` input is unchanged (it remains a fact input).
- The architecture scan initially flagged a string `.replace()` call in
  the approval module's timestamp formatting as a filesystem primitive;
  the formatting was rewritten without it rather than weakening the scan.
- The escalation recommendation's budget case keys on the engine's
  normative reason string for the exhaustion path.

## Acceptance evidence

- Escalation assembly covers both pending paths (T2 classification;
  budget-exhausted with a T2 decision): all nine fields populated,
  default action `suspend and preserve state`, deterministic IDs,
  fingerprint-bound; missing deadline and non-pending decisions raise.
- A valid approval for the exact pending request executes through the
  boundary; an approval narrower than the task scope leaves the
  unapproved path unexecuted (`path_not_authorized`, content unchanged).
- Every mismatch fails closed with its structured status: fingerprint,
  replay-token change (a different authorization question), escalation,
  authorization source, scope exceeding task scope, denied disposition,
  expired, not-yet-valid, revoked, malformed, missing.
- T3 remains denied with approval presented (engine and boundary);
  time passing alone, with no artifact, leaves a request pending.
- A hardened bundle (same tool now T3) reevaluates to DENY — approval
  never overrides current policy.
- Approval evidence persists through the existing store, binds
  artifact/fingerprint/escalation/status/outcome, and the previously
  committed decision record re-reads byte-identical afterwards.
- Full suite green.

## Files modified

- `docs/adr/0013-human-elevation.md` — new, plus index entry.
- `src/aegis/escalation.py`, `src/aegis/approval.py` — new.
- `src/aegis/boundary.py` — approval coordination; bare `approved`
  parameter removed; `BoundaryResult` gains `approval_validation`.
- `tests/test_escalation.py`, `tests/test_approval.py` — new modules
  (11 tests total). Existing tests were searched first: boundary tests
  never used the removed parameter.
- `pyproject.toml`, `src/aegis/__init__.py` — version 0.8.0.
- `CHANGELOG.md`, `README.md`.

## Commands and results

Pinned toolchain; full output in the raw run log.

- `pytest tests/ -v` — exit 0, **204 passed** (193 prior + 11 new).
- `ruff check src tests scripts` — exit 0. `ruff format --check` — exit 0.
- `mypy --strict src/aegis` — exit 0, no issues in 13 source files.
- `scripts/check_toolchain.sh` — exit 0. `scripts/check_no_comments.py` — exit 0.
