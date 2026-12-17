# Changelog

All notable changes to AEGIS are recorded here. Versions start at v0.0.0 and increment on each iteration.

## [1.1.5] - 2026-12-13

- Pinned the CI checkout action to an exact commit (part of Finding 3): the workflow's checkout step now uses `actions/checkout@11d5960a326750d5838078e36cf38b85af677262` instead of the floating `actions/checkout@v4`. The pinned commit is the revision the successful v1.1.4 `main` CI run (49156118588) actually downloaded; at inspection, the upstream `v4` and `v4.4.0` refs both resolved to it, and the release log establishes which revision to retain even if the upstream tag later moves. The guarantee is narrow: movement of the upstream `v4` tag cannot change the checkout action this workflow selects. Future updates review and change the SHA explicitly. The existing workflow test now parses the workflow as YAML, inspects the `uses` of actual steps, and requires exactly that one pinned checkout reference, so a floating tag, a different commit, or a second checkout fails the gate in any formatting. For that parsing, PyYAML 6.0.4 joins the CI lock as a thirteenth, test-only wheel (SHA-256 `c57e40928738c4a202852759f9e1ee2c7063429a9469ee1ac15651bbf7d69963`) and is declared in the development dependency group; the project's runtime dependencies remain empty. Runner-image identity, the JavaScript runtime on the runner, which Bash executes the gates, and building and testing the AEGIS wheel remain open Finding 3 items. [ADR-0047](docs/adr/0047-pin-ci-checkout-action.md) The acceptance gate run for v1.1.5 passed 374 tests.

## [1.1.4] - 2026-12-13

- Verified the Python packages installed for the CI gates (part of Finding 3): the workflow no longer upgrades pip or installs the gate tools by bare version pins. CI creates a fresh virtual environment under the runner temp directory with the verified interpreter — so the user site is structurally excluded and no already-visible distribution can satisfy a requirement without verification — and installs pytest 9.2.0, Ruff 0.17.6, and mypy 2.4.1, and their complete dependency set for the supported Linux runner and Python 3.15, from the committed lock `scripts/ci-gate-requirements.txt` using pip's own verifier (`--require-hashes --only-binary=:all:`, cache disabled); every gate then runs with that environment's Python. The lock pins all twelve packages by exact version and the SHA-256 of the approved wheel: the three tools plus ast-serialize 0.13.1, iniconfig 2.3.1, librt 0.17.0, mypy-extensions 1.2.0, packaging 26.4, pathspec 1.1.1, pluggy 1.7.0, pygments 2.21.0, and typing-extensions 4.16.0. The digests were obtained by resolving and downloading the set with the pinned CPython 3.15.3 interpreter on Linux x86_64 and cross-checking each downloaded wheel's SHA-256 against the digest PyPI publishes for the same file — twelve of twelve matched. A missing hash, a mismatched artifact, or an unavailable compatible wheel stops the install before any gate tool runs. Tests in `tests/test_production_candidate.py` exercise the real pip install against a local wheel fixture with the network disabled: the approved bytes install, different bytes under the same name and version fail the digest check, and an exact version without a digest fails hash-required mode; a wiring assertion requires the workflow to invoke the locked install before its first gate-tool command. Runner-image identity, checkout-action pinning, which Bash executes the gates, and building and testing the AEGIS wheel remain open Finding 3 items. Acceptance run for ADR-0046: the full suite passed 374 tests on Python 3.15.3 and Bash 5.3.20, with ruff lint and formatting, strict mypy, and the no-comments check green. [ADR-0046](docs/adr/0046-verified-ci-gate-tool-install.md)

## [1.1.3] - 2026-12-12

