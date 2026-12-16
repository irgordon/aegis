# ADR-0047: Pin the CI checkout action

## Status

Accepted

## Context

The CI workflow checked out the repository with a floating
tag:

```yaml
- uses: actions/checkout@v4
```

A tag is a mutable input: whatever the upstream `v4` ref
points at on the day of a run is the code that executes first
in every gate run, before the verified restore, the pin check,
or any gate. ADR-0040 deferred `actions/checkout` pinning, and
ADR-0046 closed the gate-tool slice of Finding 3; the checkout
reference is the smallest remaining mutable input in the
workflow.

## Decision

The checkout step is pinned to the exact upstream commit that
ran for v1.1.4:

```yaml
- uses: actions/checkout@11d5960a326750d5838078e36cf38b85af677262
```

Provenance. Upstream repository: `actions/checkout`. Version
label: `v4` (the commit is also the current `v4.4.0` target;
both refs resolved to this commit at inspection on
2026-12-13). Full SHA:
`11d5960a326750d5838078e36cf38b85af677262`. Establishing
record: the successful v1.1.4 `main` push CI run
[49156118588](https://github.com/irgordon/aegis/actions/runs/49156118588),
whose log shows that run downloading this revision. The
release log, not the tag's current position, is what
establishes which revision to retain, so the pin stays correct
even if the upstream tag later moves.

Updating the checkout action from here is a deliberate change:
review the new upstream revision and change the SHA in the
open, in the workflow and in the gate's expected reference
together.

**A parser joins the gate environment.** The gate's assertion
(below) inspects the workflow as YAML, and neither the
standard library nor the ADR-0046 lock contains a YAML parser.
PyYAML 6.0.4 is therefore added as the lock's thirteenth entry
and declared in `[dependency-groups].dev`, so a developer
installing the declared test dependencies can collect the
suite; `[project].dependencies` remains empty and the runtime
stays standard-library only. The wheel is
`pyyaml-6.0.4-cp315-cp315-manylinux2014_x86_64.manylinux_2_17_x86_64.manylinux_2_28_x86_64.whl`,
SHA-256
`c57e40928738c4a202852759f9e1ee2c7063429a9469ee1ac15651bbf7d69963`.
Its purpose is narrow: `yaml.safe_load` for the workflow test.
Verification followed the ADR-0046 method — the wheel was
resolved and downloaded with the pinned CPython 3.15.3, its
digest cross-checked against PyPI's published value, and the
operator independently downloaded it and matched the digest
against both PyPI and this record; its metadata declares zero
`Requires-Dist` entries, so the lock grows by exactly one
package. ADR-0046's twelve-package table stands as the
accurate record of the v1.1.4 release; this ADR records the
addition.

## Verification

- Baseline, before any edit: the six production-candidate
  tests passed on the v1.1.4 tree (6 passed in 3.68s), after
  the toolchain pin check passed.
- The existing workflow test,
  `test_ci_build_location_is_outside_the_checkout`, now parses
  the workflow as YAML, traverses `jobs.*.steps`, collects the
  `uses` values whose repository is `actions/checkout`
  (identified case-insensitively), and requires the list to
  equal exactly
  `["actions/checkout@11d5960a326750d5838078e36cf38b85af677262"]`.
  Other actions and text inside `run:` blocks are outside the
  count, and formatting is not part of the contract: within the
  same test, a quoted approved value, a name-first approved
  step, and a double-spaced approved value all pass, while
  `actions/checkout@v4`, a different SHA, and a duplicate
  checkout all fail. No new test is collected.
- The first implementation asserted the reference with a line
  regex over dash-first `uses:` lines, and showed its
  regression: against the workflow still at `@v4` it failed —
  `AssertionError: assert ['actions/checkout@v4'] ==
  ['actions/checkout@11d5960a326750d5838078e36cf38b85af677262']`
  (1 failed in 0.09s) — and after the one-line pin it passed
  (1 passed in 0.07s). A pre-review
  probe on 2026-12-14 then found the false pass this Decision's
  parser corrects: a mutant workflow adding a second,
  name-first checkout step (`uses: actions/checkout@v4`) was
  accepted by `actionlint` (exit 0), the regex saw only the
  pinned reference so the old assertion passed, and the
  corrected traversal sees both references and rejects it. All
  three outcomes were reproduced when the correction was made
  and are the regression receipt for this assertion.
- On the implementation commit, hosted `push` and
  `pull_request` CI are verified and the action-download log
  line showing the exact SHA is captured; a green conclusion
  alone does not identify the action that ran. That evidence
  belongs to the acceptance record, as with ADR-0046.

## Implementation run

At the declared version 1.1.5, after the toolchain pin check
passed: the full suite passed 374 tests in 4.10s, run in a
fresh virtual environment installed from the thirteen-entry
lock, with that environment's Ruff lint and formatting, strict
mypy, and no-comments check green, and `actionlint` clean on
the pinned workflow. The count is unchanged from v1.1.4,
because the checkout assertion was rewritten inside an
existing test and collects no new case.

## Consequences

The guarantee is narrow and is the whole claim: movement of
the upstream `v4` tag cannot change the checkout action
selected by this workflow. The checkout implementation itself
is unchanged — the pinned commit is the one the v1.1.4 gate
already ran. Runner-image identity, the JavaScript runtime on
the runner, the shell used for gate steps, and building and
testing the AEGIS wheel remain separate, open Finding 3
items.

## Acceptance

Accepted by the operator on 2026-12-16. The operator verified
the implementation head
`b2d3694ad0d86fe1f06e7a55a41f2c59624d43d5` directly before
ruling: the traversal iterates `job.get("steps", [])`, so a
job calling a reusable workflow raises no error, and the
spacing fixture preserves the probe's exact `-  uses:` form;
his local gate on that head passed 374 tests in 1.65s, with
the toolchain pin check, `actionlint`, Ruff lint and
formatting, strict mypy, and the no-comments check green.
Hosted CI on the same head passed both runs — push
[49395805913](https://github.com/irgordon/aegis/actions/runs/49395805913)
and pull request
[49395908668](https://github.com/irgordon/aegis/actions/runs/49395908668)
— and each run's Set up job log records the download of the
pinned revision, `Download action repository
'actions/checkout@11d5960a326750d5838078e36cf38b85af677262'
(SHA:11d5960a326750d5838078e36cf38b85af677262)`, at
2026-12-14T21:21:14Z (push) and 2026-12-14T21:21:45Z (pull
request). That log line, not the green conclusion, is the
proof of which checkout revision GitHub executed. The
acceptance gate run for v1.1.5, on this accepted state in a
fresh environment installed from the thirteen-entry lock,
passed 374 tests in 3.88s with the same checks green.
