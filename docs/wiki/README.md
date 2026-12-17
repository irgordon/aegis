# AEGIS code reference

Construct `ExecutionBoundary(bundle, repository_root, evidence_store, provider=...)` with an active policy bundle, a stable, trusted repository root, and a separate, stable evidence store. Omitting the bundle or passing `None` raises `ValueError("missing active bundle")` at construction. There is no default or fallback. The boundary retains the supplied bundle; activation, signing, expiry, and distribution checks are outside this presence check. [ADR-0021](../adr/0021-active-bundle-presence.md)

The provider is optional. Prepare an ID and retain it before dispatch:

```python
authority = {"task_scope": scope, "budget_state": "s"}
operation_id = boundary.prepare(request, **authority)
result = boundary.execute(request, operation_id=operation_id, **authority)
```

`prepare()` evaluates authority without dispatching the mediator. For an elevated action, supply the approval inputs that produce the final allow. The handle binds a fresh nonce to the configured absolute repository path, exact request fingerprint, decision record ID, and effective task scope. Dispatch, `reconcile()`, and explicit `retry()` recheck authority and the binding. A missing ID or a different binding is rejected. A new ID denotes a new operation. Keep the configured root and evidence store associated with the operation throughout its lifetime.

### Preparing decoded request data

Call `boundary.prepare_raw(data, **authority)` for an already decoded request. A `PreparedRequest` carries the parsed request and the operation ID to retain for dispatch. A `DeniedRequest` carries a denied response and a separate evidence-store receipt. Inspect `evidence_put.status` to determine whether the record was stored.

The boundary converts only the parser’s deliberate `MalformedRequestError` into a denial. Internal errors still raise. Malformed input gets a separate parse-stage evidence record naming the field and reason, with no raw arguments, policy decision, or execution attempt. That record is distinct from the decision record an evaluated policy decision receives: blocked, denied, and pending decisions are persisted as decision records before the result returns. [ADR-0022](../adr/0022-raw-request-denials.md) [ADR-0030](../adr/0030-blocked-decision-persistence.md)

### Completion, evidence, and recovery

Read `decision.outcome` for policy, `completion` for the operation outcome, and `mediator_invoked` for whether **this call** invoked the mediator. `completion` is absent for a non-allow decision. An unambiguous attempt retains its detailed `execution.status`. `UNKNOWN` means completion cannot be proven: side effects may be absent, partial, or complete. A recovered result can be present even when the current call performed no repository I/O.

`decision_put`, `approval_put`, and `intent_put` report the prerequisite writes. `decision_put` reports the decision record write for every evaluated decision: the boundary persists blocked, denied, and pending decisions before returning the result, as it does on the allow path. A missing `decision_put` means the call returned no newly evaluated decision to persist, as when `reconcile()` observes an operation whose allow decision was persisted at dispatch. For the other receipts, a missing receipt means its write was never attempted. If the intent cannot be confirmed, the result is `UNKNOWN` with `mediator_invoked=False`. After a mediator attempt, `execution_put` reports the execution-record write and `outcome_put` reports the link from the operation ID to that record. A failed post-I/O persistence receipt does not undo a known result. [ADR-0030](../adr/0030-blocked-decision-persistence.md)

With a capable provider, a positive exclusive claim is required before dispatch. A configured provider outage cannot fall back to unclaimed execution. Without a provider, the filesystem backend permits initial dispatch on a newly stored intent: first publication of a record is atomic (ADR-0043), so concurrent presentations of the same ID to one store instance — including through several boundaries sharing it — produce at most one mediator invocation, and a duplicate observes the already-present intent and reconciles instead of executing. An already-present intent triggers reconciliation on repeat dispatch. The evidence store’s single-writer assumption also applies.

An ambiguous return or exception triggers lookup under the same ID. `reconcile(request, operation_id=operation_id, **authority)` observes proof without repository I/O. A proven commit returns the recorded hash and size; for reads it never returns the original content. Intent without outcome, missing records, matching target bytes, and a repeated create conflict are insufficient proof. Inconclusive lookup stays `UNKNOWN`. The filesystem backend provides no durable replay or crash-recovery guarantee.

