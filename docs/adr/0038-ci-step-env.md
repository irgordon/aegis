# ADR-0038: CI step env

Status: Accepted
Date: 2026-12-10

## Context

ADR-0037 moved the CI builds and installs out of the checkout to the
runner's temp directory and was Accepted on the local gate run at
v1.0.1 (322 passed). Its first CI run, on the push of the fix commit
`890a771` (run 48680373213), failed at startup: the run was created and
completed in the same second with conclusion failure and zero jobs —
no step ran. The workflow was invalid before any job could be created
because it set `AEGIS_BASH` from the `runner.temp` context in the
job-level `env:` block; the `runner` context is available at step
level, not job level. The run blocks' use of `$RUNNER_TEMP` is
unaffected: it is a default shell variable present in every step, not
a context expression. ADR-0037's acceptance stands — it rests on the
local gate run — and its build-location fix is neither confirmed nor
refuted by that run; CI verified nothing in it. v1.0.1 was never
released on GitHub, and no `v1.0.1` tag exists. This is the second
CI-only failure in a row, both from workflow authoring, neither from
the gates or the restore design.

## Decision

1. Version: 1.0.2, from 1.0.1. No behavior change; the changes are the
   version move and the CI env fix in this ADR.
2. Drop the job-level `env:` block. Set `AEGIS_BASH` as step-level
   `env:` on the Pin check step alone, the one step that consumes it,
   with the value `${{ runner.temp }}/tools/bash-5.3.20/bin/bash`,
   where the `runner` context is valid. No other step changes: same
   steps, same order, same versions, same pins, same gate tools, same
   build location in the runner's temp directory.
3. No narrowing of the Ruff scope: the Ruff step stays the bare
   `python3.15 -m ruff check`, with no exclusions anywhere. Ruff still
   scans the whole repository tree.
4. Restore before pin check still holds: the same source builds in
   the runner's temp directory precede the pin check, which is never
   bypassed.
5. The manual GitHub release is for v1.0.2, after CI passes on the
   fix commit. v1.0.0 and v1.0.1 stand Accepted but unreleased,
   superseded before release; v1.0.2 becomes the first GitHub
   release. CI does not publish.

## Consequences

- The CI location test in `tests/test_production_candidate.py` is
  extended in place: alongside the ADR-0037 assertions, it now asserts
  the workflow carries no `runner.temp` before the `steps:` block and
  exactly one `runner.temp` occurrence overall, inside the Pin check
  step. No new test; the full suite stays at 322. The release gate
  test is updated in place to 1.0.2 with the ADR range extended to
  0001 through 0037 (this ADR correctly outside while Proposed).
- As in ADR-0035 through ADR-0037, the version move lands with
  implementation because the gate test asserts it; this ADR stays
  Proposed until the post-approval gate run at 1.0.2 passes, and only
  then is marked Accepted, with the changelog suite bullet updated to
  the post-approval wording. After acceptance the fix is committed and
  pushed, and the CI run on that push is watched and reported; the
  manual release for v1.0.2 follows only if CI passes.
- `docs/TOOLCHAIN.md` needs no change: it describes the restore
  mechanism, not env scope; the workflow file is the source of truth.

## Alternatives considered

- Append `AEGIS_BASH` to `$GITHUB_ENV` in the Bash restore step:
  rejected, because it spreads the wiring across steps for no benefit;
  the pin check is the only consumer, so the value belongs on that
  step.
- Set `AEGIS_BASH` at step level on every step: rejected, because no
  other step reads it; unused env is noise and widens the surface the
  regression test must describe.
- Hardcode the runner temp path: rejected, because the path is the
  runner's to choose; the `runner.temp` context exists precisely to
  name it where it is valid.
