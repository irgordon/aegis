# ADR-0036: v1.0.0 release, GitHub release, and CI pipeline

Status: Accepted
Date: 2026-12-10

## Context

ADR-0035 declared the Production Candidate, v1.0.0-rc1, against the
gate in ADR-0034, with every criterion holding at v0.21.1's successor.
The candidate stage separated "the gate holds" from "release." This
ADR is the release decision the candidate pointed at: move to v1.0.0
with no behavior change, re-verify the gate at the release version,
add the CI pipeline that runs the same gates on every change, and
publish a manual GitHub release. One gap was recorded at the candidate
stage: the release process had to document restore-before-pin-check,
because the pinned toolchain is absent from a fresh environment (the
recurring case is the `/usr/local/bin/python3.15` symlink dropped by a
VM replacement) and the pin check must never be bypassed.

## Decision

1. Version: 1.0.0, from 1.0.0-rc1. No behavior change except the
   version move in the distribution version, the package version, the
   README version line, and the changelog heading. The README version
   line also drops its "pre-release" wording, which would contradict
   the release.
2. Gate criteria re-verified at 1.0.0: full suite passes, pin check
   passes, version sync verified, no open ADRs (ADRs 0001 through 0035
   Accepted; this ADR is Accepted on the post-approval gate run),
   exclusive claim enforced, limitations documented, backup procedure
   documented, frozen interfaces unchanged, toolchain pins unchanged,
   and restore-before-pin-check documented (decision 3).
3. Restore before pin check: the release process documents that the
   environment is restored to the pinned toolchain first — locally by
   the restore step that recreates the `python3.15` link, in CI by
   building the pins — and the pin check is then run and must pass.
   It is never bypassed. `docs/TOOLCHAIN.md` records this, with the
   symlink case as the example.
4. CI pipeline: `.github/workflows/ci.yml` runs on push and pull
   request, on `ubuntu-24.04`. On a clean runner neither pin exists,
   and the pin check's default Bash path is the local workspace
   layout, so the restore step installs the pins rather than assuming
   the runner provides them: Python 3.15.3 and Bash 5.3.20 are built
   from the official source tarballs recorded in
   `docs/TOOLCHAIN.md`, Python placed on `PATH` as `python3.15` and
   Bash exposed through `AEGIS_BASH`. Steps then run in order: pin
   check, installation of the gate tool versions the local gates ran
   (pytest 9.2.0, ruff 0.17.6, mypy 2.4.1 — the pyproject dev group is
   unpinned, so the workflow pins them), Ruff check, Ruff format
   check, strict mypy, no-comments check, full suite. CI fails if any
   step fails, and never bypasses the pin check.
5. GitHub release: manual. After this ADR is Accepted, tag `v1.0.0`
   and publish a GitHub release whose notes are the changelog
   `[1.0.0]` entry. CI verifies; it does not publish. The release is
   performed through an authenticated channel (the GitHub connector or
   the web UI); `gh` is not authenticated in the build environment.
6. Changelog at the repository root: `docs/CHANGELOG.md` moves to
   `CHANGELOG.md`, the standard layout a GitHub release expects. Live
   references are updated with the move: the README link, the gate
   test's read path, the changelog's own ADR links, and the ADR
   status-line links to the changelog. Historical prose and past
   verification records that mention the changelog are left as the
   record of their time.
7. No new work in this ADR: no new features, no new behavior, no new
   deferred items. Any work after v1.0.0 requires a new ADR.

## Consequences

- Because the updated gate test asserts the release version, the
  version move lands with this ADR's implementation, as in ADR-0035;
  this ADR stays Proposed until the post-approval gate run at 1.0.0
  passes, and only then is marked Accepted, with the changelog suite
  bullet updated to the post-approval wording.
- The gate test in `tests/test_production_candidate.py` is updated in
  place: version sync at 1.0.0 across the distribution version, the
  package version, the README, and the `[1.0.0]` changelog heading at
  its new root location; ADRs 0001 through 0035 all Accepted (this ADR
  correctly outside the range while Proposed); and the wiki's v1.0.0
  release statement. The criteria a test cannot assert are established
  by the gate sequence around it, as in ADR-0035.
- The CI workflow cannot be executed from the build environment.
  Local verification runs the identical gate steps locally, and this
  ADR's acceptance rests on that run. The first real CI run, on the
  push that lands the workflow, is itself part of the verification:
  if it fails, the fix is a new change on the record, not a silent
  edit. The no-comments checker scans Python and shell sources only,
  so it does not enforce the workflow file's comment-free form; the
  workflow is written without comments regardless.
- After acceptance, the implementation is pushed and the CI result is
  reported; then the manual release (decision 5) is performed. A CI
  failure on that push does not retroactively change this ADR's
  acceptance, which rests on the local gate run; it is reported and
  fixed forward on the record.

## Alternatives considered

- Rely on `actions/setup-python` for Python 3.15.3: rejected, because
  the pin is exact and the action's manifest cannot be relied on to
  carry exactly 3.15.3; a newer 3.15.x would fail the pin check, by
  design. Building from the recorded source tarballs is the
  deterministic restore.
- Let CI use the runner's Bash and skip the Bash pin: rejected,
  because that is bypassing the pin check in substance. The workflow
  builds Bash 5.3.20 and points `AEGIS_BASH` at it.
- Keep the changelog under `docs/`: rejected, because the release
  layout expects the changelog at the root, and the move's reference
  updates are mechanical.
- Automate the GitHub release in CI: rejected, because the release is
  a human decision point after acceptance; CI's role is verification.