The boundary never silently retries or generates a new ID to recover an uncertain operation. `retry()` requires the same ID, applicable authority, proof of no effect, a stopped prior executor, and an exclusive retry claim. For a modify, the provider must also prove the original target precondition and protect it through mutation. In degraded mode an uncertain operation cannot be retried safely. Rollback requires separate authority, its own bound ID, and progress evidence. Rollback execution and resumable rollback are deferred. [ADR-0019](../adr/0019-unknown-mediator-completion.md)

The one supported local workflow is the **approved local task with mediated execution and blocked recovery**: an approved elevated action executes through the boundary with decision, approval, intent, execution, and outcome evidence; a later request in the same run that exhausts the recovery budget blocks with its decision persisted and no execution; a fresh run with a new run_id and operation ID re-attempts the blocked action and executes it, and the blocked record remains retrievable by ID. `tests/test_end_to_end_workflow.py` demonstrates the whole workflow in one test. [ADR-0031](../adr/0031-supported-local-workflow.md)

## Supported deployment profile

ADR-0032 declares the one supported deployment: Ubuntu 24.04, Python 3.15.3, and Bash 5.3.20 as pinned in `docs/TOOLCHAIN.md`; a single local operator who owns the store, the policy bundles, and approvals; the evidence store as a directory on a local POSIX filesystem with no concurrent writers; no network surface and a stdlib-only runtime. Policy bundles are unsigned; integrity is the computed content hash, verified against the operator's expected hash. Backup is a filesystem copy of the store directory taken while no writer is active; recovery is restoring the copy and verifying record hashes before use. The boundary run path, the evidence-store `put`/`get` interface, the mediator, the bundle and evidence record formats, and the FSM contract are frozen for this profile: no breaking change without a major version and an ADR.

ADR-0033 enforces the single-writer term: `FileSystemEvidenceStore` holds an exclusive `flock` claim on a sibling `.lock` file from open until `close()`; a second open of the same store fails closed with `ValueError("store already in use")`, and a crash leaves no stale lock. Three limitations of the profile are documented in ADR-0033, not built: no checkpoint backend (no automatic resume; rerun the workflow), no automatic crash reconciliation (the operator verifies hashes through `get()` and restores from the last good backup if verification fails, treating unconfirmed writes as not committed), and no automatic rollback execution (restore the store from backup; reverse repository effects manually from the execution evidence).

The profile is closed at v0.21.0 (ADR-0034): ADR-0032 and ADR-0033 together are the complete supported deployment profile, and every deferred item from it is judged. Production Candidate is gated on the criteria in ADR-0034 — full suite passing, version sync verified, no open ADRs, the exclusive claim enforced, limitations and backup procedure documented, frozen interfaces and toolchain pins unchanged — and is not started.

AEGIS is at v1.0.0-rc1 (ADR-0035), a Production Candidate for v1.0.0 declared against the ADR-0034 gate with all criteria holding: ADRs 0001–0034 Accepted, the profile closed, the exclusive claim enforced, the limitations documented, the full suite passing, and version sync verified. A Production Candidate is a candidate, not the release: v1.0.0 was not yet released at that stage, and releasing it required final verification and a separate approval.

AEGIS is at v1.0.0 (ADR-0036), released against the ADR-0034 gate re-verified at the release version: ADRs 0001–0035 Accepted, the profile closed, the exclusive claim enforced, the limitations and backup procedure documented, the frozen interfaces and toolchain pins unchanged, the full suite passing, and version sync verified. The release is a version move from v1.0.0-rc1 with no behavior change. CI runs the same gates on every push and pull request (`.github/workflows/ci.yml`), restoring the pinned toolchain before the pin check. The changelog lives at the repository root (`CHANGELOG.md`).

