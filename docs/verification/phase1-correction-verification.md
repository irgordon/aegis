# Phase 1 Correction Verification — v0.2.1 (2026-12-08)

The correction required by Ian's Phase 1 ruling: unknown-tool decisions
must not be recorded as L3/T3. Raw run log:
`runs/2026-12-08-phase1-correction.txt`.

## Process followed (per the ruling)

1. **Contract amendment** — `docs/POLICY_ENGINE.md`, Outputs section: an
   amendment paragraph (2026-12-08, ADR-0005) specifying the sentinel
   representation. Verified against the supplied zip: the other nine
   governance documents remain byte-identical, and POLICY_ENGINE.md
   differs by exactly that amendment paragraph.
2. **Superseding ADR** — ADR-0005 supersedes ADR-0004's second doc-driven
   extension only; ADR-0004's BLOCKED approval stands, and ADR-0004 now
   carries a status note pointing to ADR-0005.
3. **Implementation** — only after 1 and 2.

## Files modified

- `docs/POLICY_ENGINE.md` — contract amendment paragraph.
- `docs/adr/0005-unclassified-sentinels.md` — new; `docs/adr/0004-policy-decision-core.md` — status note; `docs/adr/README.md` — index.
- `src/aegis/policy.py` — `CapabilityClass.UNCLASSIFIED`, `AuthorityTier.UNASSIGNED`; `PolicyDecision` rejects any non-DENY outcome carrying a sentinel.
- `src/aegis/engine.py` — unknown-tool and incomplete-classification branches report the sentinels (per-field for partial classifications); bundle parsing rejects rules naming a sentinel classification.
- `tests/test_engine.py`, `tests/test_policy.py` — existing tests extended (unknown-tool, missing-classification, missing-tier, classified-scale tests) plus new tests: unknown tool denied even with approval, sentinel rules rejected at bundle parse, sentinels are not L3/T3, sentinel decisions must be denials.
- `pyproject.toml`, `src/aegis/__init__.py` — version 0.2.1. `CHANGELOG.md`, `README.md` — updated.

## Commands and results

Pinned toolchain; full output in the raw run log.

- `pytest tests/ -v` — exit 0, **83 passed**.
- `ruff check src tests` — exit 0. `ruff format --check src tests` — exit 0.
- `mypy --strict src/aegis` — exit 0, no issues in 5 source files.
- `scripts/check_toolchain.sh` — exit 0.

## Gate status

All five gate items from the ruling are met: contract amended, L3/T3
surrogate replaced with UNCLASSIFIED/UNASSIGNED, sentinel-exclusion tests
added, full suite run, released as v0.2.1. Phase 1 is fully accepted;
Phase 2 may begin on Ian's authorization.
