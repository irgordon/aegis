# ADR-0046: Verified CI gate-tool install

## Status

Accepted

## Context

ADR-0040 made the CI toolchain restore verified and expressly
deferred "pip and transitive dependency locking." The workflow's
gate-tool step installed the gates' own tools on trust:

```yaml
python3.15 -m pip install --upgrade pip
python3.15 -m pip install pytest==9.2.0 ruff==0.17.6 mypy==2.4.1
```

pip itself was upgraded with no version constraint, the three
tools were pinned by version only, no wheel hashes were
supplied, and every transitive version was left to the resolver
at run time. The bytes that execute the gates were therefore
never verified — the remaining confirmed gap in Finding 3
addressed by this ADR. Two nearby changes do not address it:
adding wheel entries to `scripts/toolchain-checksums.sha256`
would break that manifest's deliberate 22-entry completeness
check, and adding Python or Bash executable hashes to the
version checker would require an agreed reference build, which
is a separate guarantee.

## Decision

1. **No pip upgrade; a fresh isolated environment.** The
   workflow no longer runs `pip install --upgrade pip`. After
   the pin check it creates a fresh virtual environment under
   the runner temp directory with the verified interpreter
   (`python3.15 -m venv "$RUNNER_TEMP/gate-venv"`), installs
   the lock with that environment's Python and its
   ensurepip-bootstrapped pip, and runs every subsequent gate
   with the same venv Python. Installing into the restored
   prefix instead would not isolate the gates: the bare
   interpreter still sees the user site, and pip can report a
   requirement already satisfied by a visible distribution
   without ever checking its wheel against the lock. A venv
   excludes the user site structurally
   (`site.ENABLE_USER_SITE` is false inside it), so the only
   distributions the install and the gates can see are the ones
   the verified install placed there.
2. **One committed lock.** `scripts/ci-gate-requirements.txt`
   carries the three gate tools and their complete dependency
   set for the supported Linux runner and Python 3.15 — twelve
   packages, each pinned by exact version and the SHA-256 of its
   approved wheel.
3. **pip verifies before installing.** The install step is
   `python3.15 -m pip install --require-hashes
   --only-binary=:all: --no-cache-dir -r
   scripts/ci-gate-requirements.txt`. A missing hash, a
   mismatched artifact, or an unavailable compatible wheel stops
   the installation, and therefore the workflow, before any gate
   tool runs. No source builds are permitted on this path.

## Wheel provenance

The dependency set was resolved before implementation, as the
ruling required: `pip download --only-binary=:all:` with the
pinned CPython 3.15.3 interpreter on Linux x86_64 produced
twelve binary wheels and no source distributions, so no
dependency had to return for a scope decision. Each downloaded
wheel's SHA-256 was then cross-checked against the digest PyPI
publishes for the same file; twelve of twelve matched. The lock
records the verified result:

| Package | Version | Wheel SHA-256 |
| --- | --- | --- |
| pytest | 9.2.0 | `07acdcf88ec174f907dc01af70bf52d49b014bbab03faeeade31c96b18c2e588` |
| ruff | 0.17.6 | `aa3b08254a732acba246891089a152c47c5733dc36b8ecb76ce8602f8326e5e4` |
| mypy | 2.4.1 | `a2d4a51db92059eecc2c33b2a5194b28585ebfd917292c015fe87a77dbff6cd2` |
| ast-serialize | 0.13.1 | `121e1d08d58b75c15491cc3003609cbad71ac2b0016043c36d30a6b2032b6605` |
| iniconfig | 2.3.1 | `9121e2c1fdb355232495be3194c8dfe87ccc2d5dee45947b78e68f499790d7a7` |
| librt | 0.17.0 | `dfbee84c9e0bf961781e45201e1ad110dc4e85d9ad3bad266193300d61f842ef` |
| mypy-extensions | 1.2.0 | `993e7a20aa5671eb41a7132cf555af30062da99729601601b9a8382b11cae768` |
| packaging | 26.4 | `81383611a09c1bc0b08b76e0fd5829d7c6824c65b27a6aee339da133f4233ea2` |
| pathspec | 1.1.1 | `a00ce642f577bf7f473932318056212bc4f8bfdf53128c78bbd5af0b9b20b189` |
| pluggy | 1.7.0 | `7dd7b0d8832ba3cb632c306926ded123429211b83641b35dc5c41ad2d34f9bec` |
| pygments | 2.21.0 | `2363c69b61c4a97c838da3b130dcd6468f4848992b21a82f2a63ec34377137d9` |
| typing-extensions | 4.16.0 | `481caa481374e813c1b176ada14e97f1f67a4539ce9cfeb3f350d78d6370c2e8` |