AEGIS is at v1.0.1 (ADR-0037), a CI-only patch. v1.0.0 was Accepted on its local gate run but not released on GitHub: its first CI run failed at the Ruff check because the workflow built the pinned toolchain inside the checkout, putting the Python source tree inside Ruff's scan, and the remaining CI gates were skipped. ADR-0037 moves the CI builds and installs to the runner's temp directory, outside the checkout, with no narrowing of any gate. v1.0.1 supersedes v1.0.0 before release; no public release or tag for either version was visible at verification. No behavior change.

AEGIS is at v1.0.2 (ADR-0038), a CI-only patch. v1.0.1 was Accepted on its local gate run but not released on GitHub: its CI run failed at startup with zero jobs, because the workflow set `AEGIS_BASH` from the `runner.temp` context in the job-level `env:` block, where that context is not available, so the workflow was invalid before any step ran. ADR-0038 sets `AEGIS_BASH` as step-level env on the Pin check step alone, the one step that consumes it. v1.0.2 supersedes v1.0.1 before release; it is the verified baseline (CI green at `cc37f50`), and no public v1.0.2 release or tag was visible at verification. No behavior change.

AEGIS is at v1.0.3 (ADR-0039), a durability fix in evidence publication. Before it, publishing a record synced the shard directory but never the store root holding the new shard entry, so a power loss could lose a record after `STORED` was returned. Publication now syncs the store root before the file is written and renamed, and again as part of the identical-bytes path, so no `STORED` or `ALREADY_PRESENT` receipt is returned unless every directory sync in the order completed; a sync failure returns `STORAGE_FAILURE`. The guarantee applies beneath an already durably established store root.

AEGIS is at v1.0.4 (ADR-0040), a CI-only patch making the toolchain restore verified. The restore script downloads the Python and Bash source archives and all 20 Bash patches to files in a fresh staging directory, checks the checksum manifest for completeness, verifies every artifact against its pinned SHA-256 digest, and only then extracts, patches, and builds; verification is part of the build path, so a wrong digest stops the workflow before the artifact is used and before any gate runs. No behavior change.

AEGIS is at v1.1.5, implementing the first protected-change rule from the approved ADR-0041 design (ADR-0042): dependency changes in a configured `pyproject.toml`. A pure detector compares the parsed `[project].dependencies` of the checked and proposed bytes — ordinary edits (description, reordering, formatting) proceed under the ordinary scope grant, a changed dependency set requires human elevation bound to the exact change (rule identity, path, and the SHA-256 digests of both byte strings) through the existing approval workflow, and an indeterminate inspection (including a dynamically declared dependency set) denies, fail closed. A generic approval that never identified the protected change does not authorize it. Inspection runs only after policy and path authority are established. Before any assessed write executes — ordinary or protected — the mediator revalidates the target's identity and digests and re-runs the detector under an exclusive repository lock, so a target changed or replaced after inspection stops the write with the file intact; the guard's prevention holds among writers that honor the lock, which in the supported profile is every writer, since all writes go through the mediator. The assessment is recorded as its own evidence record linked to the decision record, keeping the decision record stable across the write so reconciliation keeps working; bundles without a `protected_actions` field behave exactly as before. This closes the protected-change authority gap for the dependency rule; the broader roadmap gate for other protected changes remains open. ADR-0043 also makes first publication of an evidence record atomic, so concurrent dispatch through one store instance produces at most one mediator invocation. ADR-0044 (Accepted) makes the release gate verify the ADR set against a reviewed filename-to-status inventory, so a missing or misnumbered ADR fails the gate. ADR-0045 (Accepted) restores the four subordinate governance documents under `docs/governance/` at operator-adopted digests, which the release gate now verifies. ADR-0046 (Accepted) makes CI verify the approved wheel bytes of every gate-tool dependency against a committed hash lock before installation, so a verification failure stops the workflow before any gate runs. ADR-0047 (Accepted) pins the workflow's checkout action to the exact upstream commit that ran for v1.1.4, so movement of the upstream v4 tag cannot change the action the workflow selects.

## Requests, policy, and execution

