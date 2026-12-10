# ADR-0033: Filesystem exclusive claim

Status: Accepted
Date: 2026-12-10

## Context

ADR-0032 declared a supported deployment profile whose evidence store
is single-writer, but a declaration does not enforce itself. Judged
against the profile, the exclusive claim was scored a release blocker
to build: `FileSystemEvidenceStore` had no claim mechanism — no lock,
no claim file — so two writers, or two boundary runs sharing one store,
could interleave. Per-record publication is atomic (unique temp file
plus `os.replace`), so individual records do not tear, but the store's
committed definition (ADR-0029) assumes serialized access, and the
double-execution exposure lives at run level, not write level. Operator
discipline alone is not sufficient for a safety mediation layer.

The same scoring judged three other deferred items documented
limitations of the profile rather than blockers. They are recorded
explicitly in this ADR so they are not implicit gaps: checkpoint
backend, crash reconciliation, and rollback execution (see
Limitations).

## Decision

1. Granularity: a store-lifetime claim. `FileSystemEvidenceStore`
   acquires the claim when it is opened and releases it on `close()`.
   A per-`put` claim was rejected: it still lets two runs interleave
   between calls.
2. Mechanism: standard library only, POSIX `fcntl.flock`, an exclusive
   non-blocking lock (`LOCK_EX | LOCK_NB`) on a sibling lock file. On
   `BlockingIOError` the constructor raises
   `ValueError("store already in use")`. An `O_EXCL` claim file was
   rejected: a crash would leave a stale claim file requiring manual
   cleanup, while `flock` is released by the operating system on
   process exit or crash.
3. Lock file location: the store path plus `.lock`, a sibling of the
   store directory, not inside it. The store directory contains only
   evidence records, so backup copies and enumeration are unaffected.
   The lock file is not evidence: it is not verified and is not backed
   up as evidence. The claim is per store: two different store paths
   can be open at the same time.
4. Lifecycle: the claim, `close()`, and context-manager support live on
   `FileSystemEvidenceStore`. The `EvidenceStore` protocol is
   unchanged; it has no constructor and cannot acquire anything.
   `close()` is idempotent. After close, `put` and `get` raise
   `ValueError("store is closed")`. Two opens in the same process also
   conflict, through separate open file descriptions.
5. Crash behavior: if the process crashes, the operating system
   releases `flock` and the next open succeeds. There is no stale lock
   and no manual cleanup.

## Limitations

The following are documented limitations of the supported deployment
profile (ADR-0032), not defects and not authorized work.

### Checkpoint backend: no automatic resume

There is no checkpoint backend and no automatic resume. After an
interruption, the operator runs the workflow again. The evidence store
already persists decisions, approvals, intents, executions, and
outcomes, so the evidence record shows what was already decided and no
safety property is lost; a checkpoint backend would resume in-progress
work, not protect safety.

### Crash reconciliation: no automatic reconciliation

There is no automatic reconciliation after a crash. The operator
procedure is:

1. Open the store (the exclusive claim is free; a crashed process
   leaves no stale lock).
2. Verify the records the workflow depends on through `get()`. A
   record whose bytes do not hash to its identifier reads back
   `INTEGRITY_CONFLICT`.
3. Treat unconfirmed writes as not committed: a write that returned
   `STORAGE_FAILURE`, or whose outcome was never observed, is not
   committed (ADR-0029). Do not treat missing records as committed.
4. If verification fails, restore the store from the last good backup
   — a filesystem copy taken while no writer was active (ADR-0032) —
   and verify hashes again before use.

### Rollback execution: no automatic rollback

AEGIS prevents bad executions through mediation; it does not undo them
automatically, and automatic rollback would add its own failure modes,
because a rollback is itself an execution that can fail and cause new
effects. For the evidence store, the profile backup is the rollback:
restore from the backup copy. For repository effects, the operator
reverses them manually if needed, using the execution evidence record
to know exactly what ran.

## Consequences

- Opening a store is now an exclusive act: a second open of the same
  store path fails closed with `ValueError("store already in use")`
  until the first store is closed or its process exits. Callers that
  held a store only through a boundary must close that store before
  opening another on the same path; six existing tests in
  `tests/test_approval.py` and `tests/test_execution_evidence.py` were
  updated to close first, with no assertion changes.
- Three tests in `tests/test_exclusive_claim.py` prove the claim: a
  second open fails closed while the first store remains usable, and
  succeeds after close (after which the closed store raises
  `ValueError("store is closed")`); a subprocess that opens a store
  and exits without closing leaves the claim free for the parent, with
  no manual cleanup; and the lock file is a sibling of the store
  directory, which contains only evidence records, while two different
  store paths open concurrently.
- `__version__`, the distribution version, and the README version line
  move to 0.21.0 at version sync. This is a minor version: opening a
  store has a new failure mode and the store has a new `close()`
  lifecycle, but record formats and existing successful behavior are
  unchanged.
- Production Candidate remains not started and not authorized. With
  this ADR, each deferred item from ADR-0032 has been judged: signing,
  checkpoint backend, crash reconciliation, and rollback execution are
  documented limitations of the profile; the exclusive claim is built.

## Alternatives considered

- Per-operation claim (acquire on each `put`, release after): rejected,
  because it does not serialize runs; two boundaries sharing one store
  could still interleave between calls and double-execute.
- `O_EXCL` claim file: rejected, because a crash leaves a stale file
  and forces a manual-cleanup step that `flock` makes unnecessary.
- Lock file inside the store directory: rejected, because the store
  directory is defined as evidence records only, and a lock file inside
  it would ride along in backup copies and record enumeration.
- Adding `close()` to the `EvidenceStore` protocol: rejected, because
  protocol implementers outside this change (for example test doubles)
  would break; every current call site holds the concrete class.
