# ADR-0043: Atomic first publication for the evidence store

Status: Accepted

## Context

Finding 2 (same-store-instance concurrent dispatch). In v1.1.0 the
boundary's provider-free claim is the evidence store's `put`
result: a first publisher receives `STORED` and proceeds to the
mediator, while a repeat presentation receives `ALREADY_PRESENT`
and is routed to reconciliation without executing. But
`FileSystemEvidenceStore.put` was check-then-act — an existence
check, then a publish via `os.replace` — with no synchronization.
Two threads sharing one open store instance could both observe a
new intent record as absent and both receive `STORED`, so both
dispatched: one operation ID, two mediator invocations. The wiki
stated the gap plainly ("concurrent presentations can both perform
I/O"), and ADR-0033 had already noted that its exclusive claim
"does not serialize runs." The one overlapping-calls test in the
suite overlaps two dispatches with a provider, pausing the first
inside the mediator after intent publication; it proves the
provider-claim path and does not cover the provider-free
publication race.

## Decision

1. **Guarantee.** The guarantee belongs to one open
   `FileSystemEvidenceStore` instance, including when multiple
   boundaries share it: concurrent, authorized initial dispatches
   of the same bound operation ID produce **at most one mediator
   invocation**. Exactly one invocation is expected when the intent
   is new and all prerequisite writes succeed; zero is valid if the
   publisher stops or a sync fails after the final name becomes
   visible. A duplicate that finds identical bytes receives
   `ALREADY_PRESENT` — that receipt proves the record exists, not
   that the original caller reached the mediator — and a
   provider-free duplicate returns `UNKNOWN` with
   `mediator_invoked=False`. This ADR adds neither crash recovery
   nor retry authority.
2. **Atomic first publication.** `put` publishes through a hard
   link instead of `os.replace`, keeping the ADR-0039 order: sync
   the store root, write and fsync the temporary file in the
   shard, atomically link it to the final name, remove the
   temporary name, and sync the shard before returning `STORED`.
   The link is create-or-fail, so exactly one caller can win the
   link for a new record, and at most one caller receives
   `STORED`: if the winner's temporary cleanup or shard sync
   fails, that caller receives `STORAGE_FAILURE` and zero callers
   receive `STORED`. Removing the temporary name is a required
   step of the sequence, not housekeeping: its failure propagates
   as `STORAGE_FAILURE` on the published and lost-race paths
   alike, and cleanup is best-effort only when publication itself
   has already failed, so the original diagnostic is preserved and
   the final record is never a cleanup target. No lock is held
   across mediator execution; unrelated operations proceed
   concurrently.
3. **Lost-race handling.** `FileExistsError` is handled narrowly
   around the final link. The existing-record logic then applies,
   shared by the initially-present and lost-race paths: identical
   bytes require successful shard and root syncs before
   `ALREADY_PRESENT`; differing bytes yield `INTEGRITY_CONFLICT`;
   the winning file is preserved. Any other link failure, and any
   required sync failure, follows the existing `STORAGE_FAILURE`
   path. Publication never falls back to `os.replace`.
4. **Unchanged surfaces.** The `EvidenceStore` protocol, the
   `PutResult` vocabulary, provider-backed claims, and explicit
   retry semantics are unchanged. A record whose name became
   visible before a failed sync reads `ALREADY_PRESENT` on a later
   put once syncs succeed — the ADR-0039 semantics, preserved.

## Alternatives considered

- **A lock inside the store around check-and-publish.** Covers the
  same reachable cases in the supported profile, but makes `put`'s
  truthfulness a property of this backend's locking rather than of
  the publish operation the boundary's claim is stated in terms
  of.
- **A lock in the boundary around dispatch.** Two boundaries
  sharing one store instance — the Finding 2 wording — still race,
  and unrelated operations serialize behind mediator execution.
- **Narrowing the documented claim.** The wiki already disclaims
  the guarantee; the operator's deployment ruling requires
  demonstrably serialized dispatch, so this leaves the finding
  open.

## Acceptance gate

Per the standing rule for stateful work, this ADR records its own
verification artifacts.

- **Invariants before edit** (run before any change; 89 passed):
  ADR-0039 durability ordering and the put/get contract
  (`tests/test_storage.py`), the ADR-0033 exclusive claim
  (`tests/test_exclusive_claim.py`), evidence round-trips
  (`tests/test_evidence.py`), provider-backed claims, retry
  semantics, and the overlapping provider dispatch
  (`tests/test_boundary.py`), the architecture TCB
  (`tests/test_architecture.py`), and the release gate
  (`tests/test_production_candidate.py`).
- **New tests.** `test_concurrent_put_of_one_record_stores_exactly_once`
  (storage): both callers are coordinated inside the publish step —
  after each has observed the final record absent and before either
  publishes — and exactly one receives `STORED`, the other
  `ALREADY_PRESENT`, with the stored bytes intact.
  `test_simultaneous_provider_free_dispatch_invokes_mediator_once`
  and `test_simultaneous_dispatch_across_boundaries_sharing_one_store`
  (boundary): one prepared operation ID, a real store and mediator,
  actual mediator entries counted; one result `COMMITTED`, one
  `UNKNOWN` with `mediator_invoked=False`, exactly one entry.
- **Fail without fix.** With the link reverted to `os.replace` in
  a scratch copy (v1.1.0 publish semantics), all three named tests
  fail; with the fix restored, all three pass.
- **Concurrency trace.** A three-step demonstration against the
  real store and mediator: (1) eight threads putting one new
  record yield one `STORED` and seven `ALREADY_PRESENT`, bytes
  intact; (2) two threads dispatching one prepared provider-free
  operation on one boundary yield one `COMMITTED`, one `UNKNOWN`,
  exactly one mediator entry; (3) the same across two boundaries
  sharing the store instance. All steps pass.
- **Release gate.** The acceptance gate at v1.1.1 passed with
  the full suite at 371 tests in 1.74s (367 baseline + 3 new
  concurrency tests + the cleanup regression from the review
  corrections below) on the pinned toolchain, with ruff, format,
  strict mypy, and the no-comments check green; the result is
  recorded in the changelog entry for this version. The release gate test is migrated in place (ADR range
  unchanged, through 0040: ADR-0041 remains Proposed in this tree,
  and this ADR is Proposed).

## Review corrections (2026-12-11)

The operator's review held this ADR at Proposed with three
findings; all are corrected here.

1. **Temporary-file cleanup failure was reported as `STORED`
   (Blocking).** `_publish` suppressed every `OSError` from
   removing the temporary name, so a cleanup failure after a
   successful link still produced a gate-opening receipt.
   Cleanup failure now propagates on the published and lost-race
   paths (Decision 2), so `put` returns `STORAGE_FAILURE` with
   the final record preserved. Regression:
   `test_put_cleanup_failure_after_link_is_storage_failure`
   injects an unlink failure after the link, requires the
   `STORAGE_FAILURE` receipt and the readable final record, and
   requires a subsequent put of the same bytes to return
   `ALREADY_PRESENT`. Fail-without-fix: with the suppressing
   cleanup restored in a scratch copy, the test fails; with the
   fix, it passes. The suite count rises to 371.
2. **Receipt guarantee overstated.** Decision 2, the `_publish`
   docstring, and the changelog said exactly one publisher
   *receives* `STORED`; all three now state the corrected rule —
   exactly one caller can win the link, at most one can receive
   `STORED` — matching Decision 1's execution rule.
3. **Evidence and attribution alignment.** The acceptance record
   and the changelog now carry the verified suite count as an
   implementation run while the ADR is Proposed, and the wiki
   attributes the protected-dependency feature to ADR-0042 again,
   with atomic publication as its own ADR-0043 sentence.