| Module | Class | Purpose and functions |
| --- | --- | --- |
| [api](../../src/aegis/api.py) | `ToolCallRequest` | Describes one requested action. `from_dict()` parses identifiers, the tool name, its parameters, and optional execution metadata. |
| api | `MalformedRequestError` | A parser `ValueError` whose `field_path` identifies the invalid part of a request. |
| api | `Status` | Maps API response labels to exit codes. `from_value()` looks up a status by its string label. |
| api | `ToolCallResponse` | Carries the API result or reason. Construction checks required fields for denied, pending, and blocked responses. `exit_code` exposes the numeric status. |
| api | `Escalation` | Holds the nine fields a human reviews, including the decision, options, impact, default action, and deadline. |
| api | `ApiError` | Describes a failure with a code, reason, retryability, and optional policy or audit context. |
| [policy](../../src/aegis/policy.py) | `CapabilityClass` | Classifies an action’s risk from L0 through L3. `UNCLASSIFIED` records missing classification. |
| policy | `AuthorityTier` | Identifies who may resolve an action at tiers T0 through T3. `UNASSIGNED` records a missing tier. |
| policy | `DecisionOutcome` | Represents the engine’s four answers: `ALLOW`, `DENY`, `PENDING`, and `BLOCKED`. |
| policy | `PolicyProvenance` | Identifies the policy bundle, version, hash, signer, deployment time, and environment behind a decision. |
| policy | `RecoveryBudget` | Defines retry limits and recovery conditions. Both `max_cumulative_cost` and `max_elapsed_seconds` must be finite and nonnegative. Zero (including `-0.0`) is valid. NaN, infinities, and negative values raise `ValueError`; nonnumeric inputs raise `TypeError`. [ADR-0018](../adr/0018-finite-recovery-limits.md) |
| policy | `RecoveryFacts` | Pass as `recovery_facts` for recovery. `derive_budget_exhausted()` checks observed cost, time, per-signature attempts, progress, integrity, and duplicate risk. Initial dispatch may omit facts. Explicit retry requires known good integrity as well as the operation’s proof and claim. [ADR-0023](../adr/0023-recovery-budget-exhaustion.md) |
| policy | `PolicyDecision` | Binds the outcome and reason to the request fingerprint, policy provenance, and applicable task scope. |
| [engine](../../src/aegis/engine.py) | `ToolRule` | Associates a tool with its class, tier, and optional safer-path rationale. The L2/T1 exception requires at least one non-whitespace character. The bundle and the allow reason preserve the supplied text. [ADR-0028](../adr/0028-blank-safer-path-rationale.md) |
| engine | `PolicyBundle` | Owns frozen provenance, rules, and recovery budget. `from_dict()` raises `ValueError` for any unknown field in the bundle, an individual rule, or the recovery budget. Remove extra metadata from the payload before loading it. Direct construction accepts a tool-to-rule mapping and rejects mismatched names. [ADR-0020](../adr/0020-strict-policy-fields.md) |
| [scope](../../src/aegis/scope.py) | `Permission` | Identifies the read, create, or modify permission needed for a repository operation. |
| scope | `ScopedPath` | Pairs one repository-relative path with its granted permissions. |
| scope | `TaskScope` | Binds path grants to a task and authorization source. `from_dict()` parses the grants and `permissions_for()` looks up an exact path. |
| [fsm](../../src/aegis/fsm.py) | `State` | Names the orchestrator lifecycle states used by the transition table. |
| [orchestrator](../../src/aegis/orchestrator.py) | `SuspensionCheckpoint`, `ReceiptObservation` | The store supplies the current state, tier, default, and deadline. The caller supplies receipt and evaluation times bound to the same run, escalation, and revision. A null receipt means confirmed absence; a missing observation means unavailable. |
| orchestrator | `CheckpointStore`, `SuspensionOutcome` | The caller’s durable adapter provides authoritative reads and receipt-aware conditional state-only writes. Outcomes are `SUSPENDED`, `PENDING`, and `DECLINED`. |
| [boundary](../../src/aegis/boundary.py) | `ExecutionBoundary` | Issues IDs with `prepare()`, dispatches with `execute()`, and accepts the same bound ID for `reconcile()` or an explicit proof-gated `retry()`. |
| boundary | `BoundaryResult` | Returns policy and approval facts, operation ID, completion, per-call invocation flag, execution metadata, and separate storage receipts. |
| boundary | `PreparedRequest`, `DeniedRequest` | The two results of raw preparation. A caller receives either `request` and `operation_id`, or `denial` and `evidence_put`. |
| boundary | `MalformedDenialRecord` | Provides canonical bytes and a content-derived ID for the parse-stage denial. |
| boundary | `AuthorityInputs` | Typed keyword inputs shared by preparation, dispatch, reconciliation, and retry. |
| [operation_provider](../../src/aegis/operation_provider.py) | `OperationIntent` | Binds the ID to the repository, request, decision, and scope; supplies deterministic bytes for the pre-I/O intent. |
| operation_provider | `OperationProvider` | Trusted interface for exclusive `claim()` and authoritative `lookup()` by bound ID. The durable implementation is deferred. |
| operation_provider | `OperationProof`, `Completion` | Identify proven commit, proven no execution, or inconclusive outcome. Commit carries metadata only. Retry proof also describes executor and target state. |
| operation_provider | `OperationOutcome` | Links an attempted operation’s ID with the content-addressed execution record. |
| [mediator](../../src/aegis/mediator.py) | `RepositoryMediator` | Internal filesystem adapter. `execute()` checks the decision and path grant before opening a repository file. |
| mediator | `ExecutionStatus` | Names the outcome of a mediation attempt: `EXECUTED`, `UNKNOWN`, `NO_EXECUTION`, decision and scope rejections (`NOT_ALLOWED`, `FINGERPRINT_MISMATCH`, `SCOPE_MISSING`, `SCOPE_MISMATCH`), path outcomes (`PATH_INVALID`, `PATH_NOT_AUTHORIZED`, `CONTAINMENT_VIOLATION`, `TARGET_CONFLICT`), and `EXECUTION_FAILURE`, `UNSUPPORTED_TOOL`, `INVALID_PARAMS`. |
| mediator | `ExecutionResult` | Carries the status, tool, path, and decision. Successful operations include a byte count and hash, and successful reads return content. |