- Restored the four subordinate governance documents the release tree referenced but omitted (Finding 6): `docs/governance/AUTHORITY_GOVERNANCE.md`, `BOUNDARY_GOVERNANCE.md`, `ESCALATION_GOVERNANCE.md`, and `FEATURE_GOVERNANCE.md`. Git history held no copy; the candidate text came from three matching external copies per document (the operator's supplied originals, the unharnessed reference snapshot, and the v1.0.0 archive snapshot), byte-identical across all three, and was adopted by operator approval recorded in ADR-0045. AUTHORITY (SHA-256 `8b8005dd264d5d93157ba191c0bbe296860c70dffe4672e83e8b2471846729ac`) and BOUNDARY (`226000d1b14bddcca0b1ef2e60d382db46c55f99a17d0e322aa9fba35275fd8d`) are restored byte-for-byte. ESCALATION is adopted with BLOCKED added as the fifth authority outcome, as Architecture §5 and ADR-0004 already assign (adopted SHA-256 `7901f9c1570dfb2e002c5407df879b2bdd34dc1ee3471dd6f5ec963235cd5078`); FEATURE is adopted with its constitution locator corrected to `docs/GOVERNANCE.md` (adopted SHA-256 `9fb1b2a63e8a22dd1104d7cc1ea72b6ef108cf5a44008f22a167d6cd60c8da8b`). `docs/GOVERNANCE.md` retains constitutional precedence; the restored documents govern within their delegated subjects. The release gate now verifies the four files against these literal adopted digests from repository bytes alone, and ADR-0045 enters the release-gate inventory as Accepted. Acceptance run for ADR-0045: the full suite passed 372 tests on Python 3.15.3 and Bash 5.3.20, with ruff lint and formatting, strict mypy, and the no-comments check green. [ADR-0045](docs/adr/0045-governance-document-restoration.md)

## [1.1.2] - 2026-12-12

- Closed the release-gate ADR completeness gap (Finding 4): the release gate no longer discovers ADR files by glob and numeric range. It compares the Markdown filenames in `docs/adr/` against a reviewed literal filename-to-status inventory (excluding exactly `README.md` and `0000-template.md`), reports missing and unexpected names, verifies each file's `# ADR-NNNN:` heading carries the number in its filename, and parses the declared status — the leading word of the document's single structural declaration, a `Status:` line or a `## Status` section, with fenced code examples ignored — instead of accepting a mention of "Accepted" anywhere in the head. Expected statuses: 0001–0040 Accepted, 0041 Proposed (the operator's design ADR, present and Proposed by design), 0042–0044 Accepted. A regression test copies the ADR directory, verifies the intact copy passes the same inventory helper the gate uses, and requires the copy with `0039-publication-durability.md` removed to be rejected naming that file; the released gate accepted such an incomplete copy with no assertion. Acceptance run for ADR-0044: the full suite passed 372 tests on Python 3.15.3 and Bash 5.3.20, with ruff lint and formatting, strict mypy, and the no-comments check green. [ADR-0044](docs/adr/0044-release-gate-adr-inventory.md)

## [1.1.1] - 2026-12-11

- Made first publication of an evidence record atomic, closing the same-store-instance concurrent dispatch gap (Finding 2): `FileSystemEvidenceStore.put` now publishes by hard link instead of `os.replace`, keeping the ADR-0039 order (sync the store root, write and fsync the temporary file in the shard, link it to the final name, remove the temporary name, sync the shard), so exactly one caller can win the link for a new record and at most one caller receives `STORED` — a winner whose temporary cleanup or shard sync fails receives `STORAGE_FAILURE` instead — and every other caller observes the existing-record result: `ALREADY_PRESENT` for identical bytes after the shard and root syncs, `INTEGRITY_CONFLICT` for differing bytes, with the winning file preserved. Any other link, cleanup, or sync failure follows the existing `STORAGE_FAILURE` path; publication never falls back to `os.replace`. The guarantee belongs to one open store instance, including when several boundaries share it: concurrent provider-free dispatches of the same operation now produce at most one mediator invocation, and the duplicate returns `UNKNOWN` without invoking the mediator. Provider-backed claims, retry semantics, the `EvidenceStore` protocol, and the `PutResult` vocabulary are unchanged. A storage test coordinates two publishers inside the publish step and boundary tests dispatch one prepared operation simultaneously on one boundary and across two boundaries sharing the store; all three fail if publication is reverted to `os.replace`. The release gate test was migrated in place to 1.1.1 with ADRs 0001–0040. The acceptance gate passed with the full suite at 371 tests in 1.74s on Python 3.15.3 and Bash 5.3.20, with ruff lint and formatting, strict mypy, and the no-comments check green. [ADR-0043](docs/adr/0043-atomic-first-publication.md)

## [1.1.0] - 2026-12-11

- Implemented protected dependency changes, the first protected-change rule, from the approved ADR-0041 design: a policy bundle may configure `protected_actions` (additive and optional; bundles without it behave exactly as before; the loader rejects unsupported fields and multiple rules for one path), and a pure detector in `src/aegis/boundary_detector.py` compares the parsed `[project].dependencies` of the checked and proposed bytes as a set — equal sets are ordinary (description-only edits, reordering, comments and formatting), differing sets are protected, and anything unestablishable (missing or unreadable target, malformed TOML, malformed dependency value, a `dependencies` set declared `dynamic`) is indeterminate and denies, fail closed, with the reason recorded. The decision core applies the rule alongside tool, tier, and scope requirements: an ordinary ALLOW cannot override a missing protected approval, and a protected approval cannot widen scope or override a denial or prohibition. Inspection runs only after policy and path authority are established, so a prohibited or out-of-scope request triggers no repository read. Elevation reuses the approval workflow with the artifact bound to the exact change — rule identity, path, and the SHA-256 digests of the checked and proposed bytes — the escalation presented to the human binds the same assessment including the dependency delta and the target identity captured at inspection (a same-byte replacement after approval fails validation as an escalation mismatch), and a generic approval without that binding fails validation as `protected_mismatch`. Before any assessed write executes — ordinary or protected — the mediator revalidates under an exclusive repository lock (re-read, target identity, checked digest, proposed digest, detector re-run) and stops with the file intact when the target changed or was replaced after inspection; the guard's prevention holds among writers that honor the repository lock, which in the supported profile is every writer, since all writes go through the mediator. The assessment is recorded as its own evidence record linked to the decision record, so a successful write does not invalidate its own reconciliation handle, and reconciliation of an approval-bound operation recovers the original binding by re-deriving the approval-bound decision, so a proven commit reaches the caller and a different operation's handle is rejected; approval records carry the protected binding when one was presented, and no existing record field changes meaning. Detector tests in `tests/test_boundary_detector.py` and integration tests in `tests/test_protected_dependency_changes.py` cover the distinction through the public boundary, the mediator guard, escalation binding, inspection ordering, and reconciliation after a successful write. The release gate test was migrated in place to 1.1.0 with ADRs 0001–0040. [ADR-0042](docs/adr/0042-implement-protected-dependency-changes.md)

- T2 reconciliation reports the provider's proof for the original approved handle. A historical binding only permits lookup. Re-execution requires fresh authorization. Both bundle constructors validate protected paths and rule IDs, and the loader rejects explicit null for `protected_actions`.

- ADR-0042 accepted after the post-approval v1.1.0 gate on Python 3.15.3 and Bash 5.3.20. All 367 tests passed, with zero failures or skips. All six lifecycle trace steps passed. [Implementation CI](https://github.com/irgordon/aegis/actions/runs/48924172437)

## [1.0.4] - 2026-12-10

- Made the CI toolchain restore verified: `scripts/restore_toolchain.sh` now downloads the Python 3.15.3 and Bash 5.3.20 source archives and all 20 Bash patches to files in a fresh staging directory under the runner temp directory, checks the manifest `scripts/toolchain-checksums.sha256` for completeness (exactly one entry per expected artifact), verifies every artifact with `sha256sum --check --strict`, and only then extracts, patches, and builds — verification is part of the build path itself, and patches are applied from verified files instead of being streamed from `curl`, so a failed download or a wrong digest stops the workflow during restore, before the artifact is used and before any gate starts. The pin check still follows restore and is never bypassed. No behavior change. One negative-control test in `tests/test_production_candidate.py` proves a flipped digest blocks the restore with zero extraction, patching, or compilation calls, and the build-location test was updated in place to follow the restore logic into the script. The release gate test was migrated in place to 1.0.4 with ADRs 0001–0039. [ADR-0040](docs/adr/0040-verified-ci-restore.md)
- Post-approval full suite on pinned Python 3.15.3 and Bash 5.3.20 at the declared version, after the toolchain pin check passed: 325 passed, 0 failed, 0 skipped in 1.66 seconds. The v1.0.3 baseline was 324 passed, 0 failed, 0 skipped. Ruff check, ruff format check, strict mypy, and the no-comments check all passed.

## [1.0.3] - 2026-12-10

- Fixed evidence publication durability: publishing a record now syncs the store root after ensuring the shard directory exists and before writing the file, and the identical-bytes path completes both the shard and root syncs, closing the gap where a power loss could lose a newly created shard — and its record — after a `STORED` or `ALREADY_PRESENT` receipt. The publication order is: ensure the shard directory exists, sync the store root, write/flush/fsync the temporary file, `os.replace()` onto the final path, sync the shard directory. A sync failure returns `STORAGE_FAILURE` with the failed directory identified in the diagnostic and the underlying error preserved; no gate-opening receipt is returned unless every sync completed. The guarantee applies beneath an already durably established store root. v1.0.2 is the verified baseline (CI green at `cc37f50`); no public v1.0.2 release or tag was visible at verification. Two tests added in `tests/test_storage.py` cover root sync failure on first shard use and for an identical existing record, and the ADR-0029 fault injector was retargeted at the shard directory with its assertions retained. The release gate test was migrated in place to 1.0.3 with ADRs 0001–0038. [ADR-0039](docs/adr/0039-publication-durability.md)
- Post-approval full suite on pinned Python 3.15.3 and Bash 5.3.20 at the declared version, after the toolchain pin check passed: 324 passed, 0 failed, 0 skipped in 1.36 seconds. The v1.0.2 baseline was 322 passed, 0 failed, 0 skipped. Ruff check, ruff format check, strict mypy, and the no-comments check all passed.

## [1.0.2] - 2026-12-10

- Fixed the CI workflow env scope: `AEGIS_BASH` is now set as step-level `env:` on the Pin check step alone, after v1.0.1's CI run failed at startup with zero jobs because the value was set from the `runner.temp` context in the job-level `env:` block, where that context is not available; no step ran in that run. Same steps, order, versions, pins, gate tools, and runner-temp build location; no gate narrowed and the pin check is still never bypassed. v1.0.1 was Accepted on its local gate run but was not released on GitHub and has no tag; v1.0.2 supersedes it before release and is the first GitHub release, published manually after CI passes on this commit. No behavior change. The CI location test in `tests/test_production_candidate.py` was extended in place to assert `runner.temp` appears only within a step, and the release gate test was updated in place to 1.0.2 with ADRs 0001–0037. [ADR-0038](docs/adr/0038-ci-step-env.md)
- Post-approval full suite on pinned Python 3.15.3 and Bash 5.3.20 at the declared version, after the toolchain pin check passed: 322 passed, 0 failed, 0 skipped in 1.18 seconds. The v1.0.1 baseline was 322 passed, 0 failed, 0 skipped. Ruff check, ruff format check, strict mypy, and the no-comments check all passed.

## [1.0.1] - 2026-12-10

- Fixed the CI build location: the workflow now extracts, builds, and installs the pinned toolchain (Python 3.15.3, Bash 5.3.20) under the runner's temp directory instead of inside the checkout, after v1.0.0's first CI run failed at the Ruff check because the in-checkout Python source tree entered Ruff's scan; the remaining CI gates were skipped, not failed. Same steps, order, versions, pins, and gate tools; no gate narrowed and the pin check is still never bypassed. v1.0.0 was Accepted on its local gate run but was not released on GitHub and has no tag; v1.0.1 supersedes it before release and is the first GitHub release, published manually after CI passes on this commit. No behavior change. One regression test in `tests/test_production_candidate.py` locks the build location, and the release gate test was updated in place to 1.0.1 with ADRs 0001–0036. [ADR-0037](docs/adr/0037-ci-build-location.md)
- Post-approval full suite on pinned Python 3.15.3 and Bash 5.3.20 at the declared version, after the toolchain pin check passed: 322 passed, 0 failed, 0 skipped in 1.31 seconds. The v1.0.0 baseline was 321 passed, 0 failed, 0 skipped. Ruff check, ruff format check, strict mypy, and the no-comments check all passed.

## [1.0.0] - 2026-12-10

- Released v1.0.0, a version move from v1.0.0-rc1 with no behavior change, against the ADR-0034 gate re-verified at the release version: ADRs 0001 through 0035 all Accepted, the supported deployment profile closed, the exclusive claim enforced, the limitations and backup procedure documented, the frozen interfaces and toolchain pins unchanged, the full suite passing, and version sync verified. Added the CI pipeline (`.github/workflows/ci.yml`), which runs the same gates on push and pull request on Ubuntu 24.04, restoring the pinned toolchain — Python 3.15.3 and Bash 5.3.20 built from the official source tarballs, with `AEGIS_BASH` pointing at the built Bash — before the pin check, which is never bypassed. `docs/TOOLCHAIN.md` documents restore-before-pin-check, with the dropped `python3.15` symlink after a VM replacement as the recurring local case. The changelog moved from `docs/CHANGELOG.md` to the repository root, with live references updated. The release gate test in `tests/test_production_candidate.py` was updated in place to assert v1.0.0 and ADRs 0001–0035. The GitHub release is manual, after ADR-0036 is Accepted, with these notes. [ADR-0036](docs/adr/0036-v1-0-0-release.md)
- Post-approval full suite on pinned Python 3.15.3 and Bash 5.3.20 at the declared version, after the toolchain pin check passed: 321 passed, 0 failed, 0 skipped in 1.39 seconds. The v1.0.0-rc1 baseline was 321 passed, 0 failed, 0 skipped. Ruff check, ruff format check, strict mypy, and the no-comments check all passed.

## [1.0.0-rc1] - 2026-12-10

- Declared the Production Candidate, v1.0.0-rc1, against the gate defined in ADR-0034: ADRs 0001 through 0034 all Accepted, the supported deployment profile closed, the exclusive claim enforced, the profile limitations and backup procedure documented, the frozen interfaces and toolchain pins unchanged, the full suite passing, and version sync verified. A Production Candidate is a candidate for v1.0.0, not the production release: v1.0.0 is not yet released and requires final verification and a separate approval. No behavior change and no new work; any work after Production Candidate requires a new ADR. One test in `tests/test_production_candidate.py` asserts the gate criteria a test can assert: version sync at 1.0.0-rc1, ADRs 0001–0034 Accepted, and the wiki Production Candidate statement. [ADR-0035](docs/adr/0035-production-candidate.md)
- Post-approval full suite on pinned Python 3.15.3 and Bash 5.3.20 at the declared version, after the toolchain pin check passed: 321 passed, 0 failed, 0 skipped in 1.31 seconds. The v0.21.1 baseline was 320 passed, 0 failed, 0 skipped. Ruff check, ruff format check, strict mypy, and the no-comments check all passed.

## [0.21.1] - 2026-12-10

- Closed the supported deployment profile and defined the Production Candidate gate. ADR-0032 and ADR-0033 together constitute the complete profile for v0.21.0, every deferred item from the profile is judged (exclusive claim built; signing, checkpoint backend, crash reconciliation, and rollback execution documented limitations), and Production Candidate can be declared only when the gate criteria in ADR-0034 all hold: full suite passing, version sync verified, no open ADRs, exclusive claim enforced, limitations and backup procedure documented, frozen interfaces unchanged, and toolchain pins unchanged. ADR-0034 defines the gate only; it does not start or authorize Production Candidate. One test in `tests/test_profile_closure.py` locks the closure documentation against drift. Documentation only, no behavior change. [ADR-0034](docs/adr/0034-profile-closure-and-production-candidate-gate.md)
- Post-sync full suite on pinned Python 3.15.3 and Bash 5.3.20, after the toolchain pin check passed: 320 passed, 0 failed, 0 skipped in 1.33 seconds. The v0.21.0 baseline was 319 passed, 0 failed, 0 skipped. Ruff check, ruff format check, strict mypy, and the no-comments check all passed.

## [0.21.0] - 2026-12-10

- Enforced the deployment profile's single-writer term: `FileSystemEvidenceStore` now takes an exclusive `flock` claim on a sibling `.lock` file when opened and holds it until `close()`; a second open of the same store fails closed with `ValueError("store already in use")`, a crash leaves no stale lock, and `put`/`get` after close raise `ValueError("store is closed")`. The store also supports use as a context manager; the `EvidenceStore` protocol is unchanged. Three tests in `tests/test_exclusive_claim.py` prove the claim, crash release through a subprocess, and the sibling lock location. Six existing tests in `tests/test_approval.py` and `tests/test_execution_evidence.py` were updated to close a store before opening another on the same path, with no assertion changes. ADR-0033 also records the profile's three documented limitations: no checkpoint backend, no automatic crash reconciliation (operator procedure stated in the ADR), and no automatic rollback execution. [ADR-0033](docs/adr/0033-filesystem-exclusive-claim.md)
- Post-sync full suite on pinned Python 3.15.3 and Bash 5.3.20, after the toolchain pin check passed: 319 passed, 0 failed, 0 skipped in 1.38 seconds. The v0.20.2 baseline was 316 passed, 0 failed, 0 skipped. Ruff check, ruff format check, strict mypy, and the no-comments check all passed.

## [0.20.2] - 2026-12-10

- Declared the supported deployment profile: Ubuntu 24.04 with the pinned toolchain, a single local operator who owns the store, the policy bundles, and approvals, a local POSIX filesystem store with no concurrent writers, no network surface, and a stdlib-only runtime. The boundary run path, store `put`/`get`, the mediator, the bundle and evidence record formats, and the FSM contract are frozen for this profile. Backup is a filesystem copy of the store directory while no writer is active; recovery is restore plus hash verification. Unsigned bundles with computed content-hash integrity are the declared supported mode; signing is a documented limitation of this profile, not a blocker. `docs/POLICY_DISTRIBUTION.md` is corrected to match: its invalid-signature fail-closed language is replaced with the computed-hash requirement. Three tests in `tests/test_profile.py` prove the behavioral facts: no network imports, the computed-hash guarantee (an unsigned bundle loads and evaluates; tampered content changes the computed hash), and backup/restore with tamper detection. No source or behavior changes. [ADR-0032](docs/adr/0032-supported-deployment-profile.md)
- Post-sync full suite on pinned Python 3.15.3 and Bash 5.3.20, after the toolchain pin check passed: 316 passed, 0 failed, 0 skipped in 1.20 seconds. The v0.20.1 baseline was 313 passed, 0 failed, 0 skipped. Ruff check, ruff format check, strict mypy, and the no-comments check all passed.

## [0.20.1] - 2026-12-10

- Named the one supported local workflow for End-to-End Integration — the approved local task with mediated execution and blocked recovery — and added its demonstration: one test runs the whole chain in one place, from human-approved task scope through an approved ALLOW execution with decision, approval, intent, execution, and outcome evidence, then a BLOCKED request in the same run with its decision persisted and no execution, then a fresh run with a new run_id and operation ID that re-attempts the blocked action and executes it, with the blocked record still retrievable by ID. No behavior change. [ADR-0031](docs/adr/0031-supported-local-workflow.md)
- Post-sync full suite on pinned Python 3.15.3 and Bash 5.3.20, after the toolchain pin check passed: 313 passed, 0 failed, 0 skipped in 1.02 seconds. The v0.20.0 baseline was 312 passed, 0 failed, 0 skipped. Ruff check, ruff format check, strict mypy, and the no-comments check all passed.

## [0.20.0] - 2026-12-10

- The boundary now persists the decision record for every evaluated non-ALLOW outcome — BLOCKED, DENIED, and PENDING, including a PENDING decision with a malformed approval artifact — before returning the result, and reports the write in `decision_put`. On `STORAGE_FAILURE` the decision is returned with the failed receipt, and the orchestrator contract names the operator stop duty for an unpersisted decision. Recovery from a blocked run is a fresh run with a new run_id and operation ID; BLOCKED stays terminal and no BLOCKED to RUNNING transition is created. Four existing approval tests were updated to the new receipt semantics: `decision_put` present and committed, the remaining receipts still `None`. The name `test_pending_boundary_rejects_malformed_approval_before_io` is read as before approval, intent, and execution IO, not before decision record IO. [ADR-0030](docs/adr/0030-blocked-decision-persistence.md)
- Post-sync full suite on pinned Python 3.15.3 and Bash 5.3.20, after the toolchain pin check passed: 312 passed, 0 failed, 0 skipped in 1.22 seconds. The v0.19.0 baseline was 307 passed, 0 failed, 0 skipped. Ruff check, ruff format check, strict mypy, and the no-comments check all passed.

## [0.19.0] - 2026-12-09

- `put()` on an existing record with identical bytes now syncs the parent directory before returning `ALREADY_PRESENT`. If the sync fails, `put()` returns `STORAGE_FAILURE`, so an already-present receipt again implies the directory sync that ADR-0007's definition of a committed record requires. A visible but unconfirmed record is left in place, and a caller retry attempts the sync again. [ADR-0029](docs/adr/0029-evidence-durability.md)
- Post-sync full suite on pinned Python 3.15.3 and Bash 5.3.20, after the toolchain pin check passed: 307 passed, 0 failed, 0 skipped in 0.82 seconds. The v0.18.0 baseline was 305 passed, 0 failed, 0 skipped. Ruff check, ruff format check, strict mypy, and the no-comments check all passed.

## [0.18.0] - 2026-12-09

- A whitespace-only safer-path rationale now leaves an otherwise eligible L2/T1 request pending without approval, just as an absent rationale does. Loaded and directly constructed rules use the same predicate. Padding around substantive text is preserved in the bundle and allow reason. [ADR-0028](docs/adr/0028-blank-safer-path-rationale.md)
- Post-sync full suite on pinned Python 3.15.3 and Bash 5.3.20, after verifying the interpreter checksum, pytest 9.2.0 wheel checksum, and all 89 installed pytest payload files: 305 passed, 0 failed, 0 skipped in 0.37 seconds. The v0.17.0 baseline was 301 passed, 0 failed, 0 skipped.

## [0.17.0] - 2026-12-09

- Added reporting-only derivation of all five human-attention measures from caller-supplied audit observations in a rolling 30-day UTC window. Each measure reports its distinct eligible sample count and sufficiency. Missing measurements and undersized samples produce no value for the affected measure.
- Escalation precision requires both a genuine authority requirement and a changed outcome. Recovery efficiency reports separate median cost and elapsed seconds. [ADR-0027](docs/adr/0027-human-attention-metrics.md)
- Post-sync full suite on pinned Python 3.15.3 and Bash 5.3.20, after verifying the interpreter checksum, pytest 9.2.0 wheel checksum, and all 89 installed pytest payload files: 301 passed, 0 failed, 0 skipped in 0.37 seconds. The v0.16.0 baseline was 294 passed, 0 failed, 0 skipped.

## [0.16.0] - 2026-12-09

- Added orchestrator-side suspension for confirmed T2 expiry. The caller’s durable checkpoint store must atomically guard the state-only update against a newer receipt, state, or escalation. Replay context, evidence references, and extension fields are preserved.
- The helper reports `SUSPENDED` only on confirmed persistence or authoritative readback, `PENDING` for an unexpired pending observation, and `DECLINED` when proof is unavailable or stale. Duplicate delivery performs no additional write. [ADR-0026](docs/adr/0026-suspend-expired-escalation.md)
- Post-sync full suite on pinned Python 3.15.3 and Bash 5.3.20, after verifying the interpreter checksum, pytest 9.2.0 wheel checksum, and all 89 installed pytest payload files: 294 passed, 0 failed, 0 skipped in 0.36 seconds. The v0.15.0 baseline was 289 passed, 0 failed, 0 skipped.

## [0.15.0] - 2026-12-09

- Added `is_escalation_expired()` to determine the suspend-and-preserve default from explicit UTC observations. A qualifying gateway receipt exactly at the deadline is timely, even when evaluated later. Evaluation exactly at the deadline leaves the window open. Confirmed absence and late receipt cause expiry only after the deadline. An unavailable receipt source requires the caller to stop. This check performs no FSM transition and preserves escalation IDs. [ADR-0025](docs/adr/0025-escalation-expiry-determination.md)
- Post-sync full suite on pinned Python 3.15.3 and Bash 5.3.20, after verifying the interpreter checksum, pytest 9.2.0 wheel checksum, and all 89 installed pytest payload files: 289 passed, 0 failed, 0 skipped in 0.36 seconds. The v0.14.0 baseline was 281 passed, 0 failed, 0 skipped.

## [0.14.0] - 2026-12-09

- Escalation assembly now requires a valid UTC date and time with uppercase `T`, seconds, optional 1–6 fractional digits, and an explicit `Z` or `+00:00` suffix. Missing or invalid deadlines raise `ValueError` naming `deadline`. Historical timestamps remain valid, and accepted spellings retain their original escalation IDs. [ADR-0024](docs/adr/0024-escalation-deadline-format.md)
- Post-sync full suite on pinned Python 3.15.3 and Bash 5.3.20, after verifying the interpreter checksum, pytest 9.2.0 wheel checksum, and all 89 installed pytest payload files: 281 passed, 0 failed, 0 skipped in 0.41 seconds. This matches the v0.13.0 baseline. Two existing tests were extended, adding no collected cases.

## [0.13.0] - 2026-12-09

- **Boundary API change.** Supply trusted `recovery_facts` instead of `budget_exhausted`. The boundary derives exhaustion from inclusive cost, time, and per-signature attempt limits, explicit lack of progress after an attempt, failed or unknown integrity, or observed duplicate side-effect risk. Malformed measurements stop authorization.
- Initial dispatch can omit observations. On explicit retry, missing observations mean unknown integrity and exhaust recovery. Available budget still requires the existing retry proof and exclusive claim before I/O. [ADR-0023](docs/adr/0023-recovery-budget-exhaustion.md)
- Post-sync full suite on pinned Python 3.15.3 and Bash 5.3.20, after verifying the interpreter checksum, pytest 9.2.0 wheel checksum, and all 89 installed pytest payload files: 281 passed, 0 failed, 0 skipped in 0.34 seconds. The v0.12.0 baseline was 273 passed, 0 failed, 0 skipped.

## [0.12.0] - 2026-12-09

- Added `ExecutionBoundary.prepare_raw()` for decoded requests. Valid input returns the parsed request and its prepared operation ID. A deliberate parser rejection returns a denial and an independent evidence-store receipt. Internal errors still propagate.
- Malformed-request evidence records the parse stage, denied status, field path, and reason. Raw arguments are excluded. A storage failure is reported on the receipt and the request remains denied. Direct parser calls retain their `ValueError` contract. [ADR-0022](docs/adr/0022-raw-request-denials.md)
- Post-sync full suite on pinned Python 3.15.3 and Bash 5.3.20, after verifying the interpreter checksum, pytest 9.2.0 wheel checksum, and all 89 installed pytest payload files: 273 passed, 0 failed, 0 skipped in 0.33 seconds. The v0.11.1 baseline was 269 passed, 0 failed, 0 skipped.

## [0.11.1] - 2026-12-09

- Omitting `bundle` or explicitly passing `None` to `ExecutionBoundary` now raises `ValueError("missing active bundle")` at construction. Previously omission raised `TypeError`, while explicit `None` failed later during evaluation. Existing positional calls and valid bundles with empty rule lists retain their behavior. [ADR-0021](docs/adr/0021-active-bundle-presence.md)
- Post-sync full suite on pinned Python 3.15.3 and Bash 5.3.20, after verifying the interpreter checksum, pytest 9.2.0 wheel checksum, and all 89 installed pytest payload files: 269 passed, 0 failed, 0 skipped in 0.32 seconds. The v0.11.0 baseline was 267 passed, 0 failed, 0 skipped.

## [0.11.0] - 2026-12-09

- **Breaking for callers supplying extra fields.** `PolicyBundle.from_dict()` now rejects the entire input with `ValueError` if the bundle, any tool rule, or the recovery budget contains an unknown key. The error identifies the location and key. Remove informational metadata from the payload. Valid policies retain their existing hashes and decisions. [ADR-0020](docs/adr/0020-strict-policy-fields.md)
- Post-sync full suite on pinned Python 3.15.3 and Bash 5.3.20, after verifying the interpreter, pytest 9.2.0 wheel, and all 89 installed pytest payload files: 267 passed, 0 failed, 0 skipped in 0.35 seconds. The v0.10.0 baseline was 264 passed, 0 failed, 0 skipped.

## [0.10.0] - 2026-12-09

- Unknown mediator completion. Callers must first retain the ID issued by `ExecutionBoundary.prepare()`, then pass it explicitly to dispatch, reconciliation, or retry. A missing ID or mismatched repository, request, decision, or effective scope is rejected.
- Dispatch records bound intent before mediator I/O. An unconfirmed intent returns `UNKNOWN` and reports that this call did not invoke the mediator. A possible partial write, including an error after truncation, requires proof to resolve. Reads reconcile to hash and byte size only.
- Added the claim and lookup provider interface. Without a provider, initial dispatch can proceed with confirmed intent, but callers must serialize presentations of the same ID. The filesystem backend has no exclusive claim or durable replay guarantee. The boundary never silently retries. Explicit retry requires positive proof and an exclusive claim. Rollback execution is deferred. [ADR-0019](docs/adr/0019-unknown-mediator-completion.md)
- The affected and adjacent suites passed all 123 cases on pinned Python 3.15.3 and Bash 5.3.20 with verified pytest 9.2.0. The provider tests exercise protocol behavior with real temporary repository files.
- Full suite before version sync, after the toolchain and checksum checks: 264 passed, 0 failed, 0 skipped in 0.32 seconds. The verified v0.9.3 baseline was 253 passed.
- Full suite after verifying the v0.10.0 version sync, Python 3.15.3 and Bash 5.3.20 pins, interpreter and pytest 9.2.0 wheel checksums, and all 89 installed pytest payload files: 264 passed, 0 failed, 0 skipped in 0.30 seconds.

## [0.9.3] - 2026-12-09

- Both recovery limits, `max_cumulative_cost` and `max_elapsed_seconds`, must be finite and nonnegative. NaN, either infinity, and negative finite values raise `ValueError`. Zero and negative zero are valid.
- `PolicyBundle.from_dict()` now raises `TypeError` for a supplied nonnumeric limit. Earlier versions raised `ValueError`. Direct construction, both replace APIs, and trusted pickle restoration use the same `RecoveryBudget` checks. [ADR-0018](docs/adr/0018-finite-recovery-limits.md)
- Both limit keys were already required in v0.9.2. Omitting either still raises `ValueError`.
- Full suite after version sync, toolchain pin checks, and interpreter and pytest checksum verification (Python 3.15.3, Bash 5.3.20, pytest 9.2.0): 253 passed, 0 failed, 0 skipped in 0.25 seconds. The verified v0.9.2 baseline was 236 passed, 0 failed, 0 skipped.

## [0.9.2] - 2026-12-09

- Approval artifacts share structural validation across dictionary parsing, direct construction, replacement, and trusted restoration. The wire format uses ISO-8601 strings. Direct callers supply aware datetimes, with `None` allowed for expiration. Validation also accepts valid legacy string timestamps in existing objects.
- A pending request with malformed approval data or evaluation time returns `MALFORMED` before approval-driven reevaluation, repository mediation, or evidence writes.
- Approval evidence IDs are **not stable across the v0.9.1 → v0.9.2 boundary**. Schema 2 converts issuance, non-null expiration, and evaluation time to UTC and writes `YYYY-MM-DDTHH:MM:SS.ffffffZ`, always preserving six microsecond digits. Equivalent timestamp spellings now produce the same new ID for otherwise identical records. Existing evidence is readable by its original ID. [ADR-0017](docs/adr/0017-approval-parsing-parity.md)
- Full suite after version sync and toolchain verification (Python 3.15.3, Bash 5.3.20, pytest 9.2.0): 236 passed, 0 failed, 0 skipped in 0.24 seconds. The verified v0.9.1 baseline was 216 passed, 0 failed, 0 skipped.

## [0.9.1] - 2026-12-09

- Policy bundles own their rules and expose a read-only mapping. Assigning through `bundle.rules[tool]` raises `TypeError`. Issue a new ID and version and construct a new bundle for changed rules.
- As in v0.9.0, `PolicyBundle.from_dict(data)` requires `data["rules"]` to be a list of rule objects and raises `ValueError` for a keyed mapping. The direct `PolicyBundle(...)` constructor accepts a mapping of tool names to `ToolRule` objects.
- AEGIS computes the policy hash after freezing the bundle and uses that provenance directly for decisions, escalations, and evidence. Rule keys must match their declared tool names. [ADR-0016](docs/adr/0016-immutable-policy-bundles.md)
- Full suite after the toolchain check and checksum verification of the Python 3.15.3 executable and reused pytest 9.2.0 installation — 216 passed, 0 failed, 0 skipped in 0.25 seconds. Bash 5.3.20 passed its pin check.

## [0.9.0] - 2026-12-09

- Failure Containment begins with required evidence at the public execution boundary. Pass an evidence store as the third argument to `ExecutionBoundary`. Existing two-argument callers must supply this argument.
- Direct and elevated allows require a confirmed decision record. Elevated allows also require the validated approval record. Missing storage, an integrity conflict, or a receipt for a different record stops mediation. The result preserves the policy decision and identifies which evidence write failed.
- The boundary records each mediation result after the attempt. If that write fails, the caller receives the actual execution result and a separate storage outcome. The boundary executes the repository operation only once per attempt. [ADR-0015](docs/adr/0015-failure-containment.md)
- Full test suite on Python 3.15.2 — 213 passed, 0 failed, 0 skipped in 0.20 seconds.
- Baseline before ADR-0016 on pinned Python 3.15.3 and Bash 5.3.20 — 213 passed, 0 failed, 0 skipped in 0.22 seconds.

## [0.8.3] - 2026-12-09

- Added a [code wiki](wiki/README.md) describing AEGIS classes, key methods, module variables, and functions, with links to their source modules.
- Documented the requirement to update the wiki in the same change as the code it describes.

## [0.8.2] - 2026-12-09

- Combined two repository mediator branches that return `TARGET_CONFLICT`, resolving Ruff warning `SIM114` while preserving the existing error mapping.
- Ruff lint and formatting checks passed across `src` and `tests`. All 29 mediator and execution-evidence tests passed.
- Full test suite on Python 3.15.2 — 205 passed, 0 failed, 0 skipped.

## [0.8.1] - 2026-12-09

- Escalations verify the displayed request and policy provenance. Approval validation rebuilds the escalation against current policy. Outstanding approvals require fresh human approval.
- Repository operations open files relative to verified directory descriptors. Create-only authority uses exclusive creation and modify-only authority requires an existing file.
- Decision evidence schema 3 records task scope and validates request identity. Execution evidence verifies the full parent decision and the decision carried by the mediator result. Existing stored records remain readable.

See [ADR-0014](docs/adr/0014-approval-execution-binding.md).

## [0.8.0] - 2026-12-08

Human Elevation — the roadmap's Human Elevation outcome. Implements ADR-0013, which resolved the phase's fifteen stop conditions before implementation. Approval is external authority: AEGIS validates and consumes it, and never manufactures, infers, or self-grants it. **Stated limitation:** no signature scheme is implemented, so validation establishes structural validity and binding consistency — a content structure alone does not establish that the named approver issued the artifact.

### Added

- `aegis.escalation` — pure assembly of the complete nine-field T2 escalation (INV-019 / API_SPEC) from request, decision, bundle, and an explicit deadline input; every field derived from facts, missing sources fail closed, non-pending decisions rejected. The assembled escalation carries a content-derived `escalation_id` binding fingerprint, scope, and all nine fields. The budget-exhausted pending path's recommendation states the exhaustion fact (keyed on the engine's normative reason).
- `aegis.approval` — the immutable approval artifact (strictly parsed: identifier, exact request fingerprint, escalation ID, approver identity, authorization source, disposition, approval scope, issuance, optional expiration — non-expiring artifacts are permitted because the binding is to one exact fingerprint) and `validate_approval()`: a twelve-status taxonomy (`VALID` is the only approval fact; missing, malformed, denied, expired, not-yet-valid, revoked, fingerprint/escalation/scope mismatches, scope-exceeds, unauthorized source all default to no approval). Validation takes an explicit evaluation time — no component reads an ambient clock, and the engine still receives only a boolean fact. Revocation is supplied as an explicit set of revoked identifiers. Approval scope must be a subset of task scope (never trimmed into validity); execution under approval uses the intersection, so an approval narrower than the task scope executes only what was approved. A denial disposition can never become a fact.
- Approval evidence: a third record family (`record_kind: "approval"`, schema `"1"`) binding the artifact, its validation status, the evaluation time, and the reevaluation outcome — new immutable records through the existing store; no decision or execution record is edited.
- Boundary coordination: `ExecutionBoundary.execute()` accepts approval data with its escalation and evaluation time, validates **before any repository access**, reevaluates under the *current* bundle only on a valid fact, and mediates with the narrowed scope. The boundary's former bare `approved` flag is removed — a validated artifact is now the only route by which approval reaches the engine through the boundary. The result carries the structured `approval_validation`.

### Preserved

T3 remains denied with an otherwise valid approval; time passing alone never produces approval (INV-020); replay protection is the fingerprint binding (`replay_token` included) — use-count enforcement is a stated non-goal of this release (ADR-0013 §10). No FSM changes: a reevaluation ALLOW is a decision outcome, not the reserved APPROVED state. Stdlib-only, TCB, and no-comment policies hold; 11 new tests (204 total).

## [0.7.0] - 2026-12-08

Evidence completion — execution results (the execution-result portion of the roadmap's Evidence Record outcome). Implements ADR-0012, which resolved the phase's ten stop conditions before implementation. Human approval references remain deferred to Human Elevation; nothing here invents an approval artifact.

### Added

- `aegis.execution_evidence` — a second, separate evidence record family (`record_kind: "execution"`, its own schema version `"1"`; decision schemas v1 and v2 are untouched and remain valid). An execution record binds the parent decision `record_id`, the exact `request_fingerprint`, the bound `task_scope_id`, the decision outcome, and the mediator's structured result. Decision records are never edited; execution evidence is a new record.
- The four execution situations are distinctly represented: not invoked (non-ALLOW decision; execution fields null), mediation rejection (mediator status verbatim), execution failure (`execution_failure`), and executed (with content hash and byte size). `status`, `path`, `content_hash`, and `size` are stable fields; `detail` is preserved verbatim as diagnostic text, explicitly not a stable field.
- Read content is never recorded — only its hash and byte count.
- Fail-closed construction: the fingerprint is recomputed from the decision record's stored projection and must match the decision's; an execution result is present exactly when the decision allowed; tool mismatches are rejected. (The fingerprint computation now lives in `aegis.evidence.fingerprint_for_projection`, shared by the engine and execution evidence so both recompute it identically.)
- `record_execution()` coordinates construction with persistence through the existing `EvidenceStore` — generalized via a `StoredRecord` protocol (record_id + canonical bytes) so both evidence families use the one storage path. A storage failure is returned as an outcome alongside the record; it never claims the execution was rolled back. Construction is deterministic and persistence idempotent, as with decision records.
- 9 new tests: bound evidence for create/write/read, read-content exclusion, rejection-vs-failure and non-ALLOW distinctions, identifier sensitivity to every bound field, mismatched-input rejection, idempotency, storage-failure honesty, and a hand-built schema-v1 decision record verifying as valid in the store.

### Not in this phase

No approval references or acquisition, no escalation assembly, no HITL, no FSM changes, no policy reevaluation, no signing, no chaining beyond the explicit parent binding, no mediator semantic changes, no retry/failure-containment behavior.

## [0.6.0] - 2026-12-08

Boundary Enforcement (the roadmap's v0.4.0 outcome, delivered as v0.6.0 per ADR-0009). Implements ADR-0011, which resolved the phase's eight stop conditions before implementation.

### Added

- `aegis.boundary.ExecutionBoundary` — the single public execution boundary. Constructed with a policy bundle and a repository root, it owns its mediator (never exposed), evaluates each request with the decision core, and invokes mediation only on an ALLOW decision. `BoundaryResult` carries the decision and, when mediation ran, the execution result. The boundary reinterprets no policy, acquires no approval, and performs no filesystem access itself.
- A defined public API: `aegis/__init__.py` now exports exactly the boundary and the types needed to use it (`ExecutionBoundary`, `BoundaryResult`, `ToolCallRequest`, `PolicyBundle`, `TaskScope`, `PolicyDecision`, `ExecutionResult`, `ExecutionStatus`). The mediator and engine are internal composition modules — still importable for internal use and testing, with no signature changes, but not public execution surface.
- Architectural enforcement (ADR-0011 §§4–5): the trusted computing base is exactly two modules — `aegis.mediator` (repository operations) and `aegis.storage` (evidence persistence). AST-based architecture tests fail the build if any other module imports `os`/`shutil`/`subprocess` or calls a filesystem primitive, if the public surface changes, or if the boundary exposes its mediator. ADR-0011 states the limit honestly: this is an architecture-and-contract guarantee for application code, not a sandbox against malicious in-process code.
- Reads are enforced through the boundary on the same terms as writes (ADR-0011 §1): read authority is scope-governed, so reads are repository-affecting for this release.
- 9 new tests: every supported operation executing through the boundary, denied/pending requests never reaching execution, missing/insufficient scope and traversal/symlink failures through the boundary, the TCB scan (negative-probed against a module using `os` + `open`), and the public-surface assertions.

### Not in this phase

No approval acquisition, HITL escalation, FSM changes, or execution-result evidence completion — those remain their own roadmap milestones.

## [0.5.1] - 2026-12-08

Phase 4B contract correction, per Ian's gate ruling. ADR-0010 is amended in place (dated amendment section); no policy outcome changes.

### Changed

- **The authorization projection binds the entire request.** `replay_token` is the eleventh projection field (absent = explicit `null`), so two requests differing only by replay token have different fingerprints. The domain prefix stays `aegis:request-fingerprint:v1\n` — v0.5.0 was never finally accepted and no fingerprint crossed a durable compatibility boundary.
- **Evidence records are now schema version 2.** The stored request object is the eleven-field projection, so fingerprints remain recomputable from committed records. Schema v1's field set is not silently altered: the version field distinguishes the schemas, and ADR-0006 carries a dated amendment recording the change. All other record fields are unchanged.
- **Mediator taxonomy is normative and reordered** (ADR-0010 amendment): `UNSUPPORTED_TOOL` and `INVALID_PARAMS` are contract outcomes. Parameter-schema validation (missing/non-string `path`, missing/non-string write `content`, parameters outside the operation schema) now runs as `INVALID_PARAMS` after `UNSUPPORTED_TOOL` and before `PATH_INVALID`, and before any repository access.
- Focused tests added: replay-token-only differences change the fingerprint (engine), are rejected by the mediator as `FINGERPRINT_MISMATCH`, and are stored/recomputed correctly in evidence records, including explicit-null handling.

## [0.5.0] - 2026-12-08

Phase 4 — Authority Contract completion and Repository Mediation (the roadmap's v0.3.0 outcome, delivered as v0.5.0 per ADR-0009). Implements ADR-0010 §§1–6 exactly; contracts were accepted in Phase 4A before implementation.

### Added

- **Exact request binding (ADR-0010 §§1–2).** `aegis.api.build_projection` / `authorization_projection` define the single canonical request projection (ten fields, absent optionals as null), shared by evidence construction and fingerprint generation so the two cannot drift. `aegis.engine.request_fingerprint()` computes `sha256:` over the domain-prefixed canonical projection; `PolicyDecision` now requires a valid `request_fingerprint` and carries an optional `task_scope_id`. `evaluate()` populates both, and fails closed on non-JSON parameters. No policy outcome changed.
- **Task scope (ADR-0010 §§3–5).** `aegis.scope`: strict `TaskScope` parsing (scope/task/authorization-source identity, per-path `read`/`create`/`modify` permissions, duplicates and unknown fields rejected), and `normalize_repo_path` — repository-relative POSIX paths only, exact case-sensitive matching, no globbing or inheritance. `evaluate()` binds the scope only when its `task_id` matches the request's; scope never changes an outcome.
- **Repository Mediator (ADR-0010 §6).** `aegis.mediator.RepositoryMediator` — the sole repository-affecting path, supporting `repo.read_file`, `repo.write_file`, and `repo.create_file` beneath a configured root. Checks run in the normative order (NOT_ALLOWED → FINGERPRINT_MISMATCH → SCOPE_MISSING → SCOPE_MISMATCH → PATH_INVALID → PATH_NOT_AUTHORIZED → CONTAINMENT_VIOLATION → TARGET_CONFLICT → EXECUTION_FAILURE), with two implementation-level additions in the same taxonomy: `UNSUPPORTED_TOOL` for an ALLOW decision naming a non-repository tool, and `INVALID_PARAMS` for a write missing string content. Create-versus-modify is enforced by target existence; symlink escapes are containment violations; content is written exactly as requested, never altered. Results carry the normalized path, content hash, and size (content for reads) for later evidence completion.
- 51 new tests: fingerprint correctness and recompute-from-record equivalence, scope parsing/normalization, scope binding, and the mediator's full check-order matrix including swapped-request rejection, symlink escape, and permission separation.

### Not in this phase

No approval acquisition (approval facts binding to the fingerprint are specified for the elevation phase), no evidence creation inside the mediator, no FSM changes, no boundary-detection detectors (the roadmap's Boundary Enforcement milestone is next in sequence).

## [0.4.1] - 2026-12-08

Repository-wide source policy cleanup (ADR-0008). No contract or runtime behavior changes.

### Changed

- All implementation comments removed from Python source, tests, and shell scripts. Rationale lives in the ADRs and this changelog, per ADR-0008; the decisions the comments pointed at were already recorded there (ADR-0003, ADR-0005, ADR-0007) and were not transcribed.
- Docstrings retained only where they define a contract — parameters, return behavior, exceptions, invariants, security boundaries (including the integrity-not-authenticity boundary in `aegis.evidence`). Narrating docstrings and all test-module docstrings were removed.
- All four inline `type: ignore` suppressions replaced with structural fixes: an explicitly typed `rule()` test helper, a typed `RECOVERY_BUDGET` constant, a return annotation on `record_for()`, and a typed `__setattr__` call in the immutability test. No suppression comments remain.
- ADR-0008: comments leave executable source.

### Added

- `scripts/check_no_comments.py` — a deterministic check, run with the verification gates, that rejects comment tokens in Python files (tokenizer-based, so strings and docstrings are never flagged) and comment lines in shell scripts and TOML. Allowlist is limited to mechanically required syntax: line-1 shebangs and Python encoding declarations. Negative-tested: a planted comment fails the check with its location.

## [0.4.0] - 2026-12-08

Phase 3 — evidence persistence (local filesystem backend).

### Added

- `aegis.storage` — the `EvidenceStore` protocol, separate from concrete backends, with explicit outcomes for every operation: `stored`, `already_present`, `not_found`, `invalid_record`, `integrity_conflict`, `storage_failure`. OS-level failures are captured into outcomes with detail, never raised.
- `FileSystemEvidenceStore` — a stdlib-only, append-only local backend. Identifier-to-path mapping is derived from validated identifier hex only (`<root>/<hex[0:2]>/<hex[2:]>.json`); malformed identifiers are rejected before any path is formed, so traversal is impossible.
- Verified writes and reads: the backend checks a record's identifier against its canonical bytes before accepting a write, and recomputes the hash after every read. Identical rewrites are idempotent (`already_present`, no rewrite); different bytes under an existing identifier fail closed as `integrity_conflict` and are never overwritten. There is no update-in-place operation.
- Atomic publication: temp file in the target directory, fsync, `os.replace`, directory fsync. A crash before the replace leaves only a temp file, which reads ignore; a partial committed record is impossible. ADR-0007 defines what "committed" guarantees and the single-writer assumption.
- ADR-0007: evidence persistence — resolving, before implementation, the key-to-path mapping, atomic-write/durability semantics, existing-vs-conflicting behavior, read-time corruption handling, the error taxonomy, and the ruling that persistence outcomes are operational results, **not** evidence records.
- 18 storage tests: exact-byte storage, idempotency, verified reads, traversal-shaped identifiers, tampered record objects, conflicting bytes, corrupted reads, abandoned temp files, and storage failure as an outcome.
- `aegis.evidence` docstring now states the semantic boundary explicitly: the identifier provides content integrity and deterministic identity — not authenticity, authorship, or a signature.

### Not in this phase

No HITL elevation or escalation assembly, no approval acquisition, no policy reevaluation, no execution, no FSM changes, no record chaining, no signing or authenticity claims, no retention/replication/remote storage — per the Phase 3 boundaries.

## [0.3.0] - 2026-12-08

Phase 2 — evidence recording (creation only; persistence is a later phase).

### Added

- `aegis.evidence` — `build_record()`: a pure transformation from a completed policy decision and its request to an immutable `EvidenceRecord`. No I/O, no clocks, no global state; evidence creation is separate from evidence persistence.
- Record contract (ADR-0006, resolving the Phase 2 stop conditions before implementation): mandatory fields are the request identity and parameters, the decision (outcome, classification, applicable rule, recovery budget state), the complete six-field policy provenance, and the decision's reason stored separately as `explanation` — gateway facts and explanations remain separate (INV-015).
- Canonical serialization defined before identifiers: sorted-key JSON, no whitespace, UTF-8, no NaN/Infinity; non-JSON parameter values fail closed at construction. `record_id` is `sha256:` plus the hex SHA-256 of the canonical form — content-addressed, deterministic, and itself the integrity hash.
- Pre-classification denials are recordable with the distinction preserved: `classification_status` is `pre_classification` and the class/tier fields carry the ADR-0005 sentinels as-is, never rewritten to classified values. T0 and T1 decisions are recorded, including the safer-path rationale.
- ADR-0006: evidence record contract — fields, canonicalization, identifiers.
- 19 evidence tests: completeness, provenance preservation, determinism, canonicalization (parameter key order is irrelevant), content-binding (any field change changes the ID), pre-classification distinction, immutability, and fail-closed parameter rejection.

### Not in this phase

No T2 escalation assembly, no approval acquisition, no persistence, no mediation or execution, no FSM changes — per the Phase 2 boundaries. Fields the docs associate with records but the decision core does not produce (execution result, options considered, elevation reference) are not fabricated; per ADR-0006 they arrive with their phases as new records (INV-016).

## [0.2.1] - 2026-12-08

Contract correction required by Ian's Phase 1 ruling. Denial behavior is unchanged; the decision record is now semantically accurate.

### Changed

- Unknown-tool and incompletely classified decisions no longer report L3/T3. They report the typed sentinels `CapabilityClass.UNCLASSIFIED` and `AuthorityTier.UNASSIGNED` (per-field where a classification is partial), because L3 and T3 have defined policy meanings and an unknown tool is unclassified, not classified at the most restrictive values.
- `PolicyDecision` construction enforces the sentinel rule: a decision carrying either sentinel must be a denial.
- Policy bundle parsing rejects any rule that names a sentinel as its classification: sentinels never match a policy rule.

### Added

- ADR-0005: unknown-tool decisions are UNCLASSIFIED/UNASSIGNED, superseding ADR-0004's second doc-driven extension. ADR-0004's BLOCKED extension was approved and stands.
- Contract amendment in `docs/POLICY_ENGINE.md` (Outputs): the sentinel representation for decisions produced before successful policy classification.
- Tests proving the sentinels cannot enter ordinary rule evaluation (bundle parse rejects them, classified scales exclude them) and cannot appear on a non-denial decision.

## [0.2.0] - 2026-12-08

Phase 1 — the policy decision core. Externally observable decision behavior, hence a minor version increment.

### Added

- `aegis.engine` — `evaluate()`: a deterministic, side-effect-free policy decision function over the Phase 0 typed inputs, plus `PolicyBundle.from_dict` (malformed policy data rejected at parse) and `ToolRule`.
- Decision rules, in evaluation order: unknown tool denied; missing classification denied; T3 denied even with approval; budget exhausted returns BLOCKED when no T2 decision exists and PENDING when one does; a presented approval fact allows; L0/L1 allow at T0/T1; L2 allows only via the policy-defined safer path (T1 with recorded rationale); L3 approvable and remaining T2 cases pend. Approval is an input fact; there is no deadline input, so time cannot grant authority (INV-020).
- ADR-0004: policy decision core semantics, including two doc-driven extensions flagged for review — `DecisionOutcome.BLOCKED` (stated in POLICY_ENGINE's Recovery Budgets section) and unknown-tool decisions reporting L3/T3 in the decision record.
- Decision-table tests: the full capability-class × authority-tier matrix, boundary cases, malformed policy rejection, and default-deny behavior. 78 tests total.

### Not in this phase

Repository mediation, tool execution, evidence persistence, and the HITL workflow remain unbuilt, per the Phase 1 boundaries. The POLICY_ENGINE test requirements owned by those phases (T1 decision recorded; T2 escalation contains all nine contract fields) are tracked as open in `docs/verification/phase1-verification.md`.

## [0.1.1] - 2026-12-08

### Added

- ADR-0003: FSM reserved states. The seven documented transitions are the complete allowed-transition table; APPROVED, FAILED, and CANCELED are reserved states with no legal ingress or egress, SUSPENDED is non-resumable, and every absent transition fails closed. Missing transitions will be resolved only by an ADR plus an approved contract amendment, before any code change.

No behavior change: `aegis.fsm` and its tests stand as built in v0.1.0; only the module docstring now cites the ruling.

## [0.1.0] - 2026-12-08

Phase 0 — foundations and contracts. No enforcement behavior yet.

### Added

- Project skeleton: `pyproject.toml` (Python 3.15, runtime dependencies: none) and the `src/aegis/` package.
- `aegis.api` — the API_SPEC contract as strict types: `ToolCallRequest` parsed at the boundary (malformed input rejected), `Status` with the spec's exit codes, `ToolCallResponse` enforcing the per-status required fields (denied: reason; pending: approval_id, reason, and the nine-field `Escalation`; blocked: reason, authority tier, recovery budget state, evidence reference), and the structured `ApiError`.
- `aegis.policy` — the POLICY_ENGINE contract types: capability classes L0–L3, authority tiers T0–T3, `PolicyDecision`, `PolicyProvenance`, and `RecoveryBudget`, all with the spec's required fields enforced at construction.
- `aegis.fsm` — the orchestrator FSM: the contract's ten baseline states and exactly its seven documented transitions; undocumented moves are rejected.
- ADR-0002: Python reference implementation, standard library only at runtime.
- Test suite: 40 tests covering the API, policy, and FSM contracts.

### Noted

- The FSM contract names APPROVED, FAILED, and CANCELED but documents no transitions into or out of them. The Phase 0 table implements only the documented transitions; the gap is recorded in `docs/verification/phase0-verification.md` for a governance ruling.

## [0.0.1] - 2026-12-08

### Added

- Toolchain pins (ADR-0001): Python 3.15.3 and Bash 5.3.20, both built from verified upstream source; Git and OpenSSL distro-pinned. Recorded in `docs/TOOLCHAIN.md`.
- `scripts/check_toolchain.sh` — verifies the Python and Bash pins and fails closed on any mismatch.

## [0.0.0] - 2026-12-08

### Added

- Repository bootstrap: README and MIT License in the root.
- Governance documents installed in `docs/`: GOVERNANCE, ARCHITECTURE, INVARIANTS, POLICY_ENGINE, ORCHESTRATOR_FSM_CONTRACT, API_SPEC, TRUST_BOUNDARIES, POLICY_DISTRIBUTION, OPERATIONAL_DEFAULTS, and FIT_MAP.
- ADR process established in `docs/adr/`, with an index and a template.
