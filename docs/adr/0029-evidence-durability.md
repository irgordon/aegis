# ADR-0029: Evidence durability on existing record

## Status

Accepted for v0.19.0 after the verified post-sync full suite passed all 307 tests. [Release verification](../../CHANGELOG.md#0190---2026-12-09)

## Context

ADR-0007 defines a committed record as one whose replace and directory fsync completed, and defines `ALREADY_PRESENT` as identical bytes already committed. The filesystem backend's first `put()` publishes the file and then syncs the parent directory; if that sync fails, `put()` returns `STORAGE_FAILURE`, but the file may already be visible at its final path. A later `put()` with identical bytes found the matching bytes and returned `ALREADY_PRESENT` immediately, without attempting the directory sync. That returned a commitment claim without the directory sync proof the definition requires, and the boundary accepts an `ALREADY_PRESENT` receipt for prerequisite decision or approval evidence. Byte integrity was never in question; the unresolved case was durability of a visible but unconfirmed record.

## Decision

Commitment means directory sync success on the call that returns it. When `put()` finds identical bytes already present, it attempts the parent directory sync before returning `ALREADY_PRESENT`, using the same directory sync step as the publication path; the two paths share one helper within `storage.py`. If the sync succeeds, `put()` returns `ALREADY_PRESENT`. If it fails, `put()` returns `STORAGE_FAILURE` in the same shape as the first-write path. A prior sync success does not carry forward, because storage holds no durable record of it.

There is one sync attempt per `put()` call and no internal retry loop; a caller retry drives the next attempt, which attempts the sync again. No state is added: no in-memory registry and no durable marker of unconfirmed writes, because tracking that state would require the crash reconciliation that remains deferred. A visible but unconfirmed file is not deleted, hidden, or quarantined; it remains visible but unconfirmed, and the next `put()` attempts the sync again. First-write behavior and byte handling are unchanged, and the boundary's gate logic is unchanged: it continues to accept `ALREADY_PRESENT` and reject `STORAGE_FAILURE`, and after this fix `ALREADY_PRESENT` again implies durability.

## Consequences

An `ALREADY_PRESENT` receipt once again satisfies ADR-0007's definition of a committed record on every call that issues it, so the boundary's acceptance premise holds without new boundary logic. Each `put()` of an already-present record costs one directory sync. No new durability claims are made beyond ADR-0007: durable operation claims, filesystem crash reconciliation, resumable rollback, a concrete checkpoint backend, and policy signing and activation remain deferred.