## Approval, evidence, and storage

| Module | Class | Purpose and functions |
| --- | --- | --- |
| [escalation](../../src/aegis/escalation.py) | `AssembledEscalation` | Binds the human-facing escalation to a request fingerprint and scope. `content()` returns the fields used to derive its ID. The escalation is a caller-assembled artifact, not an evidence record family; its ID is bound into the approval record. [ADR-0031](../adr/0031-supported-local-workflow.md) |
| [approval](../../src/aegis/approval.py) | `ApprovalScope` | Holds the paths and permissions covered by an approval. `from_dict()` parses it and `to_dict()` serializes it. |
| approval | `ApprovalArtifact` | Direct construction requires aware datetime values for issuance and optional expiration. `from_dict()` decodes ISO-8601 strings; the `expires_at` key may hold null. `for_validation()` also rechecks existing artifacts and decodes legacy string fields. Invalid structures raise `ValueError` during construction. |
| approval | `ApprovalStatus` | Identifies a valid approval or the reason validation failed, such as expiry, revocation, or a scope mismatch. |
| approval | `ApprovalValidation` | Pairs the validation status with an approval ID when available. `is_fact` is true only for a valid approval. |
| approval | `ApprovalRecord` | Records the artifact, validation time and status, and any reevaluation outcome. `content()` and `canonical_bytes()` expose its evidence payload. |
| approval | `ApprovalPersistence` | Returns the constructed approval record and the store’s write result. |
| [evidence](../../src/aegis/evidence.py) | `EvidenceRecord` | Records a request and its policy decision, including provenance and scope. `content()` returns structured data and `canonical_bytes()` returns the bytes used for hashing. |
| [execution_evidence](../../src/aegis/execution_evidence.py) | `ExecutionRecord` | Links an execution outcome to its parent decision record. `content()` and `canonical_bytes()` expose the evidence, including a hash and size for successful reads. |
| execution_evidence | `ExecutionPersistence` | Returns the constructed execution record and the store’s write result. |
| [storage](../../src/aegis/storage.py) | `StoredRecord` | Protocol for a persistable record. Implementations supply `record_id` and `canonical_bytes()`. |
| storage | `EvidenceStore` | Backend protocol with `put()` for storing a record and `get()` for retrieving verified bytes by ID. |
| storage | `FileSystemEvidenceStore` | Implements the store on disk. `put()` verifies and atomically publishes records; on an existing record it syncs the parent directory before reporting the record as already present, and a failed sync is a storage failure. `get()` verifies stored bytes on retrieval. [ADR-0029](../adr/0029-evidence-durability.md) |
| storage | `StoreStatus` | Identifies storage outcomes such as an existing record, missing record, integrity conflict, or storage failure. |
| storage | `PutResult` | Reports the write status, record ID, and diagnostic detail. |
| storage | `GetResult` | Reports the lookup status and record ID, with verified bytes on success. |

