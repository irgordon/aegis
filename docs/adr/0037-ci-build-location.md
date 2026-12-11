# ADR-0037: CI build location

Status: Accepted
Date: 2026-12-10

## Context

ADR-0036 added the CI pipeline and was Accepted on the local gate run
at v1.0.0 (321 passed). The first real CI run, on the push of the
release commit `b93e6e7` (run 48678355664), failed: checkout, both
source-build restore steps, the pin check, and gate-tool installation
succeeded, but the Ruff check step failed and the remaining steps
(Ruff format, strict mypy, no-comments, full suite) were skipped, so
they are unverified by CI rather than failed. The restore design
worked on a clean runner; the failure was in the workflow's layout.
The workflow extracted and built the Python and Bash sources inside
the checkout and installed them under the checkout's `tools/`
directory, so Ruff, scanning from the repository root, also scanned
the Python source distribution and the installed Python library.
Locally the tool trees live outside the repository, so the local gate
never sees them. ADR-0036's acceptance stands: it rests on the local
gate run by its own terms. v1.0.0 was never released on GitHub, and no
`v1.0.0` tag exists.

## Decision

1. Version: 1.0.1, from 1.0.0. No behavior change; the changes are the
   version move and the CI location fix in this ADR.
2. Build and install locations move out of the checkout to the
   runner's temp directory: extraction and builds run there, installs
   go to `$RUNNER_TEMP/tools/python-3.15.3` and
   `$RUNNER_TEMP/tools/bash-5.3.20`, `AEGIS_BASH` (set from the
   `runner.temp` context) points at the built Bash, and the PATH entry
   points at the built Python. Nothing in the workflow names the
   workspace. Same steps, same order, same versions, same pins, same
   gate tools.
3. No narrowing of the Ruff scope: the Ruff step stays the bare
   `python3.15 -m ruff check`, with no exclusions in CI or in Ruff
   configuration and no explicit paths. Ruff still scans the whole
   repository tree; the tree no longer contains a Python source
   distribution.
4. Restore before pin check still holds: the same source builds, in
   the new location, precede the pin check, which is never bypassed.
5. The manual GitHub release is for v1.0.1, after CI passes on the
   fix commit. v1.0.0 stands Accepted but unreleased, superseded by
   1.0.1 before release; v1.0.1 becomes the first GitHub release. CI
   does not publish.

## Consequences

- One regression test, `test_ci_build_location_is_outside_the_checkout`
  in `tests/test_production_candidate.py`, locks the fix: the workflow
  text contains no `github.workspace` or `GITHUB_WORKSPACE`, uses
  `runner.temp` and `RUNNER_TEMP`, keeps the Ruff step bare, and
  contains no `--exclude`. The release gate test is updated in place
  to 1.0.1 with the ADR range extended to 0001 through 0036 (this ADR
  correctly outside while Proposed). The full suite goes from 321 to
  322.
- As in ADR-0035 and ADR-0036, the version move lands with
  implementation because the gate test asserts it; this ADR stays
  Proposed until the post-approval gate run at 1.0.1 passes, and only
  then is marked Accepted, with the changelog suite bullet updated to
  the post-approval wording. After acceptance the fix is committed and
  pushed, and the CI run on that push is watched and reported; the
  manual release for v1.0.1 follows only if CI passes.
- `docs/TOOLCHAIN.md` needs no change: it describes the restore
  mechanism (source build, `AEGIS_BASH`), not the install path; the
  workflow file is the source of truth for location.

## Alternatives considered

- Exclude the build trees in Ruff configuration or pass explicit
  paths to the Ruff step: rejected, because either makes CI a weaker
  gate than the local one; the defect was the tree's contents, not
  Ruff's scope.
- Build inside the checkout but clean up before the gate steps:
  rejected, because it keeps the pollution one forgotten cleanup away
  from recurring and diverges from the local layout, where the tools
  are simply outside the repository.
- Re-release v1.0.0 from a fixed workflow on the same commit: rejected,
  because the released version must be the version whose own commit
  passed CI; a patch version is the honest vehicle for a CI-only fix.
