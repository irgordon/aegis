# ADR-0019: Report unknown mediator completion and suppress unsafe retries

## Status

Accepted for v0.10.0. The verified post-sync suite passed all 264 tests. [Release verification](../../CHANGELOG.md#0100---2026-12-09)

## Context

The boundary commits decision evidence and, when required, approval evidence before calling the repository mediator. It records execution evidence after the mediator returns. The mediator can create an empty file on open, or truncate an existing file before writing the replacement bytes. An exception during write, flush, or close can therefore leave a repository change. The current mediator can report such an error as `EXECUTION_FAILURE`; an exception escaping the mediator can also leave the boundary without a result. [Boundary ordering](../../src/aegis/boundary.py) · [Mediator I/O](../../src/aegis/mediator.py) · [ADR-0015](0015-failure-containment.md)

If a process stops between a filesystem effect and recording the outcome, an intent alone is consistent with no effect, partial execution, or completion. The existing evidence store indexes immutable records by content hash and assumes a single writer per root. It supplies neither an exclusive claim by operation ID nor an atomic commit spanning repository I/O and evidence. [Evidence store](../../src/aegis/storage.py) · [ADR-0007](0007-evidence-persistence.md)

## Decision

### 1. Issue the ID before dispatch

The boundary issues a unique operation ID in a separate preparation step so the caller can retain it before any mediator I/O or loss of the dispatch response. Bind the ID to the configured repository identity, exact request fingerprint, and identity of the authorizing decision, including its policy provenance and task scope. The decision record ID supplies the decision binding. An ID conveys correlation only; dispatch and retry still require applicable authority. Preparation of an elevated operation must use the decision that actually grants the allow.

Require the ID at boundary dispatch, mediator dispatch, reconciliation, and explicit retry. Check the binding before returning an earlier result or invoking the mediator. Reject an omitted ID or a mismatch. The binding must remain checkable when no provider is configured, for example by issuing a handle containing a unique nonce and a digest of the nonce and bound identities. Two different bindings must never resolve to the same accepted handle. Keep the operation ID separate from the request fingerprint and the request’s optional execution, replay, and idempotency fields.

### 2. Confirm intent; distinguish provider and degraded modes

Keep the ADR-0015 decision and approval checks. Before mediator dispatch, persist an immutable intent containing the operation ID and its bindings through the existing evidence interface. The intent for an ID and its bindings has deterministic bytes so that a repeated presentation finds the same intent. If persistence cannot be confirmed under the expected record ID, return `UNKNOWN` for the operation and `mediator_invoked=False` for **this call**. Do no repository I/O. The dispatch flag cannot establish what an earlier caller did.

Define a provider interface for exclusive claim and authoritative lookup by bound operation ID. A capable provider must admit at most one active executor, including during retry. A claim authorizes one attempt to proceed; a claim by itself proves no filesystem outcome. When a configured provider cannot confirm a claim, stop and reconcile. An outage must never silently switch the operation into degraded mode.

When no capable provider is configured, a freshly issued, authorized operation may proceed on its first confirmed intent. **The filesystem backend provides no exclusive claim in this mode. Callers must serialize presentations of the same ID. Two concurrent presentations can both perform I/O.** An identical intent already present signals a previous presentation and leads to reconciliation; it is insufficient permission to dispatch again. A caller that lost the original response retains the original ID. A new ID describes a new operation and must never be generated as recovery.

### 3. Report only what recovery can prove

Normal, unambiguous mediation retains its result and execution evidence. Carry the operation ID through the attempt and its outcome. After an ambiguous mediator return or raise, attempt lookup by the same ID before returning. This includes a possible side effect during exclusive create or after truncation, even when the mediator previously mapped the exception to a generic failure. A definitive rejection before effects may still be reported as such. Keep the policy decision, proof of completion, mediator invocation on this call, and evidence persistence outcomes distinguishable.

| Proof for the bound ID | Boundary response |
| --- | --- |
| Proven commit | Return the recorded committed outcome without performing the operation again. On reconciliation of a read, return hash and byte size only. |
| Proven no execution | Return the proven no-execution outcome. Retry requires an explicit caller request and the additional safeguards below. |
| Inconclusive or no authoritative answer | Return `UNKNOWN`. Completion cannot be established. End this call without retry, rollback, or a replacement ID. Later reconciliation may obtain stronger proof. |

A missing outcome record, matching file contents, and a create conflict on repeated presentation are each insufficient proof. An absent or unavailable provider leaves an ambiguous outcome `UNKNOWN` in the absence of authoritative proof. Read content is never retained to serve reconciliation. [ADR-0012](0012-execution-evidence.md)

### 4. Reserve rollback for a separately authorized operation

Rollback requires its own ID, a binding to the forward operation, authority for each inverse action, and persisted progress. Undoing creation needs removal authority. Undoing modification needs the prior contents and a verified precondition protecting intervening changes. An interrupted step stays `UNKNOWN` until its effect is proven. Progress alone cannot authorize repeating the step. This increment adds no rollback executor or resumable rollback; the interrupted-step integration test is deferred until that path exists.

### 5. Permit only a proven-safe explicit retry

The boundary never silently retries. Reconciliation is observation only. An explicit retry must present the same ID and bindings, retain authorization, and obtain an exclusive claim after proof that the prior attempt had no effect and can no longer act. For a modify, also prove that the original target precondition still holds at the point of mutation. If any proof is missing, return `UNKNOWN` without invoking the mediator. Degraded mode cannot supply these retry guarantees.

## Acceptance checks for implementation

Use real temporary repository I/O and a controlled test provider to exercise the boundary’s response to proof. The provider tests establish protocol behavior only; they cannot establish crash recovery for the filesystem backend.

| Case | Required observation |
| --- | --- |
| Commit, then raise | An inconclusive first lookup returns `UNKNOWN`. A later proven commit returns the recorded outcome with no second repository operation. A later inconclusive lookup still returns `UNKNOWN`, even when the test observed the write. |
| Raise before effects | Authoritative proof of no effect and a stopped prior executor yields proven no execution. Only an explicit same-ID retry with the required claim may proceed. |
| Error after truncation | Exercise the mediator’s own error path. It reports ambiguity and triggers recovery; an inconclusive lookup leaves `UNKNOWN`. |
| Repeated create or modify | A repeated create conflict cannot stand in for a prior success. A modify retry lacking any one of the three proofs does not truncate or write. In degraded mode a sequential repeat with an existing intent does not dispatch again. |
| ID and claim | Omission and repository, request, or decision mismatch are rejected before I/O. A capable provider grants only one executor for a contended ID. An unavailable configured provider does not fall back to unclaimed dispatch. |
| Intent and read reconciliation | An unconfirmed intent returns `UNKNOWN` and `mediator_invoked=False`, with the target untouched. A reconciled read returns its recorded hash and size without content or a second read. |

## Implementation and migration files

Core implementation is planned in `src/aegis/boundary.py`, `src/aegis/mediator.py`, and a new interface module `src/aegis/operation_provider.py`. Put the acceptance checks in `tests/test_operation_completion.py`. Update `docs/wiki/README.md` and `docs/CHANGELOG.md` when the behavior ships. This ADR is the design record.

The current call-site inventory identifies exactly four **migration** files:

| File | Migration |
| --- | --- |
| `tests/test_boundary.py` | Pass the boundary-issued ID to existing dispatch calls. |
| `tests/test_approval.py` | Carry IDs through existing pending and elevated boundary calls, preserving approval assertions. |
| `tests/test_execution_evidence.py` | Pass IDs at the boundary helper and explicit dispatch, preserving evidence and post-I/O assertions. |
| `tests/test_mediator.py` | Pass the bound ID to existing direct mediator calls, preserving scope, containment, and filesystem assertions. |

Migration is limited to ID plumbing and omission rejection. The sole production mediator call site is already in the core boundary file. If realizing the design requires a different production file, evidence schema, or storage contract, return for scope approval before editing it.

## Consequences

Dispatch without an ID becomes an API error. Callers can distinguish an uncertain operation from a known policy refusal and can reconcile by the retained ID. Ordinary initial filesystem operations remain available in degraded mode under the stated caller constraint. Durable provider implementation, a journal, atomic filesystem commit and recovery, replay of read contents, retry tuning, and resumable rollback remain outside this increment.