Updating a gate tool from here is a deliberate change: resolve
and download the new set the same way, cross-check every digest
against PyPI's published value, and edit the lock in the open.

## Verification

- The committed lock was installed end to end into a clean
  target with the pinned interpreter before the gate run;
  pytest 9.2.0, Ruff 0.17.6, and mypy 2.4.1 all executed from
  that target at their pinned versions. The workflow's own
  shape was proven the same way: a venv created with the
  pinned interpreter reported `ENABLE_USER_SITE: False`,
  accepted the locked install, and ran all three tools at
  their pinned versions.
- `test_ci_gate_install_verifies_wheel_bytes` exercises the
  real pip install against a local wheel fixture with the
  network disabled (`--no-index`, local `--find-links`, clean
  `--target` per run): the approved bytes install; different
  bytes under the same package name and version fail with
  pip's hash-mismatch error; an exact version with no digest
  fails hash-required mode.
- `test_ci_gate_tool_install_is_locked_and_precedes_the_gates`
  asserts the wiring the fixture cannot: the workflow contains
  exactly one install, with `--require-hashes`,
  `--only-binary=:all:`, `--no-cache-dir`, and the committed
  lock, positioned before the first gate-tool command, and no
  `--upgrade pip` anywhere; and it asserts interpreter
  selection — the venv is created from the restored interpreter
  before the install, the bare `python3.15` appears nowhere
  else in the workflow, and the install and all five gate steps
  invoke the venv Python. A green CI run alone cannot prove a
  mismatch would stop the workflow; these two tests together
  are the proof offered.

## Implementation run

At the declared version 1.1.4, after the toolchain pin check
passed: the full suite passed 374 tests in 5.03s (372 prior,
plus the two tests named above), with Ruff lint and formatting,
strict mypy, and the no-comments check green. The fixture cases
were additionally prototyped outside the suite before the test
was written; pip's observed errors were the hash-mismatch error
for different bytes and the hash-required error for a missing
digest, and the suite asserts on those messages. The first
implementation installed into the restored prefix; review
required the fresh isolated environment of Decision 1, the
workflow and the wiring assertion were revised accordingly,
and the gate was re-run in full on the revised tree with the
result above.

## Acceptance

Accepted by the operator on 2026-12-13, on the corrected
nine-file diff the operator supplied. The operator
independently downloaded all twelve wheels in the lock,
matched every SHA-256 against both the lock and the provenance
table above, and checked the wheels' dependency metadata for
Linux x86_64 with CPython 3.15.3 — every applicable dependency
was present at a satisfying version. The operator's own gate
run passed 374 tests in 1.74s on Python 3.15.3 and Bash
5.3.20, with Ruff lint and formatting, strict mypy, and the
no-comments check green. The acceptance run on the accepted
state is recorded in the changelog. Hosted Linux CI had not
run at acceptance and is not part of this acceptance.

## Consequences

The claim this ADR supports is precise: CI verifies the
approved wheel bytes for every gate-tool dependency before
installation, and verification failure prevents the gates from
starting. Runner-image identity, `actions/checkout` pinning,
which Bash executes the gates, and building and testing the
AEGIS wheel itself are unchanged and remain open Finding 3
items, as does reproducible toolchain binary output.

During review, YAML parsing caught invalid quoting around the interpreter
in the six install and gate commands. Each command now uses a YAML block
scalar. The pip fixture uses a separate install target for each outcome.
The release gate checks the README links to the changelog and wiki, which
carry the version and status details.
