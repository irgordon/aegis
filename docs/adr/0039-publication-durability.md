# ADR-0039: Publication durability — store root sync

Status: Accepted
Date: 2026-12-10

## Context

ADR-0007 defines a committed write as the replace and the directory
fsync completed, and ADR-0029 made the shard directory sync retryable
on the identical-bytes path. Review of v1.0.2 (commit `cc37f50`) found
the remaining gap: `_publish()` creates the shard directory, publishes
the file, and syncs the shard, but never syncs the store root that
contains the new shard entry. On a filesystem requiring an explicit
parent-directory sync, a power loss can lose the shard — and with it
the record — after `STORED` has been returned. The identical-bytes
path syncs only the shard as well. Passing suites do not establish
crash durability; no test injected a failure at the root.

## Decision

1. Publication order for a new record is exactly: ensure the shard
   directory exists → sync the store root → write, flush, and fsync
   the temporary file → `os.replace()` onto the final path → sync the
   shard directory → return `STORED`. The root sync is unconditional
   on every publication, not gated on having created the shard: a
   failed first attempt can leave the shard visible with its root
   entry still unconfirmed, so a retry syncs the root again.
2. For identical existing bytes, both the shard sync and the root
   sync complete on the current call before `ALREADY_PRESENT` is
   returned.
3. The public failure surface is unchanged. `_publish()` stays private
   and returns `None` on success; a sync `OSError` propagates to
   `put()`, which returns `PutResult(STORAGE_FAILURE, record_id,
   detail)`. Because a raw `fsync` error can carry no context (an
   errno and message only), the sync helper attaches the operation
   and the directory path to the failure while preserving the
   underlying error, so the receipt's diagnostic identifies which
   sync failed and where. The guarantee is stated as: no gate-opening
   receipt (`STORED` or `ALREADY_PRESENT`) is returned unless every
   sync in the applicable order completed. The boundary already
   rejects `STORAGE_FAILURE`.
4. Durability boundary: the guarantee applies beneath an already
   durably established store root. Syncing the root makes the shard
   entry inside it durable; it does not establish that the root's own
   entry is durable in its parent. Extending the guarantee to an
   automatically created root and its ancestors is not approved and
   is out of scope.
5. Version: 1.0.3, from 1.0.2. The only behavior change is the
   publication durability in this ADR. v1.0.2 is the verified baseline
   (CI green at `cc37f50`); no public v1.0.2 release or tag was
   visible at verification, and no version is described as published
   until its release is observable.

## Consequences

- Two tests are added in `tests/test_storage.py`, through `put()`:
  a root sync failure on first use of a shard returns `STORAGE_FAILURE`
  with the diagnostic identifying the failed sync and path, leaves
  the final file absent, and a retry completes publication as
  `STORED`; a root sync failure for an identical existing record
  returns `STORAGE_FAILURE`, and a retry returns `ALREADY_PRESENT`
  with the file's bytes and inode preserved. The existing ADR-0029
  fault injector is retargeted at the shard directory, retaining its
  assertions, so both failure scenarios remain covered. The full
  suite goes from 322 to 324.
- The release gate test is migrated in place to 1.0.3 with the ADR
  range extended to 0001 through 0038 (this ADR correctly outside
  while Proposed). The missing-ADR detection gap in that test
  (Finding 4 of the v1.0.2 review) is not addressed here; it remains
  separate, as do Findings 2 and 3.
- As in ADR-0035 through ADR-0038, the version move lands with
  implementation because the gate test asserts it; this ADR stays
  Proposed until the post-approval gate run at 1.0.3 passes, and only
  then is marked Accepted, with the changelog suite bullet updated to
  the post-approval wording. After acceptance the fix is committed
  and pushed, and the CI run on that push is watched and reported.

## Alternatives considered

- Sync the root only when the shard directory was newly created:
  rejected, because a failed first attempt can leave the shard
  visible with its entry unconfirmed; an unconditional sync is the
  only form the retry can rely on.
- Sync ancestors up to the filesystem root: rejected as out of scope
  (Decision 4); the supported profile's store root is operator-chosen
  on a local filesystem, and the guarantee is stated for what lies
  beneath it.
- Return a distinct status for durability failures: rejected, because
  `STORAGE_FAILURE` is the established outcome for exactly this class
  and the boundary already treats it as an operator stop (ADR-0030).