Approval evidence stores issuance, non-null expiration, and evaluation time in UTC as `YYYY-MM-DDTHH:MM:SS.ffffffZ`. The six fractional digits preserve microseconds. Equivalent timestamp spellings produce identical record IDs when the other record fields agree. Retrieve existing schema-1 records by their original IDs. [ADR-0017](../adr/0017-approval-parsing-parity.md)

## Module variables

`PolicyBundle.rules` is read-only. Assigning through it raises `TypeError`. To change a rule, issue a new bundle ID and version and construct a new bundle. Read the AEGIS-computed hash from `bundle.provenance.policy_hash`; decisions made with the bundle carry that hash. [Bundle construction and hash format](../adr/0016-immutable-policy-bundles.md)

| Module | Variable | Purpose |
| --- | --- | --- |
| [aegis](../../src/aegis/__init__.py) | `__version__`, `__all__` | Identify the package version and list the names exported by the top-level package, respectively. |
| fsm | `TRANSITIONS` | Maps each current state to its permitted next states. An empty set means there is no legal outgoing transition. |
| mediator | `READ_TOOL`, `WRITE_TOOL`, `CREATE_TOOL` | Name the supported repository operations: `repo.read_file`, `repo.write_file`, and `repo.create_file`. |
| evidence | `SCHEMA_VERSION` | Identifies the decision-record format. Version `"3"` records the bound task scope. |
| evidence | `CLASSIFIED`, `PRE_CLASSIFICATION` | Label whether a decision received a complete capability and authority classification. |
| approval | `SCHEMA_VERSION`, `RECORD_KIND` | Identify approval records as version `"2"` of the `"approval"` family. |
| execution_evidence | `SCHEMA_VERSION`, `RECORD_KIND` | Identify execution records as version `"1"` of the `"execution"` family. |
| policy, storage | `_FINGERPRINT_PATTERN`, `_ID_PATTERN` | Check the syntax of request fingerprints and evidence-store identifiers, respectively. |
| evidence, escalation | `_FINGERPRINT_PREFIX`, `_DOMAIN_PREFIX` | Distinguish the bytes hashed for a request fingerprint from those hashed for an escalation ID. |
| escalation | `_CLASS_IMPACT` | Maps a capability class to the impact description shown during human review. |
| approval | `_DISPOSITIONS` | Lists the accepted artifact dispositions, `approved` and `denied`. |

## Module functions

