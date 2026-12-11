# ADR-0040: Verified CI restore

Status: Accepted
Date: 2026-12-10

## Context

The CI workflow restores the pinned toolchain by building Python
3.15.3 and Bash 5.3.20 from source (ADR-0036), but the restore was
only partially deterministic. The two source archives were extracted
immediately after download with no checksum verification, although
`docs/TOOLCHAIN.md` records SHA-256 verification as part of the
Python pin's provenance; the pin check afterwards reads version
strings, which cannot establish that the downloaded bytes are the
approved bytes. The 20 Bash patches were streamed through
`curl … | patch -p0` with no `pipefail`, so a failed download could
be masked by `patch`'s exit status. Review of v1.0.3 (commit
`e6a0896`, CI green, 324 passed) scoped this as the next increment:
verified restore before use, without bundling dependency locking,
runner pinning, or packaging changes.

## Decision

1. Version: 1.0.4, from 1.0.3. No AEGIS behavior change; the changes
   are the version move and the verified CI restore in this ADR.
2. The reviewed SHA-256 digests for all 22 restore artifacts — the
   Python and Bash source archives and patches `bash53-001` through
   `bash53-020` — live in one manifest,
   `scripts/toolchain-checksums.sha256`, the single machine-readable
   source. The Bash archive digest was cross-checked against the
   local original the pinned Bash was built from; the remaining
   digests were computed from the canonical URLs the workflow itself
   fetches. The two archive digests are also recorded here for human
   review — `Python-3.15.3.tgz`:
   `c2ff884704a084b8c9ef7b63f4ab2f1c533901fad36be52cfac6835be8e6baf6`;
   `bash-5.3.tar.gz`:
   `0d5cd86965f869a26cf64f4b71be7b96f90a3ba8b3d74e27e8e9d9d5550f31ba`.
   The manifest remains the sole machine-readable source the restore
   reads, and the patch digests appear nowhere else.
3. Restore is one script, `scripts/restore_toolchain.sh`, run under
   `set -euo pipefail` with staged subcommands. `fetch` downloads
   every artifact to its own file in a fresh staging directory under
   `$RUNNER_TEMP`; nothing is streamed into `patch`, so a failed
   download is a failed step. `verify` first requires every manifest
   line to match the exact entry format — 64 hex digits, two spaces,
   one basename — so a commented-out or otherwise non-entry line
   cannot satisfy completeness while escaping digest verification;
   it then checks manifest completeness — exactly one entry for each
   expected basename, no missing, duplicate, or unexpected entries —
   and only then runs `sha256sum --check --strict` over the staged
   files. `build` verifies its staged inputs before any extraction
   or patching, so verification is unavoidable on the build path
   however it is invoked, and each `build` invocation starts from a
   fresh build directory, so an interrupted build leaves nothing for
   a later one to reuse; patches are applied from the verified
   files. CI invokes
   the single command `restore_toolchain.sh all` (fetch, then build,
   which verifies) in one step. The script preserves the Python
   `$GITHUB_PATH` update; `AEGIS_BASH` remains step-level env on the
   pin check step; the pin check still follows restore and is never
   bypassed.
4. One negative-control test, in `tests/test_production_candidate.py`,
   proves the stop: against a fixture manifest and stubbed download
   and build tools, a correct digest verifies, and one flipped digest
   makes the full restore path exit non-zero; the same test asserts
   all 22 fetches completed, the verifier's mismatch report names
   `bash53-020`, and zero calls to extraction, patching, or
   compilation were recorded, so the stop is shown to happen at the
   flipped digest rather than at any earlier failure. The existing
   build-location test is updated in place to follow the restore
   logic into the script, preserving its guarantees (builds outside
   the checkout, `runner.temp` only in a valid step context, Ruff
   scope unnarrowed), and also asserts the workflow invokes the exact
   `restore_toolchain.sh all` command before the pin check and
   carries no `continue-on-error`. The full suite goes from 324 to
   325.
5. Out of scope: pip and transitive dependency locking, runner-image
   and `actions/checkout` pinning, the question of the pinned Bash
   executing the gates, wheel/packaging verification, Finding 2
   (same-instance dispatch), and Finding 4 (release-gate
   completeness — the gate test here receives only the version
   migration to 1.0.4 and the ADR range through 0039).

## Consequences

- A tampered, corrupted, truncated, or substituted restore artifact
  now stops the workflow during restore, before the artifact is used
  and before any gate step starts; previously the same commit could
  run against different downloaded bytes on different runs.
- As in ADR-0035 through ADR-0039, the version move lands with
  implementation because the gate test asserts it; this ADR stays
  Proposed until the post-approval gate run at 1.0.4 passes, and only
  then is marked Accepted, with the changelog suite bullet updated to
  the post-approval wording. After acceptance the change is committed
  and pushed, the CI run on that push is watched and reported, and
  the manual release for v1.0.4 follows only if CI passes. The
  complete manifest is reviewed before acceptance.
- Release order: v1.0.3 is published first, targeting `e6a0896`
  explicitly, as the first stable GitHub release once publication is
  observable; v1.0.4's release follows its own CI, independently.

## Alternatives considered

- Digests inline in the workflow YAML: rejected, because two copies
  of the pin (workflow and script/test consumers) drift; the manifest
  is the single source every consumer reads.
- Verification as a separate CI step, with build steps trusting it:
  rejected, because a step boundary is a convention, not an
  enforcement — the build path itself verifies, per Decision 3.
- Adding `pipefail` to the streaming patch loop without digests:
  rejected, because it makes download failures visible but still
  cannot establish that the bytes are the approved bytes.
- Verifying with `sha256sum --check` alone: rejected, because it
  verifies the entries it is given; an omitted patch entry would
  still pass, so completeness is checked explicitly (Decision 3).
