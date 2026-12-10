# ADR-0007: Evidence persistence — filesystem backend contract

## Status

Accepted (2026-12-08, under Ian's Phase 3 authorization; the six stop conditions from that authorization are resolved here before implementation)

## Context

Phase 3 persists the immutable evidence records of ADR-0006 by their `record_id`. ADR-0006 deliberately deferred persistence, chaining, and storage semantics. Ian's authorization named six stop conditions to resolve before writing the backend, and one semantic boundary to keep explicit: the SHA-256 identifier provides **content integrity and deterministic identity — not authenticity, authorship, or protection against an attacker who replaces both a record and its identifier**. Nothing in this phase is a signature or proof of origin; signing and key management are out of scope.

## Decision

### 1. Key-to-path mapping and traversal resistance

A `record_id` is accepted only if it matches `sha256:` followed by exactly 64 lowercase hex characters. Any other identifier is an `INVALID_RECORD` outcome, never a path. The storage path is derived from the hex alone: `<root>/<hex[0:2]>/<hex[2:]>.json`. Because only validated hex characters reach the filesystem, no identifier can traverse outside the root. Callers never supply paths.

### 2. Atomic write and durability semantics

A write publishes in this order: write the exact canonical bytes to a temporary file in the target shard directory, flush and `fsync` the file, `os.replace` it onto the final path (atomic on the same filesystem), then `fsync` the directory. **Committed** means: the replace and directory fsync completed and the pre-write identifier verification passed. A crash before the replace leaves no record at the final path — only a temporary file, which reads ignore and which is never mistaken for a record. A crash after the replace leaves the complete record; a partial committed record is impossible. Durability is bounded by the filesystem honoring `fsync`. The backend assumes **one writer per store root at a time**; concurrent writers are a deployment error, not a supported mode.

### 3. Existing valid record vs conflicting bytes

Writes are append-only and idempotent. If the final path already exists, the backend reads it before writing anything: identical bytes → `ALREADY_PRESENT`, no rewrite; different bytes → `INTEGRITY_CONFLICT`, fail closed, the existing bytes are never overwritten. There is no update-in-place operation.

### 4. Read-time corruption handling

Every read recomputes the SHA-256 of the stored bytes and compares it with the requested identifier. A mismatch is `INTEGRITY_CONFLICT` — reported, never returned as data, never repaired silently. A missing file is `NOT_FOUND`. A malformed identifier is `INVALID_RECORD`. The hash check is the read verification: bytes whose hash matches the identifier are by definition the committed bytes.

### 5. Storage-error taxonomy

Every operation returns an explicit outcome; backend `OSError`s are captured into outcomes, not raised:

- `STORED` — write committed.
- `ALREADY_PRESENT` — identical bytes already committed; nothing rewritten.
- `NOT_FOUND` — read found no record at the identifier's path.
- `INVALID_RECORD` — malformed identifier, or a record whose stated identifier does not match its canonical bytes.
- `INTEGRITY_CONFLICT` — an identifier resolves to bytes that do not hash to it.
- `STORAGE_FAILURE` — an OS-level failure (permissions, missing media, fsync failure). Its detail names the error; because a failure can occur after the atomic replace, a caller resolves ambiguity with a read.

Before accepting a write, the backend verifies the record's identifier against its canonical bytes; a mismatch is `INVALID_RECORD` and nothing is written.

### 6. Persistence results are not evidence records

A persistence outcome is an operational result, not a policy decision, and is **not** itself recorded as an evidence record. ADR-0006 binds evidence records to a request and a decision; storage operations have neither. If storage events ever need recording, that requires its own contract and ADR — it is not assumed here.

### Interface separation

`aegis.storage` defines the outcome types and the `EvidenceStore` protocol (`put`, `get`). The filesystem backend is one implementation; the decision and evidence modules neither know nor depend on it, and `build_record()` is unchanged.

## Consequences

- Identical content written any number of times commits once; conflicting content can never displace a committed record through this interface.
- Corruption introduced outside the interface is detected on read and on any subsequent write attempt, and is surfaced as conflict rather than absorbed.
- Authenticity remains unaddressed by design: a deployment that needs proof of origin must add a signing contract in a later phase.