| Module | Functions | Purpose |
| --- | --- | --- |
| api | `build_projection()`, `authorization_projection()` | Assemble the request fields used for authorization from individual values or a request object, respectively. |
| engine | `evaluate()`, `request_fingerprint()` | Decide a request under a policy bundle, or compute the identifier for the exact request being evaluated. |
| policy | `derive_budget_exhausted()` | Derives recovery-budget exhaustion per evaluation from the recovery facts supplied with a request, checked against the bundle’s limits. AEGIS keeps no budget state across calls or runs; absent facts are not exhausted. [ADR-0031](../adr/0031-supported-local-workflow.md) |
| scope | `normalize_repo_path()` | Validate a repository-relative POSIX path and return its normalized form. |
| fsm | `can_transition()`, `transition()` | Check a proposed state change, or return the target state and raise an error for a prohibited change. |
| orchestrator | `suspend_expired_escalation()` | Suspend a pending T2 checkpoint on confirmed expiry while preserving replay context and evidence. A duplicate can confirm suspension by reading. An unconfirmed write yields `DECLINED` unless an authoritative read confirms suspension. [ADR-0026](../adr/0026-suspend-expired-escalation.md) |
| escalation | `build_escalation()` | Assemble the human-facing question with a UTC deadline such as `2026-12-09T00:00:00Z`. Use uppercase `T`, seconds, optional 1–6 fractional digits, and `Z` or `+00:00`. Invalid deadlines raise `ValueError`. The original spelling is preserved in the ID. [ADR-0024](../adr/0024-escalation-deadline-format.md) |
| escalation | `is_escalation_expired()` | After the deadline, returns true if the gateway had no qualifying receipt by the deadline. Pass `receipt_time=None` only for confirmed absence. Stop if the source is unavailable. A true result identifies the suspend-and-preserve default for the orchestrator. [ADR-0025](../adr/0025-escalation-expiry-determination.md) |
| approval | `validate_approval()`, `narrowed_scope()` | Check structure, evaluation time, and bindings, then restrict execution to the approved permissions. A missing artifact yields `MISSING`. Malformed approval input yields `MALFORMED` before approval, intent, and execution writes or mediation on the pending path; the evaluated pending decision itself is persisted. [ADR-0030](../adr/0030-blocked-decision-persistence.md) |
| evidence | `canonical_json()`, `fingerprint_for_projection()`, `build_record()` | Serialize JSON deterministically, hash a request projection, or construct decision evidence from a matching request and decision. |
| approval | `build_approval_record()`, `record_approval()` | Construct approval evidence, or construct it and persist it through an evidence store. |
| execution_evidence | `build_execution_record()`, `record_execution()` | Bind an execution outcome to its decision record, or construct and persist that evidence. |
| storage | `_sync_directory()` | Internal helper shared by first publication and the existing-record path in `put()`: syncs the record’s parent directory, so an `ALREADY_PRESENT` receipt implies the sync succeeded on that call. [ADR-0029](../adr/0029-evidence-durability.md) |
| metrics | `derive_human_attention_metrics()` | Derive the five human-attention measures from caller-supplied audit observations in the 30 days preceding `window_end`. See Human-attention reporting below. |

## Human-attention reporting

In [metrics.py](../../src/aegis/metrics.py), `derive_human_attention_metrics(window_end, observations)` returns `HumanAttentionMetrics` for the preceding 30 days. Missing measurements affect only their own measure. See [ADR-0027](../adr/0027-human-attention-metrics.md) for the input fields and formulas.

| Module | Class | Purpose and functions |
| --- | --- | --- |
| [metrics](../../src/aegis/metrics.py) | `HumanAttentionMetrics` | The five derived measures: `autonomous_recovery_rate`, `escalation_precision`, `intervention_overhead`, `recovery_efficiency`, and `authority_compliance`. |
| metrics | `Measure` | One measure’s eligible `sample_count` and `value`; `sufficient` is true only when a value was derived. An undersized or unmeasured sample yields no value. |
| metrics | `RecoveryEfficiency` | The recovery-efficiency value: `median_cost` and `median_elapsed_seconds`, reported separately. |
| metrics | `SampleMinimums` | Caller-raised sample floors for failures, escalations, runs, and recoveries (defaults 20, 20, 10, and 20). A lower or non-integer floor raises `ValueError`. |

## Maintaining this reference

When you add, change, rename, or remove a class, method, function, or module variable in `src/aegis`, update its wiki entry in the same change. Keep the name, purpose, behavior, and source link current.
